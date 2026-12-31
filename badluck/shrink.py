# SPDX-License-Identifier: AGPL-3.0-only
"""Make a failing future as small as it gets: no turns, fewer pauses, each for one arrival only, then shorter ones."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import replace

from .future import Future, Pause

_CLOSE_ENOUGH = 1.1

Fails = Callable[[Future], Awaitable[bool]]


async def shrink(future: Future, fails: Fails) -> Future:
    """The smallest future on the way down from `future` that still fails. `future` itself has to."""
    if future.turns and await fails(replace(future, turns=0)):
        future = replace(future, turns=0)
    future = await _fewer(future, fails)
    for index, pause in enumerate(future.pauses):
        if pause.times > 1:
            future = await _narrower(future, index, fails)
    future = await _fewer(future, fails)
    for index in range(len(future.pauses)):
        future = await _shorter(future, index, fails)
    return future


def _with(future: Future, index: int, *pauses: Pause) -> Future:
    return replace(future, pauses=(*future.pauses[:index], *pauses, *future.pauses[index + 1 :]))


async def _fewer(future: Future, fails: Fails) -> Future:
    index = 0
    while index < len(future.pauses):
        if await fails(fewer := _with(future, index)):
            future, index = fewer, 0
        else:
            index += 1
    return future


async def _narrower(future: Future, index: int, fails: Fails) -> Future:
    """Leave out arrivals from either end of the range, half of them, then a quarter, and so on."""
    step = future.pauses[index].times // 2
    while step:
        pause = future.pauses[index]
        for narrower in (
            replace(pause, arrival=pause.arrival + step),
            replace(pause, last=pause.last - step),
        ):
            if pause.times > step and await fails(smaller := _with(future, index, narrower)):
                future = smaller
                break
        else:
            step //= 2
            continue
        step = min(step, future.pauses[index].times // 2)
    return future


async def _shorter(future: Future, index: int, fails: Fails) -> Future:
    works, too_short = future.pauses[index].micros, 0
    while works > too_short + 1 and works > too_short * _CLOSE_ENOUGH:
        middle = (works + too_short) // 2
        if await fails(shorter := _with(future, index, replace(future.pauses[index], micros=middle))):
            future, works = shorter, middle
        else:
            too_short = middle
    return future
