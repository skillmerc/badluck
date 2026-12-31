# SPDX-License-Identifier: AGPL-3.0-only
"""The command `badluck`."""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
from collections import Counter
from collections.abc import AsyncIterator, Sequence
from contextlib import aclosing, asynccontextmanager
from pathlib import Path

import virtax

from .case import Case
from .decide import decide
from .explain import Symbols, explain, lead_up, verdict
from .future import Future
from .hunt import Found, Hunt
from .kernel import boot_disk
from .lab import Lab
from .pool import at_a_time
from .shrink import shrink
from .wire import End, Gone, Silent

_FAILS, _DIFFERS = 1, 2
_NEWS_EVERY = 10.0
_WORKERS = min((os.cpu_count() or 1) + 1, 32)


@asynccontextmanager
async def _lab_at_point(args: argparse.Namespace) -> AsyncIterator[tuple[Lab, Case, virtax.Point]]:
    case = Case.load(args.case)
    kernel = await asyncio.to_thread(boot_disk, args.kernel)
    async with virtax.AsyncClient() as client:
        lab = Lab(client, f"{case.directory.name}-{os.getpid()}")
        try:
            print(f"One machine boots {case.directory.name} up to its point ...", flush=True)
            yield lab, case, await lab.point(await lab.disks(kernel, case), case)
        finally:
            await lab.clean()


async def _again(lab: Lab, point: virtax.Point, future: Future, times: int, workers: int) -> Counter[End]:
    """Live one future many times and count the different ends. There should be one."""
    clones = (lab.live(point, future) for _ in range(times))
    return Counter([end async for end in at_a_time(workers, clones)])


def _report(ends: Counter[End]) -> None:
    for end, times in ends.most_common():
        print(f"{times} of {ends.total()} clones: {end}, trace {end.trace}")


async def _explain(lab: Lab, case: Case, point: virtax.Point, future: Future, workers: int) -> None:
    symbols = Symbols(case.directory)
    end, told = await lab.with_clone(point, lambda wire: explain(wire, future, symbols))
    print("\n".join(told), flush=True)
    if end.good:
        return
    print("\nWhen is it decided? From moments inside this future clones go on into others ...", flush=True)
    decision = await decide(lab, point, future, end.exits, workers)
    moment = decision.moment
    before = await lab.with_clone(point, lambda wire: lead_up(wire, future, moment)) if moment else []
    print("\n".join(verdict(decision, before, symbols)))


async def _hunt(args: argparse.Namespace) -> int:
    async with _lab_at_point(args) as (lab, case, point):
        hunt = Hunt(lab, point, workers=args.workers, start=args.start)
        first: Found | None = None
        async with _news(hunt), aclosing(hunt.go(seconds=args.minutes * 60, most=args.futures)) as failures:
            async for found in failures:
                print(
                    f"After {found.seconds:.0f} s future {found.number} fails, {found.end}\n  {found.future}",
                    flush=True,
                )
                first = first or found
                if not args.all:
                    break
        print(f"{hunt.lived} futures in {hunt.seconds:.0f} s, {hunt.failed} failed.", flush=True)
        if hunt.silent:
            print(
                f"{len(hunt.silent)} more gave no answer for minutes. The first of them:\n  {hunt.silent[0]}",
                flush=True,
            )
        for why, count in lab.lost.items():
            print(f"{count} machines were lost on the way, and others took their place: {why}", flush=True)
        if not first:
            return 0

        async def fails(future: Future) -> bool:
            return not (await lab.live(point, future)).good

        small = await shrink(first.future, fails)
        print(f"\nThe smallest future that still fails:\n  {small}", flush=True)
        _report(await _again(lab, point, small, args.times, args.workers))
        print()
        await _explain(lab, case, point, small, args.workers)
        return _FAILS


@asynccontextmanager
async def _news(hunt: Hunt) -> AsyncIterator[None]:
    """Say now and then how far a hunt has come."""

    async def tell() -> None:
        told = False
        while True:
            await asyncio.sleep(_NEWS_EVERY)
            if hunt.terrain.places and not told:
                memory = sum(place.call < 0 for place in hunt.terrain.places)
                print(
                    f"  tasks meet at {len(hunt.terrain.places)} places, {memory} of them in memory,"
                    f" at {hunt.terrain.addresses} addresses. A run takes {hunt.terrain.nanos / 1e6:.0f} ms",
                    flush=True,
                )
                if hunt.terrain.watched < 0.95:
                    print(f"  only {hunt.terrain.watched:.0%} of a run was watched closely", flush=True)
                if hunt.terrain.lost:
                    print(f"  {hunt.terrain.lost} accesses to memory were not counted: too many places", flush=True)
                told = True
            print(f"  {hunt.lived} futures in {hunt.seconds:.0f} s, {hunt.failed} failed", flush=True)

    telling = asyncio.create_task(tell())
    try:
        yield
    finally:
        telling.cancel()


async def _replay(args: argparse.Namespace) -> int:
    async with _lab_at_point(args) as (lab, _, point):
        ends = await _again(lab, point, args.future, args.times, args.workers)
    _report(ends)
    if len(ends) > 1:
        return _DIFFERS
    return 0 if next(iter(ends)).good else _FAILS


async def _tell(args: argparse.Namespace) -> int:
    async with _lab_at_point(args) as (lab, case, point):
        await _explain(lab, case, point, args.future, args.workers)
    return 0


async def _clean(_: argparse.Namespace) -> int:
    async with virtax.AsyncClient() as client:
        await Lab(client).clean(everything=True)
    return 0


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="badluck", description="Find the future in which your program fails, and live it again."
    )
    commands = parser.add_subparsers(required=True, metavar="COMMAND")

    def command(name: str, run: object, what: str) -> argparse.ArgumentParser:
        one = commands.add_parser(name, help=what, description=what)
        one.set_defaults(run=run)
        return one

    def on_a_case(one: argparse.ArgumentParser, times: int) -> None:
        one.add_argument("case", type=Path, help="a directory with a program 'run'")
        one.add_argument(
            "--kernel",
            type=Path,
            default=os.environ.get("BADLUCK_KERNEL"),
            help="the boot disk with badluck's kernel (default: $BADLUCK_KERNEL, or else the released one)",
        )
        one.add_argument(
            "--workers",
            type=int,
            default=_WORKERS,
            help="clones that live at a time (default: one more than processors here, at most 32)",
        )
        one.add_argument("--times", type=int, default=times, help="how often a future is lived again")

    one = command("hunt", _hunt, "Try futures until one fails. Exit status 1: one did.")
    on_a_case(one, 100)
    one.add_argument("--minutes", type=float, default=10.0, help="give up after this time")
    one.add_argument("--futures", type=int, default=10**9, help="give up after so many futures")
    one.add_argument("--start", type=int, default=0, help="number of the first future: another one on each machine")
    one.add_argument("--all", action="store_true", help="go on after the first failure")

    one = command("replay", _replay, "Live one future again. Exit status 1: it fails, 2: two runs of it differ.")
    on_a_case(one, 10)
    one.add_argument("future", type=Future.parse, help="the line that 'hunt' printed")

    one = command(
        "explain",
        _tell,
        "Tell where the tasks of one future were held, what the others did meanwhile, and when it was too late.",
    )
    on_a_case(one, 1)
    one.add_argument("future", type=Future.parse, help="the line that 'hunt' printed")

    command("clean", _clean, "Remove what killed runs of badluck left on the cluster.")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        return int(asyncio.run(args.run(args)))
    except (RuntimeError, ValueError, Gone, Silent, virtax.VirtaxError) as error:
        print(f"badluck: {error}", file=sys.stderr)
        return 3
    except KeyboardInterrupt:
        return 130
