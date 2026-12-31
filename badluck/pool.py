# SPDX-License-Identifier: AGPL-3.0-only
"""Do many things, a few at a time."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator, Coroutine, Iterator
from itertools import islice
from typing import Any, TypeVar

T = TypeVar("T")


async def at_a_time(limit: int, work: Iterator[Coroutine[Any, Any, T]]) -> AsyncGenerator[T]:
    """Run what `work` gives, at most `limit` at once, and yield each result as it comes.

    `work` is asked for the next one only when there is room for it. Close the generator to stop what still runs."""
    running: set[asyncio.Task[T]] = set()
    try:
        while True:
            running |= {asyncio.create_task(one) for one in islice(work, limit - len(running))}
            if not running:
                return
            done, running = await asyncio.wait(running, return_when=asyncio.FIRST_COMPLETED)
            for task in done:
                yield task.result()
    finally:
        for task in running:
            task.cancel()
        await asyncio.gather(*running, return_exceptions=True)
