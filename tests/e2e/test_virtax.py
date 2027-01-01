# SPDX-License-Identifier: AGPL-3.0-only
"""On a real virtax: needs VIRTAX_API, VIRTAX_API_KEY and BADLUCK_KERNEL, the path of the boot disk."""

import asyncio
import os
import re
import signal
import subprocess
import sys
import time
from collections import Counter
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import TypeVar

import pytest
import virtax

from badluck.case import Case
from badluck.cli import main
from badluck.future import Future, Pause
from badluck.lab import Lab
from badluck.pool import at_a_time
from badluck.wire import End, Lesson, Silent, Wire

T = TypeVar("T")

HERE = Path(__file__).parent
CASES = HERE / "cases"
KERNEL = Path(os.environ.get("BADLUCK_KERNEL", "missing"))
EXAMPLES = HERE.parent.parent / "examples"
COUNTER = EXAMPLES / "counter"

pytestmark = pytest.mark.skipif(not KERNEL.exists(), reason="needs virtax and badluck's kernel")


@asynccontextmanager
async def at_point(directory: Path) -> AsyncIterator[tuple[Lab, virtax.Point]]:
    async with virtax.AsyncClient() as client:
        lab = Lab(client, f"test-{os.getpid()}")
        case = Case.load(directory)
        try:
            yield lab, await lab.point(await lab.disks(KERNEL, case), case)
        finally:
            await lab.clean()


def with_point(case: Path, use: Callable[[Lab, virtax.Point], Awaitable[T]]) -> T:
    async def run() -> T:
        async with at_point(case) as (lab, point):
            result = await use(lab, point)
            print("lost on the way:", dict(lab.lost))
            return result

    return asyncio.run(run())


async def live(lab: Lab, point: virtax.Point, future: Future) -> End:
    return await lab.with_clone(point, lambda wire: wire.run(future, memory=True))


def built(name: str) -> Path:
    """A case with a C program of the same name."""
    program = CASES / name / name
    flags = ["-O2", "-g", "-fno-omit-frame-pointer", "-static", "-pthread"]
    subprocess.run(["gcc", *flags, "-o", program, f"{program}.c"], check=True)
    return program.parent


async def left_over() -> Counter[str]:
    async with virtax.AsyncClient() as client:
        tag = ["badluck"]
        machines, points, disks = await asyncio.gather(
            client.machine.list(tags=tag), client.point.list(tags=tag), client.disk.list(tags=tag)
        )
        return Counter(machines=len(machines), points=len(points), disks=len(disks))


def test_clones_with_the_same_future_are_the_same_to_the_last_bit_of_memory() -> None:
    async def use(lab: Lab, point: virtax.Point) -> list[End]:
        return [end async for end in at_a_time(5, (live(lab, point, Future(1, 2)) for _ in range(40)))]

    ends = with_point(CASES / "senses", use)
    assert len(ends) == 40
    assert len(set(ends)) == 1
    assert ends[0].good
    assert int(ends[0].memory, 16) != 0


@pytest.mark.parametrize(
    "directory", [CASES / "senses", CASES / "proc", EXAMPLES / "mkdir-lock"], ids=lambda path: path.name
)
def test_a_future_does_not_depend_on_the_boot(directory: Path) -> None:
    """Forty new machines, and always some at a time, so that they get in each other's way."""

    async def run() -> Counter[tuple[str, str]]:
        case = Case.load(directory)
        async with virtax.AsyncClient() as client:
            lab = Lab(client, f"test-{os.getpid()}")
            try:
                disks = await lab.disks(KERNEL, case)

                async def one() -> tuple[str, str]:
                    end = await live(lab, await lab.point(disks, case), Future(1, 2))
                    return end.trace, end.text

                return Counter([end async for end in at_a_time(4, (one() for _ in range(40)))])
            finally:
                await lab.clean()

    ends = asyncio.run(run())
    print(ends)
    assert list(ends.values()) == [40]


def test_other_random_numbers_and_the_same_time() -> None:
    async def use(lab: Lab, point: virtax.Point) -> tuple[End, End]:
        return await live(lab, point, Future(1, 2)), await live(lab, point, Future(1, 3))

    (date, *one, _), (same_date, *other, _) = (end.text.splitlines()[-4:] for end in with_point(CASES / "senses", use))
    assert date == same_date
    assert all(a != b for a, b in zip(one, other, strict=True)), "the uuid and /dev/urandom are not the same"


def test_a_pause_is_only_for_the_code_that_it_was_found_with() -> None:
    async def use(lab: Lab, point: virtax.Point) -> list[str]:
        lesson = await lab.with_clone(point, lambda wire: wire.learn(Future(1, 2)))
        place = next(place for place in lesson.places if place.contested)

        def held(code: int) -> Future:
            return Future(1, 2, (Pause(place.pid, place.execs, place.address, code, 1, 50),))

        return [(await live(lab, point, one)).trace for one in (Future(1, 2), held(place.code), held(place.code ^ 2))]

    without, with_it, with_another = with_point(COUNTER, use)
    assert with_it != without
    assert with_another == without


def test_programs_that_wait_in_a_loop() -> None:
    async def use(lab: Lab, point: virtax.Point) -> tuple[list[End], list[str]]:
        ends = [end async for end in at_a_time(5, (live(lab, point, Future(4, 4)) for _ in range(20)))]
        async with lab.clone(point) as wire:
            await wire.run(Future(4, 4))
            return ends, [event.kind for event in await wire.events()]

    ends, kinds = with_point(built("spin"), use)
    assert ends[0].text.splitlines() == ["counted down to 0", "the alarm rang", "1000 turns each"]
    assert len(set(ends)) == 1
    assert kinds.count("wait") == 3, "once for the alarm and once for each of the two, and never while it counts"


@pytest.mark.parametrize("name", sorted(path.name for path in (HERE / "images").iterdir()))
def test_images(name: str) -> None:
    """Software as its makers publish it: two futures, ten clones for each. In the second the tasks take turns, as on
    many processors. And to be watched changes nothing.

    CI does this on several machines, of AMD and of Intel, and compares what they wrote to $BADLUCK_TRACES."""

    async def use(lab: Lab, point: virtax.Point) -> tuple[list[tuple[int, End]], Lesson]:
        async def one(seed: int) -> tuple[int, End]:
            return seed, await live(lab, point, Future(seed, seed, turns=2 * (seed - 1)))

        ends = [end async for end in at_a_time(4, (one(seed) for seed in (1, 2) for _ in range(10)))]
        return ends, await lab.with_clone(point, lambda wire: wire.learn(Future(1, 1)))

    every, lesson = with_point(HERE / "images" / name, use)
    clones = Counter(every)
    for (seed, end), times in clones.items():
        print(f"seed {seed}, {times} clones: {end.events} events in {end.nanos / 1e6:.3f} ms, memory {end.memory}")
        print(end.text)
    print(f"tasks meet at {len(lesson.places)} places, watched up to {lesson.until / 1e6:.3f} ms")
    assert sorted(clones.values()) == [10, 10]
    ends = dict(clones.keys())
    assert all(end.good for end in ends.values())
    assert lesson.end.trace == ends[1].trace
    if log := os.environ.get("BADLUCK_TRACES"):
        with Path(log).open("a") as traces:
            traces.writelines(f"{name} seed={seed} {ends[seed].trace}\n" for seed in sorted(ends))


def test_a_name_longer_than_a_hundred_characters(tmp_path: Path) -> None:
    name = "n" * 150
    (tmp_path / name).write_text("here\n")
    (tmp_path / "link").symlink_to(name)
    (tmp_path / "run").write_text(f"#!/bin/sh\npoint\ncat {name} link\n")
    (tmp_path / "run").chmod(0o755)
    end = with_point(tmp_path, lambda lab, point: live(lab, point, Future(1, 2)))
    assert (end.good, end.text) == (True, "here\nhere")


@pytest.mark.parametrize(
    ("name", "why", "status", "says"),
    [
        ("asleep", "out of time", -1, ""),
        ("endless", "out of time", -1, ""),
        ("crash", "done", 7, "it ended with 139"),
        ("full-disk", "done", 0, "head ended with 1, 1048576 bytes are there"),
    ],
)
def test_bad_ends(name: str, why: str, status: int, says: str) -> None:
    async def use(lab: Lab, point: virtax.Point) -> list[End]:
        return [end async for end in at_a_time(3, (live(lab, point, Future(4, 4)) for _ in range(6)))]

    ends = with_point(CASES / name, use)
    assert {(end.why, end.status) for end in ends} == {(why, status)}
    assert says in ends[0].text
    assert len({end.trace for end in ends}) == 1


def test_a_case_that_never_calls_point() -> None:
    async def use(lab: Lab, point: virtax.Point) -> None:
        raise AssertionError("there is a point")

    with pytest.raises(Silent, match="ended before it called point"):
        with_point(CASES / "never-at-point", use)


async def kill_a_clone() -> None:
    async with virtax.AsyncClient() as client:
        machines = await client.machine.list(tags=["badluck"])
        clone = next(machine for machine in machines if "clone" in (machine.name or ""))
        await client.machine.stop(clone, force=True, wait=True)


def test_another_clone_takes_the_place_of_one_that_is_lost() -> None:
    async def use(lab: Lab, point: virtax.Point) -> tuple[End, End, int]:
        async def lost_once(wire: Wire) -> End:
            if not lab.lost:
                await kill_a_clone()
            return await wire.run(Future(1, 2), memory=True)

        return await live(lab, point, Future(1, 2)), await lab.with_clone(point, lost_once), lab.lost.total()

    before, after, lost = with_point(CASES / "senses", use)
    assert before == after
    assert lost == 1


def test_hunt_finds_shrinks_replays_and_explains(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["hunt", str(COUNTER), "--kernel", str(KERNEL), "--minutes", "3", "--times", "20"]) == 1
    said = capsys.readouterr().out
    assert "20 of 20 clones: exit status 1: total: " in said
    first, small = (Future.parse(line) for line in said.splitlines() if line.startswith("  seed="))
    assert len(small.pauses) <= len(first.pauses)
    assert said.count("loses the processor") == len(small.pauses)
    assert "From here on 40 of 40 other futures fail." in said
    assert main(["replay", str(COUNTER), str(small), "--kernel", str(KERNEL), "--times", "5"]) == 1
    assert "5 of 5 clones: exit status 1" in capsys.readouterr().out


def test_threads_race_where_nothing_guards_them_and_only_there(capsys: pytest.CaptureFixture[str]) -> None:
    case = built("threads")
    assert main(["hunt", str(case), "--kernel", str(KERNEL), "--minutes", "3", "--times", "20"]) == 1
    said = capsys.readouterr().out
    assert re.search(r"20 of 20 clones: exit status 1: plain 1\d\d\d, locked 2000, guarded 2000", said)
    small = said.split("The smallest future that still fails:")[1]
    assert "between reading and writing, in\n    count  threads.c:" in small


def test_nothing_is_left_even_after_a_kill() -> None:
    command = [sys.executable, "-m", "badluck", "hunt", str(CASES / "senses"), "--kernel", str(KERNEL)]
    with subprocess.Popen(command, stdout=subprocess.PIPE, text=True) as hunt:
        assert hunt.stdout
        while "futures in" not in hunt.stdout.readline():
            time.sleep(0.01)
        hunt.send_signal(signal.SIGKILL)
    assert asyncio.run(left_over()).total() > 0
    assert main(["clean"]) == 0
    assert asyncio.run(left_over()).total() == 0
