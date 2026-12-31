# SPDX-License-Identifier: AGPL-3.0-only
import asyncio
import time
from collections.abc import Awaitable, Callable
from dataclasses import replace
from typing import cast

import virtax

from badluck.future import MOST_PAUSES, Future
from badluck.hunt import Hunt, Terrain, plain, plan
from badluck.lab import Lab
from badluck.wire import End, Lesson, Place, Silent, Spot

PLACES = tuple(Place(100 + n % 3, 2, 0x400000 + n, 256 * n, n, n + 1, 1, Spot("/case/x", n), "x") for n in range(40))
TERRAIN = Terrain(PLACES, 30_000_000)
NINE = (
    "seed=9 rand=9 pauses="
    "any:400022~2200*1+508,any:400023~2300*1+508,any:400018~1800*1+508,any:40001c~1c00*4+508,"
    "any:400006~0600*1+508,any:400014~1400*17+508,any:40001e~1e00*3+508,any:400004~0400*1+508,"
    "any:40001d~1d00*4+508,any:40000a~0a00*1+508,any:400020~2000*2+508,any:400023~2300*1+508,"
    "any:400013~1300*1+508,any:400024~2400*1+508,any:400004~0400*2+508,any:400008~0800*1+508,"
    "any:400015~1500*1+508,any:400013~1300*16+508,any:40000f~0f00*6+508,any:400017~1700*1+508,"
    "any:400026~2600*1+508,any:400018~1800*1+508,any:400027~2700*40+508,any:40001c~1c00*25+508,"
    "any:400018~1800*1+508,any:40001a~1a00*7+508,any:400003~0300*1+508,any:400017~1700*4+508,"
    "any:400027~2700*8+508,any:40001f~1f00*3+508,any:400008~0800*2+508,any:400003~0300*2+508"
)
TEN = "seed=10 rand=10 pauses=102.2:400020~2000*1+3178,100.2:400027~2700*9+16,100.2:40001b~1b00*22+337"
TWENTY_TWO = (
    "seed=22 rand=22 pauses="
    "any:400007~0700*1-277+72,any:40000b~0b00*1-277+72,any:40001e~1e00*1-277+72,any:400022~2200*1-277+72,"
    "any:400024~2400*1-277+72"
)


def test_a_number_always_means_the_same_future() -> None:
    # Written down once: with a change here every number that is written down somewhere means something else.
    assert str(plan(9, TERRAIN)) == NINE
    assert str(plan(10, TERRAIN)) == TEN
    assert str(plan(22, TERRAIN)) == TWENTY_TWO


def test_pauses_are_where_and_as_long_as_they_may_be() -> None:
    seen = {place.address: place for place in PLACES}
    futures = [plan(number, TERRAIN) for number in range(8, 2008)]
    pauses = [pause for future in futures for pause in future.pauses]
    single = [pause for pause in pauses if pause.pid]
    assert 0.2 < sum(future.pauses[0].pid > 0 for future in futures) / len(futures) < 0.3
    assert max(len(future.pauses) for future in futures) <= MOST_PAUSES
    assert {pause.address for pause in single} == {pause.address for pause in pauses if not pause.pid} == set(seen)
    assert all(
        pause.pid == seen[pause.address].pid and 1 <= pause.arrival <= seen[pause.address].seen and pause.times == 1
        for pause in single
    )
    assert all(5 <= pause.micros <= 10_000 for pause in pauses)
    assert 0.5 < sum(pause.micros >= 300 for pause in single) / len(single) < 0.9
    assert all(pause.times * pause.micros <= 2 * 10_000 for pause in pauses)


def test_in_every_other_future_whoever_comes_to_one_of_many_addresses_is_held_once() -> None:
    futures = [plan(number, TERRAIN) for number in range(8, 2008)]
    many = [
        future.pauses
        for future in futures
        if len(future.pauses) == MOST_PAUSES and all(pause.pid == 0 and pause.times == 1 for pause in future.pauses)
    ]
    assert 0.45 < len(many) / len(futures) < 0.55
    assert all(len({pause.micros for pause in pauses}) == 1 for pauses in many)
    assert all(sum(pause.micros for pause in pauses) <= 2 * 30_000 for pauses in many)
    assert {pause.address for pauses in many for pause in pauses} == {place.address for place in PLACES}


def test_a_short_function_is_not_lost_among_long_ones() -> None:
    long = [
        Place(100, 2, 0x400000 + 0x10000 * m + 8 * n, 7, -1, 1, 1, Spot("/case/x", m), "x")
        for m in range(9)
        for n in range(99)
    ]
    short = Place(100, 2, 0x500000, 7, -1, 1, 1, Spot("/case/x", 99), "x")
    terrain = Terrain((*long, short), 30_000_000)
    assert [len(stretch) for stretch in terrain.kinds[0]] == [*[99] * 9, 1]
    assert terrain.addresses == 9 * 99 + 1
    futures = [plan(number, terrain) for number in range(8, 1008)]
    assert sum(any(pause.address == short.address for pause in future.pauses) for future in futures) > 100


def test_one_that_does_something_else_is_not_lost_among_many_that_do_the_same() -> None:
    many = [
        Place(100 + n, 2, 0x400000 + 0x1000 * m, 7, -1, 1, 1, Spot("/case/x", m), "x")
        for n in range(50)
        for m in range(9)
    ]
    one = Place(99, 2, 0x500000, 7, -1, 1, 1, Spot("/case/x", 99), "x")
    futures = [plan(number, Terrain((one, *many), 30_000_000)) for number in range(8, 1008)]
    assert sum(any(pause.address == one.address for pause in future.pauses) for future in futures) > 100


def test_the_first_futures_have_no_pauses() -> None:
    assert [plain(number) for number in range(5)] == [
        *(Future(number, number, turns=turns) for number, turns in enumerate((0, 4, 8, 16, 0)))
    ]


def test_what_lessons_teach() -> None:
    def place(call: int, seen: int, contested: int, address: int = 0x40, code: int = 7) -> Place:
        return Place(100, 2, address, code, call, seen, contested, Spot("/case/x", address), "x")

    fcntl, getpid, memory = 72, 39, -1
    first = End("done", 0, 9, 9, 5_000_000, "0" * 16, "0" * 16, "")
    second = End("done", 0, 9, 9, 7_000_000, "1" * 16, "0" * 16, "")
    terrain = Terrain.of(
        [
            Lesson(first, (place(fcntl, 3, 1), place(getpid, 9, 9, 0x50), place(memory, 2, 0, 0x60)), 0, 5_000_000),
            Lesson(
                second, (place(fcntl, 8, 4), place(memory, 5, 5, 0x30), place(fcntl, 9, 9, code=0)), 0, 7_000_000, 3
            ),
        ]
    )
    assert terrain == Terrain((place(memory, 5, 5, 0x30), place(fcntl, 8, 1)), 7_000_000, lost=3)


def test_arrivals_in_all_parts_of_a_run_are_added_and_others_estimated() -> None:
    def seen(*parts: tuple[int, int, int]) -> tuple[int, float]:
        end = End("done", 0, 9, 9, 1000, "0" * 16, "0" * 16, "")
        lessons = [
            Lesson(end, (Place(100, 2, 0x40, 7, -1, times, 1, Spot("/case/x", 0x40), "x"),), since, until)
            for times, since, until in parts
        ]
        terrain = Terrain.of(lessons)
        return terrain.places[0].seen, terrain.watched

    assert seen((3, 0, 1000), (5, 0, 1000), (4, 0, 1000)) == (5, 1.0), "the same part"
    assert seen((3, 0, 600), (5, 0, 700), (2, 600, 1000)) == (7, 1.0)
    assert seen((3, 0, 100), (2, 500, 600)) == (25, 0.2)


class Quick:
    """A lab, and a clone of it, in which every future ends well at once. A lesson sees 300 of its 1000 nanoseconds."""

    def __init__(self) -> None:
        self.learnt: list[tuple[int, bool, int]] = []

    async def with_clone(self, _: virtax.Point, use: Callable[["Quick"], Awaitable[End]]) -> End:
        return await use(self)

    async def run(self, _: Future) -> End:
        return End("done", 0, 1, 1, 1000, "0" * 16, "0" * 16, "")

    async def learn(self, future: Future, since: int) -> Lesson:
        self.learnt.append((future.seed, bool(future.pauses), since))
        return Lesson(await self.run(future), PLACES, since, min(1000, since + 300))


def test_a_hunt_ends_when_its_time_is_over() -> None:
    hunt = Hunt(cast(Lab, Quick()), cast(virtax.Point, None), workers=2)

    async def go() -> None:
        async for _ in hunt.go(seconds=0.2, most=10**9):
            raise AssertionError("nothing fails here")

    begun = time.monotonic()
    asyncio.run(go())
    assert hunt.lived > 8
    assert time.monotonic() - begun < 5


def test_a_hunt_learns_from_all_parts_of_a_run_and_later_once_more_with_pauses() -> None:
    lab = Quick()
    hunt = Hunt(cast(Lab, lab), cast(virtax.Point, None), workers=3)

    async def go() -> None:
        async for _ in hunt.go(seconds=1000, most=5010):
            raise AssertionError("nothing fails here")

    asyncio.run(go())
    assert hunt.lived == 5010
    # four lessons, four more, 50 futures, the next four lessons ...
    assert sorted(lab.learnt[:16]) == [
        (first + n, False, since) for first, since in ((0, 0), (4, 300), (58, 600), (112, 900)) for n in range(4)
    ]
    assert sorted(lab.learnt[16:]) == [
        *(
            (1000 + first + n, True, since)
            for first, since in ((0, 0), (4, 300), (58, 600), (112, 900))
            for n in range(4)
        ),
        *((5000 + n, True, n // 4 * 300) for n in range(8)),
    ]


def test_a_run_that_is_too_long_to_be_watched_is_seen_here_and_there() -> None:
    class Long(Quick):
        async def learn(self, future: Future, since: int) -> Lesson:
            return replace(await super().learn(future, since), until=since + 1)

    lab = Long()

    async def go() -> None:
        async for _ in Hunt(cast(Lab, lab), cast(virtax.Point, None), workers=1).go(seconds=9, most=300):
            raise AssertionError("nothing fails here")

    asyncio.run(go())
    assert [since for _, _, since in lab.learnt[::4]] == [0, 166, 333, 500, 666, 833]


def test_a_run_that_one_lesson_can_watch_is_watched_twice() -> None:
    class Short(Quick):
        async def learn(self, future: Future, since: int) -> Lesson:
            return replace(await super().learn(future, since), until=1000)

    lab = Short()

    async def go() -> None:
        async for _ in Hunt(cast(Lab, lab), cast(virtax.Point, None), workers=1).go(seconds=9, most=1010):
            raise AssertionError("nothing fails here")

    asyncio.run(go())
    assert [(number, since) for number, _, since in lab.learnt] == [(n, 0) for n in (*range(8), *range(1000, 1004))]


def test_a_hunt_on_another_machine_lives_other_futures() -> None:
    lived: list[int] = []

    class Lazy(Quick):
        async def run(self, future: Future) -> End:
            lived.append(future.seed)
            return await super().run(future)

    async def go() -> None:
        async for _ in Hunt(cast(Lab, Lazy()), cast(virtax.Point, None), workers=2, start=500).go(seconds=9, most=20):
            raise AssertionError("nothing fails here")

    asyncio.run(go())
    assert sorted(lived) == [*range(8), *range(508, 520)]


def test_a_clone_that_never_answers_does_not_end_a_hunt() -> None:
    class Deaf(Quick):
        async def run(self, future: Future) -> End:
            if future.seed == 20:
                raise Silent("not a word")
            return await super().run(future)

    hunt = Hunt(cast(Lab, Deaf()), cast(virtax.Point, None), workers=2)

    async def go() -> None:
        async for _ in hunt.go(seconds=9, most=40):
            raise AssertionError("nothing fails here")

    asyncio.run(go())
    assert hunt.lived == 39
    assert [future.seed for future in hunt.silent] == [20]
