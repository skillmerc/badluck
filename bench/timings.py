# SPDX-License-Identifier: AGPL-3.0-only
"""How long a future takes, and what a point saves. Usage: timings.py <case> <boot disk> <futures> <boots>

For an empty boot disk it takes the released one."""

import asyncio
import os
import platform
import sys
from pathlib import Path
from time import perf_counter

import virtax

from badluck.case import Case
from badluck.future import Future
from badluck.kernel import boot_disk
from badluck.lab import Lab
from badluck.pool import at_a_time


def row(what: str, seconds: list[float]) -> None:
    ordered = sorted(seconds)
    median, late = ordered[len(ordered) // 2], ordered[int(len(ordered) * 0.99)]
    print(f"| {what} | {median * 1000:.0f} ms | {late * 1000:.0f} ms | {len(ordered)} |", flush=True)


async def main(case: Case, kernel: Path, futures: int, boots: int) -> None:
    processor = next(line for line in Path("/proc/cpuinfo").read_text().splitlines() if line.startswith("model name"))
    print(f"{processor.partition(': ')[2]}, {os.cpu_count()} processors, Linux {platform.release()}\n")
    print("| | median | p99 | samples |\n|---|---|---|---|")
    async with virtax.AsyncClient() as client:
        lab = Lab(client, "timings")
        try:
            await measure(lab, case, kernel, futures, boots)
        finally:
            await lab.clean()


async def measure(lab: Lab, case: Case, kernel: Path, futures: int, boots: int) -> None:
    disks = await lab.disks(kernel, case)
    cold = []
    for _ in range(boots):
        begun = perf_counter()
        async with lab.boot(disks, case):
            cold.append(perf_counter() - begun)
    row("a new machine boots to its point", cold)

    point = await lab.point(disks, case)
    starts, runs, ends = [], [], []
    for number in range(futures):
        begun = perf_counter()
        async with lab.clone(point) as wire:
            stands = perf_counter()
            await wire.run(Future(number, number))
            over = perf_counter()
        starts.append(stands - begun)
        runs.append(over - stands)
        ends.append(perf_counter() - over)
    row("a clone stands at the point", starts)
    row("it lives its future", runs)
    row("it is removed", ends)

    async def one(number: int) -> None:
        async with lab.clone(point) as wire:
            await wire.run(Future(number, number))

    workers = (os.cpu_count() or 1) + 1
    begun = perf_counter()
    async for _ in at_a_time(workers, map(one, range(futures * 2))):
        pass
    print(f"\n{futures * 2 / (perf_counter() - begun):.1f} futures a second, {workers} at a time")


if __name__ == "__main__":
    _, directory, disk, count, boot_count = sys.argv
    asyncio.run(main(Case.load(Path(directory)), boot_disk(Path(disk) if disk else None), int(count), int(boot_count)))
