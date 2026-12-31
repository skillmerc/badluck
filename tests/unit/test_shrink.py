# SPDX-License-Identifier: AGPL-3.0-only
import asyncio
from collections.abc import Callable

from badluck.future import Future, Pause
from badluck.shrink import shrink

LONG = Future(5, 5, tuple(Pause(100 + n, 2, 0x1000 * n, 7, n + 1, 9000) for n in range(6)), 2)


def shrunk(fails: Callable[[Future], bool], future: Future = LONG) -> tuple[Future, int]:
    asked = 0

    async def ask(future: Future) -> bool:
        nonlocal asked
        asked += 1
        return fails(future)

    return asyncio.run(shrink(future, ask)), asked


def test_only_the_pause_that_matters_stays() -> None:
    small, asked = shrunk(lambda future: any(pause.pid == 103 and pause.micros >= 2100 for pause in future.pauses))
    assert not small.turns
    assert [pause.pid for pause in small.pauses] == [103]
    assert 2100 <= small.pauses[0].micros <= 2400
    assert asked < 30


def test_two_pauses_that_need_each_other_stay() -> None:
    def fails(future: Future) -> bool:
        return {101, 104} <= {pause.pid for pause in future.pauses if pause.micros >= 50}

    small, _ = shrunk(fails)
    assert [pause.pid for pause in small.pauses] == [101, 104]
    assert all(50 <= pause.micros <= 56 for pause in small.pauses)


def test_a_failure_that_needs_no_pause() -> None:
    small, _ = shrunk(lambda future: future.seed == 5)
    assert small == Future(5, 5)


def test_a_failure_that_needs_the_turns() -> None:
    small, _ = shrunk(lambda future: future.turns == 2)
    assert small == Future(5, 5, turns=2)


def test_of_many_arrivals_the_one_that_matters_is_found() -> None:
    crowd = Future(5, 5, (Pause(0, 0, 0x40, 7, 1, 90, last=5000), Pause(0, 0, 0x50, 7, 200, 90, last=900)))

    def fails(future: Future) -> bool:
        return any(p.address == 0x50 and p.arrival <= 737 < p.arrival + p.times and p.micros > 9 for p in future.pauses)

    small, asked = shrunk(fails, crowd)
    assert [(pause.address, pause.arrival, pause.times) for pause in small.pauses] == [(0x50, 737, 1)]
    assert small.pauses[0].micros == 10
    assert asked < 40


def test_arrivals_that_need_each_other_stay() -> None:
    crowd = Future(5, 5, (Pause(0, 0, 0x40, 7, 1, 90, last=1000),))
    small, _ = shrunk(lambda future: any(p.arrival <= 400 and p.last >= 403 for p in future.pauses), crowd)
    assert [(pause.arrival, pause.last) for pause in small.pauses] == [(400, 403)]
