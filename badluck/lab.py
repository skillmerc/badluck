# SPDX-License-Identifier: AGPL-3.0-only
"""All that badluck asks of virtax: disks, one machine that boots, one point, and many clones of it.

A machine here is a plain `efi` machine without a network: a network would let the outside in. It has two disks. "boot"
is badluck's own: the kernel, and an empty file system that is the same everywhere. "files" is an archive of all that
the machine shall find in that file system: the case's image, and the case itself in /case. The machine unpacks it
after it has been sealed. A file system that was made in the outside world would be a little different each time.

All that a lab makes carries its tags, so what a killed run leaves behind can be found and removed.
"""

from __future__ import annotations

import asyncio
import gzip
import time
from collections import Counter
from collections.abc import AsyncIterator, Awaitable, Callable, Collection, Mapping
from contextlib import AbstractAsyncContextManager, asynccontextmanager, suppress
from pathlib import Path
from typing import TypeVar

import virtax

from .case import DEFAULT_IMAGE, Case, sources
from .future import Future
from .wire import End, Gone, Moment, Wire

T = TypeVar("T")

_TAG = "badluck"
_PIECE = virtax.MiB
_LARGEST_ARCHIVE = 4 * virtax.GiB  # and what is not used costs nothing
_WAITS = (0.05, 0.1, 0.2, 0.5, 1.0, 2.0, 5.0)
_HEAD_START = 10.0  # seconds that a registry has to itself before the next one is asked too
_LONGEST_FETCH = 600.0

_FILL_BOOT = "gunzip > /dev/vdb && sync"
_FILL_FILES = """
set -eo pipefail
mkdir -p /system/case
tar -x -C /system/case
cd /system
touch -d @0 . case
{
  find . -xdev ! -path ./lost+found WITHOUT |
    sort | cpio -o -H newc --renumber-inodes --ignore-devno
  head -c 1048576 /dev/zero
} > /dev/vdc
sync
"""
_EMPTY_HOSTS = "! '(' -path ./etc/hosts -size 0 ')'"

Disks = Mapping[str, virtax.DiskId]
"""The disks of a machine by the names that it has them by."""


class Lab:
    def __init__(self, client: virtax.AsyncClient, name: str = "lab") -> None:
        self._client = client
        self._tags = (_TAG, f"{_TAG}-{name}")
        self._made = 0
        self.lost: Counter[str] = Counter()
        """Why machines were lost on the way, and how many."""

    async def point(self, disks: Disks, case: Case) -> virtax.Point:
        """Boot the case's machine and take a point of it at the moment where the futures begin."""

        async def once() -> virtax.Point:
            async with self.boot(disks, case) as machine:
                return await self._capture(machine)

        return await self._persist(once)

    async def point_within(self, point: virtax.Point, future: Future, exits: int) -> tuple[Moment, virtax.Point]:
        """A point inside a future: a clone lives it up to that exit from the kernel, and stands there for a new one."""

        async def once() -> tuple[Moment, virtax.Point]:
            async with self._from(point) as (machine, wire):
                return await wire.run_to(future, exits), await self._capture(machine)

        return await self._persist(once)

    async def forget(self, point: virtax.Point) -> None:
        await self._client.point.remove(point)

    async def disks(self, kernel: Path, case: Case) -> Disks:
        """The disks that every machine of the case gets copies of. A small helper machine fills them."""
        content = await asyncio.to_thread(kernel.read_bytes)
        return await self._persist(lambda: self._fill(content, case))

    async def _fill(self, content: bytes, case: Case) -> Disks:
        client, tags = self._client, self._tags
        boot, files, system = await asyncio.gather(
            client.disk.create(_size_of_disk(content), name=self._name("boot"), tags=tags, wait=True),
            client.disk.create(_LARGEST_ARCHIVE, name=self._name("files"), tags=tags, wait=True),
            self._fetch(case.image),
        )
        tools = await self._fetch(DEFAULT_IMAGE)
        helper = await client.machine.create(
            virtax.FromOci(disk=tools.id, says=tools.says),
            cpus=1,
            memory=256 * virtax.MiB,
            name=self._name("helper"),
            tags=tags,
            devices=[
                virtax.BlockDevice(name="new-boot", disk=boot.id),
                virtax.BlockDevice(name="new-files", disk=files.id),
                virtax.BlockDevice(name="system", disk=system.id, mount_at="/system"),
            ],
            args=["sleep", "3600"],
        )
        try:
            await client.machine.until(helper, "running")
            await self._run(helper, _FILL_BOOT, await asyncio.to_thread(gzip.compress, content, 1))
            await self._run(helper, _fill_files(case), case.archive())
        finally:
            await self._drop(helper, keep=(boot.id, files.id))
        return {"boot": boot.id, "files": files.id}

    @asynccontextmanager
    async def boot(self, disks: Disks, case: Case) -> AsyncIterator[virtax.Placed]:
        """A machine that has booted from these disks and stands at the point."""

        def start(disk: virtax.DiskId) -> virtax.FromEfi:
            return virtax.FromEfi(disk=disk)

        async with self._machine("origin", disks, start, cpus=1, memory=case.memory) as (machine, wire):
            await wire.until_point()
            yield machine

    @asynccontextmanager
    async def clone(self, point: virtax.Point) -> AsyncIterator[Wire]:
        """A new machine that stands at the point and waits to be told its future."""
        async with self._from(point) as (_, wire):
            yield wire

    def _from(self, point: virtax.Point) -> AbstractAsyncContextManager[tuple[virtax.Placed, Wire]]:
        def start(disk: virtax.DiskId) -> virtax.FromPoint:
            return virtax.FromPoint(point=point.id, disk=disk)

        return self._machine("clone", {disk.name: disk.disk for disk in point.disks}, start)

    @asynccontextmanager
    async def _machine(
        self,
        what: str,
        disks: Disks,
        start: Callable[[virtax.DiskId], virtax.FromEfi | virtax.FromPoint],
        *,
        cpus: int | None = None,
        memory: int | None = None,
    ) -> AsyncIterator[tuple[virtax.Placed, Wire]]:
        """A running machine on copies of `disks`, and the wire to it. Afterwards both the machine and the copies go."""
        copies = dict(zip(disks, await asyncio.gather(*map(self._copy, disks.values())), strict=True))
        machine = await self._client.machine.create(
            start(copies.pop("boot")),
            cpus=cpus,
            memory=memory,
            name=self._name(what),
            tags=self._tags,
            devices=[virtax.BlockDevice(name=name, disk=disk) for name, disk in copies.items()],
        )
        try:
            await self._client.machine.until(machine, "running")
            async with await self._client.machine.console(machine) as console:
                yield machine, Wire(console)
        finally:
            await self._drop(machine)

    async def live(self, point: virtax.Point, future: Future) -> End:
        """How this future of the point ends."""
        return await self.with_clone(point, lambda wire: wire.run(future))

    async def with_clone(self, point: virtax.Point, use: Callable[[Wire], Awaitable[T]]) -> T:
        """Give a clone to `use`. Should virtax lose it on the way, another takes its place: they are all the same."""

        async def once() -> T:
            async with self.clone(point) as wire:
                return await use(wire)

        return await self._persist(once)

    async def _persist(self, do: Callable[[], Awaitable[T]]) -> T:
        for wait in _WAITS:
            try:
                return await do()
            except (virtax.VirtaxError, Gone) as error:
                self.lost[str(error)] += 1
                await asyncio.sleep(wait)
        return await do()

    async def _capture(self, machine: virtax.Placed) -> virtax.Point:
        return await self._client.machine.capture(machine, name=self._name("point"), tags=self._tags, wait=True)

    async def clean(self, *, everything: bool = False) -> None:
        """Remove all that this lab made, or all that any lab ever made."""
        client, tag = self._client, self._tags[0 if everything else 1]
        for machine in await client.machine.list(tags=[tag]):
            with suppress(virtax.Missing):  # it was just on its way out
                await self._drop(machine)
        for point in await client.point.list(tags=[tag]):
            with suppress(virtax.Missing):
                await client.point.remove(point)
        for disk in await client.disk.list(tags=[tag]):
            await self._forget(disk.id)

    async def _fetch(self, image: str) -> virtax.Disk:
        """A disk with the files of an image. A registry can have had enough of an address that many share, and virtax
        then asks it again and again, without an end and without a word. So the next one gets its turn after a while."""
        places, asked, start = iter(sources(image)), dict[str, virtax.Disk](), time.monotonic()
        while True:
            for place, disk in asked.items():
                asked[place] = now = await self._client.disk.get(disk)
                if now.ready:
                    return now
            waited, all_failed = time.monotonic() - start, all(disk.failed for disk in asked.values())
            if all_failed or waited > _HEAD_START * len(asked):
                if untried := next(places, None):
                    disk = await self._client.disk.from_image(untried, name=self._name("image"), tags=self._tags)
                    asked[untried] = disk
                elif all_failed or waited > _LONGEST_FETCH:
                    why = (f"  {place}: {disk.failed or disk.waiting}" for place, disk in asked.items())
                    raise RuntimeError("\n".join((f"nobody gave the image within {waited:.0f} s:", *why)))
            await asyncio.sleep(0.1)

    async def _run(self, machine: virtax.Placed, script: str, given: bytes) -> None:
        """Run a shell script in a machine, with bytes to read."""
        async with await self._client.inside.exec(machine, ["sh", "-c", script]) as process:
            for start in range(0, len(given), _PIECE):
                await process.send(virtax.Chunk(bytes=given[start : start + _PIECE]))
            await process.end()
            said = b""
            async for word in process:
                if isinstance(word, virtax.Output):
                    said += word.bytes
                elif isinstance(word, virtax.Exited) and word.code:
                    raise RuntimeError(f"a script in a helper machine failed:{script}\n{said.decode(errors='replace')}")

    async def _copy(self, disk: virtax.DiskId) -> virtax.DiskId:
        copy = await self._client.disk.copy(disk, name=self._name("copy"), tags=self._tags, wait=True)
        return copy.id

    async def _drop(self, machine: virtax.Placed, *, keep: Collection[virtax.DiskId] = ()) -> None:
        """Remove a machine and its disks, but not those to `keep`."""
        await self._insist(lambda: self._client.machine.stop(machine, force=True, wait=True))
        removed = await self._client.machine.remove(machine)
        for disk in removed.left:
            if disk not in keep:
                await self._forget(disk)

    async def _forget(self, disk: virtax.DiskId) -> None:
        await self._insist(lambda: self._client.disk.remove(disk))

    @staticmethod
    async def _insist(do: Callable[[], Awaitable[object]]) -> None:
        """Put an end to something. A worker may need a moment to let go of it, and what is gone is gone."""
        for wait in _WAITS:
            try:
                await do()
                return
            except virtax.Missing:
                return
            except (virtax.Conflict, virtax.Unavailable):
                await asyncio.sleep(wait)
        await do()

    def _name(self, what: str) -> str:
        self._made += 1
        return f"badluck-{what}-{self._made}"


def _fill_files(case: Case) -> str:
    """The script that makes the archive. Ubuntu's images have an empty /etc/hosts. It stays out, and then guest/init.c
    writes one in which localhost has its name. (To delete it here would change the date of /etc, to another one each
    time.) If the case writes the file itself, all stays as it is: a file more or less moves the clock, and then a line
    that was found before could mean another future."""
    return _FILL_FILES.replace("WITHOUT", "" if case.writes_hosts() else _EMPTY_HOSTS)


def _size_of_disk(image: bytes) -> int:
    """How large the disk is that this is the beginning of. Its partition table says where the last sector is."""
    if image[512:520] != b"EFI PART":
        raise ValueError("badluck's kernel comes as a boot disk, and this is none")
    return (int.from_bytes(image[544:552], "little") + 1) * 512
