"""Look for a future in which the case fails.

Trying random orders at every instruction would take for ever. Two things make it short. Tasks affect each other only
in system calls and in memory that both can reach, so a first few runs learn the addresses where that happens (the
kernel side is kernel/badluck/places.c). And most bugs of this kind need one or two unlucky pauses, not a wild order.
So a future is: some order of the tasks, some random numbers, and a few pauses, each at one of those addresses. In some
futures the tasks also take turns, as if each had a processor of its own.

Everything follows from the number of the future: future 723 of a case is the same on every machine.
"""

from __future__ import annotations

import random
import time
from collections.abc import AsyncGenerator, Callable, Sequence
from contextlib import aclosing
from dataclasses import dataclass, replace
from functools import cached_property
from itertools import takewhile
from math import log

import virtax

from .calls import PRIVATE
from .future import Future, Pause
from .lab import Lab
from .pool import at_a_time
from .wire import End, Lesson, Place, Wire

_LESSONS = 8  # the first futures have no pauses and learn where to put some
_MOST_PAUSES = 6
_LONGEST = 3  # the longest pause is a third of a run, and at least half of them are not shorter than ...
_SPREAD = 33  # ... a hundredth of it. The others are anything between that and ...
_SHORTEST = 5.0  # ... so many microseconds. A test may wait for seconds, and what goes wrong in it takes one of them.
_TAKE_TURNS = 4  # one future in so many


@dataclass(frozen=True)
class Terrain:
    """What the first runs of a case taught: where tasks meet, and how long a run takes in its own time."""

    places: tuple[Place, ...]
    nanos: int

    @cached_property
    def kinds(self) -> list[list[list[Place]]]:
        """The accesses to memory and the system calls among the places, if there are any.

        Each is a list of addresses, and for each address there are the tasks that come to it. A program may have fifty
        threads that all do the same, and one that does something else, once. That one shall not get lost among them."""
        kinds: tuple[dict[tuple[int, int], list[Place]], ...] = ({}, {})
        for place in self.places:
            kinds[place.call >= 0].setdefault((place.address, place.code), []).append(place)
        return [list(kind.values()) for kind in kinds if kind]

    @classmethod
    def of(cls, lessons: Sequence[Lesson]) -> Terrain:
        known: dict[tuple[int, int, int, int], Place] = {}
        for lesson in lessons:
            for place in lesson.places:
                if place.contested and place.code and place.call not in PRIVATE:
                    key = (place.pid, place.execs, place.address, place.code)
                    before = known.get(key, place)
                    known[key] = replace(before, seen=max(before.seen, lesson.arrivals(place)))
        return cls(tuple(known[key] for key in sorted(known)), max(lesson.end.nanos for lesson in lessons))


@dataclass(frozen=True, slots=True)
class Found:
    """A future in which the case failed, and how many seconds into the hunt that was."""

    number: int
    future: Future
    end: End
    seconds: float


def _length(terrain: Terrain, draw: Callable[[], float]) -> int:
    """How long a pause takes, in microseconds. Each order of magnitude is as likely as another."""
    longest = max(1.0, terrain.nanos / 1000 / _LONGEST)
    long = longest / _SPREAD
    short = min(0.5, log(long / _SHORTEST) / log(longest / _SHORTEST)) if long > _SHORTEST else 0.0
    if draw() >= short:
        return max(1, int(longest * _SPREAD ** -draw()))
    return int(_SHORTEST * (long / _SHORTEST) ** draw())


def plan(number: int, terrain: Terrain) -> Future:
    """Future `number` of a case."""
    draw = random.Random(number).random  # of all of Random, only this is promised never to change
    turns = 2 << int(draw() * 4) if number % _TAKE_TURNS == _TAKE_TURNS - 1 else 0
    if number < _LESSONS or not terrain.places:
        return Future(number, number, turns=turns)
    kinds = terrain.kinds
    pauses = []
    for _ in range(1 + int(draw() * _MOST_PAUSES)):
        kind = kinds[int(draw() * len(kinds))]
        tasks = kind[int(draw() * len(kind))]
        place = tasks[int(draw() * len(tasks))]
        arrival = 1 + int(draw() * place.seen)
        pauses.append(Pause(place.pid, place.execs, place.address, place.code, arrival, _length(terrain, draw)))
    return Future(number, number, tuple(pauses), turns)


class Hunt:
    """Futures of one point, one number after the other, some of them at a time."""

    def __init__(self, lab: Lab, point: virtax.Point, *, workers: int) -> None:
        self.terrain = Terrain((), 0)
        self.lived = 0
        self.failed = 0
        self.seconds = 0.0
        self._lab = lab
        self._point = point
        self._workers = workers
        self._begun = 0.0
        self._lessons: list[Lesson] = []

    async def go(self, *, seconds: float, most: int) -> AsyncGenerator[Found]:
        """Tell each future that fails as soon as it does. Ends after `seconds`, or when `most` futures were lived."""
        self._begun = time.monotonic()
        in_time = takewhile(lambda _: self._clock() < seconds, range(_LESSONS, most))
        for numbers in (range(min(1, most)), range(1, min(_LESSONS, most)), in_time):
            async with aclosing(at_a_time(self._workers, map(self._live, numbers))) as ends:
                async for found in ends:
                    if found:
                        yield found
            self.terrain = Terrain.of(self._lessons)

    async def _learn(self, wire: Wire, number: int) -> End:
        """The first lesson shows how much of a run can be watched. If that is not all, the others watch other parts."""
        since = 0
        if self._lessons and (missing := self._lessons[0].end.nanos - self._lessons[0].until):
            since = self._lessons[0].until + missing * (number - 1) // (_LESSONS - 1)
        lesson = await wire.learn(plan(number, self.terrain), since)
        self._lessons.append(lesson)
        return lesson.end

    async def _live(self, number: int) -> Found | None:
        future = plan(number, self.terrain)
        end = await self._lab.with_clone(
            self._point, lambda wire: self._learn(wire, number) if number < _LESSONS else wire.run(future)
        )
        self.lived += 1
        self.seconds = self._clock()
        if end.good:
            return None
        self.failed += 1
        return Found(number, future, end, self.seconds)

    def _clock(self) -> float:
        return time.monotonic() - self._begun
