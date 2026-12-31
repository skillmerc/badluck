# SPDX-License-Identifier: AGPL-3.0-only
"""Live some futures of a case and print all that the test said in each. `badluck` itself prints only the last line.

Usage: look.py <case> <line>..."""

import asyncio
import os
import sys
from pathlib import Path

import virtax

from badluck.case import Case
from badluck.future import Future
from badluck.lab import Lab


async def main() -> None:
    case = Case.load(Path(sys.argv[1]))
    async with virtax.AsyncClient() as client:
        lab = Lab(client, f"look-{os.getpid()}")
        try:
            point = await lab.point(await lab.disks(Path(os.environ["BADLUCK_KERNEL"]), case), case)
            for line in sys.argv[2:]:
                end = await lab.live(point, Future.parse(line))
                print(f"--- all that was said in {line}\n{end.text}")
                how = f"{end.why}, exit status {end.status}, {end.nanos / 1e6:.0f} ms"
                print(f"--- {how}, trace {end.trace}", flush=True)
        finally:
            await lab.clean()


asyncio.run(main())
