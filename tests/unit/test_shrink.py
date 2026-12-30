import asyncio
from collections.abc import Callable

from badluck.future import Future, Pause
from badluck.shrink import shrink

LONG = Future(5, 5, tuple(Pause(100 + n, 2, 0x1000 * n, 7, n + 1, 9000) for n in range(6)), 2)


def shrunk(fails: Callable[[Future], bool]) -> tuple[Future, int]:
    asked = 0

    async def ask(future: Future) -> bool:
        nonlocal asked
        asked += 1
        return fails(future)

    return asyncio.run(shrink(LONG, ask)), asked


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
