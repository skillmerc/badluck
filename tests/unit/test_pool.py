# SPDX-License-Identifier: AGPL-3.0-only
import asyncio
from contextlib import aclosing

from badluck.pool import at_a_time


def test_no_more_than_the_limit_at_once_and_everything_is_done() -> None:
    now = most = 0

    async def one(number: int) -> int:
        nonlocal now, most
        now += 1
        most = max(most, now)
        await asyncio.sleep(0.001 * (number % 3))
        now -= 1
        return number

    async def main() -> list[int]:
        return [number async for number in at_a_time(4, map(one, range(50)))]

    assert sorted(asyncio.run(main())) == list(range(50))
    assert most == 4


def test_closing_stops_what_runs_and_starts_nothing_new() -> None:
    begun: list[int] = []
    tidied: list[int] = []

    async def one(number: int) -> int:
        begun.append(number)
        try:
            await asyncio.sleep(0 if number == 0 else 60)
        finally:
            tidied.append(number)
        return number

    async def main() -> None:
        async with aclosing(at_a_time(3, map(one, range(100)))) as results:
            async for number in results:
                assert number == 0
                break

    asyncio.run(main())
    assert sorted(begun) == sorted(tidied) == [0, 1, 2]
