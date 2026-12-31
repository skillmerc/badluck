"""Look for a future in which the case fails.

Trying random orders at every instruction would take for ever. Two things make it short. Tasks affect each other only
in system calls and in memory that both can reach, so a first few runs learn the addresses where that happens (the
kernel side is kernel/badluck/places.c). And most bugs of this kind need one or two unlucky pauses, not a wild order.
So a future is: some order of the tasks, some random numbers, and a few pauses, each at one of those addresses. In some
futures the tasks also take turns, as if each had a processor of its own.

Which task it has to be, and at which of its thousand visits, nobody knows. So in every other future it can be anybody,
again and again, at a few addresses that are close to each other: much of what goes wrong does so between two accesses
in one function.

A hunt that has found nothing after a while learns again, now with pauses: a program that is held up here and there
goes other ways.

Everything follows from the number of the future: future 723 of a case is the same on every machine.
"""

from __future__ import annotations

import random
import time
from collections.abc import AsyncGenerator, Callable, Iterator, Sequence
from contextlib import aclosing
from dataclasses import dataclass, replace
from functools import cached_property
from itertools import count, pairwise, takewhile
from math import log
from typing import TypeVar

import virtax

from .calls import PRIVATE
from .future import MOST_PAUSES, Future, Pause
from .lab import Lab
from .pool import at_a_time
from .wire import End, Lesson, Place, Silent, Wire

_LESSONS = 8  # the first futures have no pauses and learn where to put some
_LEARN_AGAIN = 1000  # after so many futures, and then each time after five times as many
_MOST_PAUSES = 6
_LONGEST = 3  # the longest pause is a third of a run, and at least half of them are not shorter than ...
_SPREAD = 33  # ... a hundredth of it. The others are anything between that and ...
_SHORTEST = 5.0  # ... so many microseconds. A test may wait for seconds, and what goes wrong in it takes one of them.
_TAKE_TURNS = 4  # one future in so many
_MOST_SPOTS = 3  # at which anybody is held
_NEAR = 256  # bytes of code at most between addresses that belong together
_MOST_NEAR = 6
_MOST_TIMES = 2000  # each takes the kernel a moment

Stretch = list[list[Place]]  # addresses close to each other, and for each the tasks that come to it
_T = TypeVar("_T")


@dataclass(frozen=True)
class Terrain:
    """What the first runs of a case taught: where tasks meet, and how long a run takes in its own time."""

    places: tuple[Place, ...]
    nanos: int

    @cached_property
    def kinds(self) -> list[list[Stretch]]:
        """The accesses to memory and the system calls among the places, if there are any, each as stretches of code.

        A program may have fifty threads that all do the same, and one that does something else, once. And most
        addresses are in a few long functions that every program has, to get memory or to start a thread. What is rare
        shall not get lost among them: a stretch with one address counts as much as one with fifty."""
        kinds: tuple[dict[tuple[int, int], list[Place]], ...] = ({}, {})
        for place in self.places:
            kinds[place.call >= 0].setdefault((place.address, place.code), []).append(place)
        return [_stretches([kind[key] for key in sorted(kind)]) for kind in kinds if kind]

    @cached_property
    def addresses(self) -> int:
        return len({(place.address, place.code) for place in self.places})

    @classmethod
    def of(cls, lessons: Sequence[Lesson]) -> Terrain:
        """`nanos` is of the first lessons, which have no pauses."""
        known: dict[tuple[int, int, int, int], Place] = {}
        for lesson in lessons:
            for place in lesson.places:
                if place.contested and place.code and place.call not in PRIVATE:
                    key = (place.pid, place.execs, place.address, place.code)
                    before = known.get(key, place)
                    known[key] = replace(before, seen=max(before.seen, lesson.arrivals(place)))
        return cls(tuple(known[key] for key in sorted(known)), max(one.end.nanos for one in lessons[:_LESSONS]))


def _stretches(addresses: list[list[Place]]) -> list[Stretch]:
    """Addresses in their order, cut where the next one is far away."""
    cuts = [n for n in range(1, len(addresses)) if addresses[n][0].address - addresses[n - 1][0].address > _NEAR]
    return [addresses[a:b] for a, b in pairwise([0, *cuts, len(addresses)])]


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
    if number < _LESSONS:  # tasks that take turns meet at more places
        return Future(number, number, turns=2 << number % 4 if number else 0)
    draw = random.Random(number).random  # of all of Random, only this is promised never to change
    turns = 2 << int(draw() * 4) if number % _TAKE_TURNS == _TAKE_TURNS - 1 else 0
    if not terrain.places:
        return Future(number, number, turns=turns)
    if draw() < 0.5:
        pauses = [_somebody(terrain, draw) for _ in range(1 + int(draw() * _MOST_PAUSES))]
    else:
        pauses = [pause for _ in range(1 + int(draw() * _MOST_SPOTS)) for pause in _anybody(terrain, draw)]
    return Future(number, number, tuple(pauses[:MOST_PAUSES]), turns)


def _one(of: Sequence[_T], draw: Callable[[], float]) -> _T:
    return of[int(draw() * len(of))]


def _somebody(terrain: Terrain, draw: Callable[[], float]) -> Pause:
    """One task is held once."""
    place = _one(_one(_one(_one(terrain.kinds, draw), draw), draw), draw)
    arrival = 1 + int(draw() * place.seen)
    return Pause(place.pid, place.execs, place.address, place.code, arrival, _length(terrain, draw))


def _anybody(terrain: Terrain, draw: Callable[[], float]) -> Iterator[Pause]:
    """Whoever comes to an address, or to one of some next to it, is held at every other visit. All of that together
    takes about a third of a run: many short pauses, or a few long ones."""
    stretch = _one(_one(terrain.kinds, draw), draw)
    here = _one(stretch, draw)
    near = [tasks for tasks in stretch if tasks is not here and abs(tasks[0].address - here[0].address) <= _NEAR]
    micros = _length(terrain, draw)
    times = min(max(1, int(2 * terrain.nanos / 1000 / _LONGEST / micros)), _MOST_TIMES)
    for tasks in (here, *(tasks for tasks in near if draw() < min(0.5, _MOST_NEAR / len(near)))):
        seen = sum(place.seen for place in tasks)
        first = 1 + int(draw() * max(1, seen - times + 1))
        yield Pause(0, 0, tasks[0].address, tasks[0].code, first, micros, first + times - 1)


def _parts() -> Iterator[tuple[range, bool]]:
    """Which futures are lived together, and whether they are lessons. What these teach is for the parts after them."""
    yield range(1), True
    yield range(1, _LESSONS), True
    first = _LESSONS
    for again in (_LEARN_AGAIN * 5**n for n in count()):
        yield range(first, again), False
        first = again + _LESSONS
        yield range(again, first), True


class Hunt:
    """Futures of one point, one number after the other, some of them at a time. Several machines that hunt the same
    get different numbers to `start` from."""

    def __init__(self, lab: Lab, point: virtax.Point, *, workers: int, start: int = 0) -> None:
        self.terrain = Terrain((), 0)
        self.lived = 0
        self.failed = 0
        self.silent: list[Future] = []  # no word from their machines for minutes: nobody knows how these end
        self.seconds = 0.0
        self._lab = lab
        self._point = point
        self._workers = workers
        self._start = start
        self._begun = 0.0
        self._lessons: list[Lesson] = []

    async def go(self, *, seconds: float, most: int) -> AsyncGenerator[Found]:
        """Tell each future that fails as soon as it does. Ends after `seconds`, or when `most` futures were lived."""
        self._begun = time.monotonic()
        for numbers, learns in _parts():
            in_time = takewhile(lambda n: n < most and (n < _LESSONS or self._clock() < seconds), numbers)
            async with aclosing(at_a_time(self._workers, (self._live(n, learns=learns) for n in in_time))) as ends:
                async for found in ends:
                    if found:
                        yield found
            if learns:
                self.terrain = Terrain.of(self._lessons)
            if numbers.stop >= most or (numbers.stop > _LESSONS and self._clock() >= seconds):
                return

    async def _learn(self, wire: Wire, future: Future, part: int) -> End:
        """The first lesson shows how much of a run can be watched. If that is not all, each of the others watches
        another part, from the first to the last."""
        since = 0
        if self._lessons:
            missing = max(0, self._lessons[0].end.nanos - self._lessons[0].until)
            since = missing * part // (_LESSONS - 1)
        lesson = await wire.learn(future, since)
        self._lessons.append(lesson)
        return lesson.end

    async def _live(self, number: int, *, learns: bool) -> Found | None:
        part = number % _LESSONS
        if number >= _LESSONS:
            number += self._start
        future = plan(number, self.terrain)
        try:
            end = await self._lab.with_clone(
                self._point, lambda wire: self._learn(wire, future, part) if learns else wire.run(future)
            )
        except Silent:
            if not self._lessons:  # not even the first, which has no pauses
                raise
            self.silent.append(future)
            return None
        self.lived += 1
        self.seconds = self._clock()
        if end.good:
            return None
        self.failed += 1
        return Found(number, future, end, self.seconds)

    def _clock(self) -> float:
        return time.monotonic() - self._begun
