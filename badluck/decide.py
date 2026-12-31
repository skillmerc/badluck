# SPDX-License-Identifier: AGPL-3.0-only
"""When was it decided that a future fails?

A failure shows long after its cause. So take points inside the failing future, and let clones go on from there into
other futures, with another order and other random numbers. As long as one of them ends well, nothing is decided. When
none does, it is too late: what makes the case fail has happened. That stays so until the end, which makes this a
binary search. It ends at one system call of one task.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from contextlib import aclosing
from dataclasses import dataclass

import virtax

from .future import Future
from .lab import Lab
from .pool import at_a_time
from .wire import Moment

OTHERS = 40  # futures that are tried from one moment


@dataclass(frozen=True, slots=True)
class Decision:
    """From `moment` on all of OTHERS fail, and one step earlier `before` of them. No moment: they always fail."""

    moment: Moment | None
    before: int


async def first_hopeless(hopeless: Callable[[int], Awaitable[bool]], last: int) -> int:
    """The first of the numbers 1 ... `last` that is hopeless. So are all after it, and `last` is known to be."""
    hope, late = 0, last
    while late - hope > 1:
        middle = (hope + late) // 2
        if await hopeless(middle):
            late = middle
        else:
            hope = middle
    return late


async def decide(lab: Lab, point: virtax.Point, future: Future, exits: int, workers: int) -> Decision:
    """Find the moment at which it is decided that `future` fails. It leaves the kernel `exits` times until it ends."""

    async def good(start: virtax.Point, enough: int) -> int:
        """How many other futures end well from here. Stops counting when it is `enough`."""
        others = (lab.live(start, Future(number, number)) for number in range(1, OTHERS + 1))
        count = 0
        async with aclosing(at_a_time(workers, others)) as ends:
            async for end in ends:
                count += end.good
                if count >= enough:
                    break
        return count

    async def look(exit_number: int, enough: int) -> tuple[Moment, int]:
        moment, start = await lab.point_within(point, future, exit_number)
        try:
            return moment, await good(start, enough)
        finally:
            await lab.forget(start)

    async def hopeless(exit_number: int) -> bool:
        return (await look(exit_number, 1))[1] == 0

    late = await first_hopeless(hopeless, exits)
    ways_out = await good(point, OTHERS) if late == 1 else (await look(late - 1, OTHERS))[1]
    if not ways_out:
        return Decision(None, OTHERS)
    moment, _ = await look(late, 1)
    return Decision(moment, OTHERS - ways_out)
