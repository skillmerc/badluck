import asyncio
import time
from collections.abc import Awaitable, Callable
from typing import cast

import virtax

from badluck.future import MOST_PAUSES, Future
from badluck.hunt import Hunt, Terrain, plan
from badluck.lab import Lab
from badluck.wire import End, Lesson, Place, Spot

PLACES = tuple(Place(100 + n % 3, 2, 0x400000 + n, 256 * n, n, n + 1, 1, Spot("/case/x", n), "x") for n in range(40))
TERRAIN = Terrain(PLACES, 30_000_000)
NINE = "seed=9 rand=9 pauses=101.2:400022~2200*18+7538,100.2:400018~1800*10+2058,100.2:400006~0600*1+395"
TEN = "seed=10 rand=10 pauses=any:400008~0800*1-35+561,any:400007~0700*1-35+561,any:400011~1100*1-35+561,any:400016~1600*1-35+561,any:400017~1700*1-35+561,any:400018~1800*1-35+561,any:400020~2000*1-35+561,any:400026~2600*4-38+561,any:40001f~1f00*1-2000+9,any:400008~0800*1-2000+9,any:400011~1100*1-2000+9,any:400015~1500*1-2000+9,any:400021~2100*1-2000+9"


def test_a_number_always_means_the_same_future() -> None:
    # Written down once: with a change here every number that is written down somewhere means something else.
    assert str(plan(9, TERRAIN)) == NINE
    assert str(plan(10, TERRAIN)) == TEN


def test_pauses_are_where_and_as_long_as_they_may_be() -> None:
    seen = {place.address: place for place in PLACES}
    futures = [plan(number, TERRAIN) for number in range(8, 2008)]
    pauses = [pause for future in futures for pause in future.pauses]
    single = [pause for pause in pauses if pause.pid]
    assert 0.4 < sum(future.pauses[0].pid > 0 for future in futures) / len(futures) < 0.6
    assert max(len(future.pauses) for future in futures) <= MOST_PAUSES
    assert {pause.address for pause in single} == {pause.address for pause in pauses if not pause.pid} == set(seen)
    assert all(
        pause.pid == seen[pause.address].pid and 1 <= pause.arrival <= seen[pause.address].seen and pause.times == 1
        for pause in single
    )
    assert all(5 <= pause.micros <= 10_000 for pause in pauses)
    assert 0.5 < sum(pause.micros >= 300 for pause in pauses) / len(pauses) < 0.9
    assert all(pause.times * pause.micros <= 2 * 10_000 for pause in pauses)


def test_one_that_does_something_else_is_not_lost_among_many_that_do_the_same() -> None:
    many = [Place(100 + n, 2, 0x400000 + 0x1000 * m, 7, -1, 1, 1, Spot("/case/x", m), "x") for n in range(50) for m in range(9)]
    one = Place(99, 2, 0x500000, 7, -1, 1, 1, Spot("/case/x", 99), "x")
    futures = [plan(number, Terrain((one, *many), 30_000_000)) for number in range(8, 1008)]
    assert sum(any(pause.address == one.address for pause in future.pauses) for future in futures) > 100


def test_the_first_futures_have_no_pauses() -> None:
    assert all(not plan(number, TERRAIN).pauses for number in range(8))


def test_what_lessons_teach() -> None:
    def place(call: int, seen: int, contested: int, address: int = 0x40, code: int = 7) -> Place:
        return Place(100, 2, address, code, call, seen, contested, Spot("/case/x", address), "x")

    fcntl, getpid, memory = 72, 39, -1
    first = End("done", 0, 9, 9, 5_000_000, "0" * 16, "0" * 16, "")
    second = End("done", 0, 9, 9, 7_000_000, "1" * 16, "0" * 16, "")
    terrain = Terrain.of(
        [
            Lesson(first, (place(fcntl, 3, 1), place(getpid, 9, 9, 0x50), place(memory, 2, 0, 0x60)), 0, 5_000_000),
            Lesson(second, (place(fcntl, 8, 4), place(memory, 5, 5, 0x30), place(fcntl, 9, 9, code=0)), 0, 7_000_000),
        ]
    )
    assert terrain == Terrain((place(memory, 5, 5, 0x30), place(fcntl, 8, 1)), 7_000_000)


class Quick:
    """A lab, and a clone of it, in which every future ends well at once."""

    async def with_clone(self, _: virtax.Point, use: Callable[["Quick"], Awaitable[End]]) -> End:
        return await use(self)

    async def run(self, _: Future) -> End:
        return End("done", 0, 1, 1, 1000, "0" * 16, "0" * 16, "")

    async def learn(self, future: Future, _: int) -> Lesson:
        return Lesson(await self.run(future), PLACES, 0, 1000)


def test_a_hunt_ends_when_its_time_is_over() -> None:
    hunt = Hunt(cast(Lab, Quick()), cast(virtax.Point, None), workers=2)

    async def go() -> None:
        async for _ in hunt.go(seconds=0.2, most=10**9):
            raise AssertionError("nothing fails here")

    begun = time.monotonic()
    asyncio.run(go())
    assert hunt.lived > 8
    assert time.monotonic() - begun < 5
