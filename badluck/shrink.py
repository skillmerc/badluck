"""Make a failing future as small as it gets: no turns, fewer pauses, then shorter ones."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import replace

from .future import Future

_CLOSE_ENOUGH = 1.1


async def shrink(future: Future, fails: Callable[[Future], Awaitable[bool]]) -> Future:
    """The smallest future on the way down from `future` that still fails. `future` itself has to."""
    if future.turns and await fails(replace(future, turns=0)):
        future = replace(future, turns=0)
    index = 0
    while index < len(future.pauses):
        fewer = replace(future, pauses=future.pauses[:index] + future.pauses[index + 1 :])
        if await fails(fewer):
            future, index = fewer, 0
        else:
            index += 1
    for index, pause in enumerate(future.pauses):
        works, too_short = pause.micros, 0
        while works > too_short + 1 and works > too_short * _CLOSE_ENOUGH:
            middle = (works + too_short) // 2
            shorter = (*future.pauses[:index], replace(pause, micros=middle), *future.pauses[index + 1 :])
            if await fails(replace(future, pauses=shorter)):
                future, works = replace(future, pauses=shorter), middle
            else:
                too_short = middle
    return future
