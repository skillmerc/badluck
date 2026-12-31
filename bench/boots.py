# SPDX-License-Identifier: AGPL-3.0-only
"""Is a machine the same again after a new boot? Usage: boots.py <case> <boot disk> <future> <boots>

A clone of each lives the future, and all of them have to come to the same end by the same way."""

import asyncio
import platform
import sys
from collections import Counter
from pathlib import Path

import virtax

from badluck.case import Case
from badluck.future import Future
from badluck.kernel import boot_disk
from badluck.lab import Lab
from badluck.pool import at_a_time


async def main(case: Case, kernel: Path, future: Future, boots: int) -> int:
    async with virtax.AsyncClient() as client:
        lab = Lab(client, platform.node())
        try:
            disks = await lab.disks(kernel, case)

            async def one() -> str:
                point = await lab.point(disks, case)
                end = await lab.live(point, future)
                await lab.forget(point)
                return f"{end}, trace {end.trace}"

            seen = Counter([end async for end in at_a_time(4, (one() for _ in range(boots)))])
        finally:
            await lab.clean()
    for end, times in seen.most_common():
        print(f"{times} of {boots} boots: {end}", flush=True)
    return len(seen) != 1


if __name__ == "__main__":
    directory, kernel, future, boots = sys.argv[1:]
    given = Path(kernel) if kernel else None
    sys.exit(asyncio.run(main(Case.load(Path(directory)), boot_disk(given), Future.parse(future), int(boots))))
