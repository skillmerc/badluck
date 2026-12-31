# SPDX-License-Identifier: AGPL-3.0-only
"""Look for a future in which the case fails.

Trying random orders at every instruction would take for ever. Two things make it short. Tasks affect each other only
in system calls and in memory that both can reach, so a first few runs learn the addresses where that happens (the
kernel side is kernel/badluck/places.c). And most bugs of this kind need one or two unlucky pauses, not a wild order.
So a future is: some order of the tasks, some random numbers, and a few pauses, each at one of those addresses. In some
futures the tasks also take turns, as if each had a processor of its own.

Which task it has to be, and at which of its thousand visits, nobody knows. So there are three kinds of futures. In
one, a task is held here, another one there. In the next it can be anybody, again and again, at a few addresses that are
close to each other: much of what goes wrong does so between two accesses in one function. And a large program has
thousands of addresses, of which one matters. So in every other future whoever comes is held at many of them, once.

One lesson can only watch so much, and what it has not seen no pause will ever hit. So the next ones go on from there
until a whole run was seen, with some futures in between. A hunt that has found nothing after a while learns again, now
with pauses: a program that is held up here and there goes other ways.

Everything follows from the number of the future: future 723 of a case is the same on every machine.
"""

from __future__ import annotations

import random
import time
from collections.abc import AsyncGenerator, Callable, Iterable, Iterator, Sequence
from contextlib import aclosing
from dataclasses import dataclass, replace
from functools import cached_property
from itertools import pairwise, takewhile
from math import log
from typing import TypeVar

import virtax

from .calls import PRIVATE
from .future import MOST_PAUSES, Future, Pause
from .lab import Lab
from .pool import at_a_time
from .wire import End, Lesson, Place, Silent, Wire

_ROUND = 4  # so many lessons watch the same part of a run
_MOST_ROUNDS = 6
_BETWEEN = 50  # futures from the second round on, before the next one: a lesson takes long
_LEARN_AGAIN = 1000  # after so many futures, and then each time after ...
_MORE = 5  # ... times as many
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
    watched: float = 1.0  # so much of a run, as a share, was seen by one lesson or another
    lost: int = 0  # accesses that no lesson could count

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
        """Each lesson has counted the arrivals in one part of a run, so these are added up. If parts are missing, what
        happened there is estimated. `nanos` is of the first lessons, which have no pauses."""
        known: dict[tuple[int, int, int, int], Place] = {}
        seen: dict[tuple[int, int, int, int], dict[int, int]] = {}
        watched: dict[int, int] = {}
        for lesson in lessons:
            watched[lesson.since] = max(watched.get(lesson.since, 0), lesson.until - lesson.since)
            for place in lesson.places:
                if place.contested and place.code and place.call not in PRIVATE:
                    key = (place.pid, place.execs, place.address, place.code)
                    known.setdefault(key, place)
                    part = lesson.since if place.call < 0 else 0
                    parts = seen.setdefault(key, {})
                    parts[part] = max(parts.get(part, 0), place.seen)
        nanos = max((lesson.end.nanos for lesson in lessons[:_ROUND]), default=0)
        share = min(1.0, sum(watched.values()) / max(1, nanos))
        times = max(1, int(1 / max(0.001, share)))
        places = (
            replace(known[key], seen=sum(seen[key].values()) * (times if known[key].call < 0 else 1))
            for key in sorted(known)
        )
        return cls(tuple(places), nanos, share, sum(lesson.lost for lesson in lessons))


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


def plain(number: int) -> Future:
    """One of the first futures. They have no pauses and learn where to put some. Tasks that take turns meet more."""
    return Future(number, number, turns=2 << number % _ROUND if number % _ROUND else 0)


def plan(number: int, terrain: Terrain) -> Future:
    """Future `number` of a case."""
    draw = random.Random(number).random  # of all of Random, only this is promised never to change
    turns = 2 << int(draw() * 4) if number % _TAKE_TURNS == _TAKE_TURNS - 1 else 0
    if not terrain.places:
        return Future(number, number, turns=turns)
    kind = draw()
    if kind < 0.5:
        pauses = list(_everywhere(terrain, draw))
    elif kind < 0.75:
        pauses = [_somebody(terrain, draw) for _ in range(1 + int(draw() * _MOST_PAUSES))]
    else:
        pauses = [pause for _ in range(1 + int(draw() * _MOST_SPOTS)) for pause in _anybody(terrain, draw)]
    return Future(number, number, tuple(pauses[:MOST_PAUSES]), turns)


def _one(of: Sequence[_T], draw: Callable[[], float]) -> _T:
    return of[int(draw() * len(of))]


def _somebody(terrain: Terrain, draw: Callable[[], float]) -> Pause:
    """One task is held once."""
    place = _one(_one(_one(_one(terrain.kinds, draw), draw), draw), draw)
    arrival = 1 + int(draw() * place.seen) if draw() < 0.5 else int((place.seen + 1) ** draw())  # early ones more often
    return Pause(place.pid, place.execs, place.address, place.code, arrival, _length(terrain, draw))


def _everywhere(terrain: Terrain, draw: Callable[[], float]) -> Iterator[Pause]:
    """Whoever comes to one of many addresses is held there once, everywhere as long. All of it takes two runs at most:
    several tasks are held at the same time, and to some addresses nobody comes."""
    stretches = [stretch for kind in terrain.kinds for stretch in kind]
    micros = max(1, int(2 * terrain.nanos / 1000 / MOST_PAUSES * _SPREAD ** -draw()))
    for _ in range(MOST_PAUSES):
        tasks = _one(_one(stretches, draw), draw)
        seen = min(_MOST_TIMES, sum(place.seen for place in tasks))
        yield Pause(0, 0, tasks[0].address, tasks[0].code, int((seen + 1) ** draw()), micros)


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
        self._starts: list[int] = []  # of the parts of a run that the lessons watched
        self._again = False  # they do it once more, with pauses

    async def go(self, *, seconds: float, most: int) -> AsyncGenerator[Found]:
        """Tell each future that fails as soon as it does. Ends after `seconds`, or when `most` futures were lived."""
        self._begun = time.monotonic()
        first, again = 0, _LEARN_AGAIN
        while first < most and (first < 2 * _ROUND or self._clock() < seconds):
            for rounds, since in enumerate(self._parts(), 1):
                async with aclosing(self._some(range(first, min(first + _ROUND, most)), since)) as failures:
                    async for found in failures:
                        yield found
                first += _ROUND
                if rounds < 2:
                    continue
                self.terrain = Terrain.of(self._lessons)
                async with aclosing(self._some(self._in_time(first, _BETWEEN, seconds, most), None)) as failures:
                    async for found in failures:
                        yield found
                first += _BETWEEN
                if first >= most or self._clock() >= seconds:
                    return
            self._again = True
            self.terrain = Terrain.of(self._lessons)
            async with aclosing(self._some(self._in_time(first, again - first, seconds, most), None)) as failures:
                async for found in failures:
                    yield found
            first, again = again, again * _MORE

    def _in_time(self, first: int, futures: int, seconds: float, most: int) -> Iterator[int]:
        return takewhile(lambda _: self._clock() < seconds, range(first, min(first + futures, most)))

    def _parts(self) -> Iterator[int]:
        """Where in a run the rounds of lessons begin to watch. Each goes on where the one before it could see no more,
        until all of a run was seen. If that would take too many, they skip some of it. Later all of them once more."""
        if self._starts:
            yield from tuple(self._starts)
            return
        since = 0
        for rounds in range(1, _MOST_ROUNDS + 1):
            if since not in self._starts:
                self._starts.append(since)
            yield since
            last = [lesson for lesson in self._lessons if lesson.since == since]
            if all(lesson.until >= lesson.end.nanos for lesson in last):
                if rounds > 1:
                    return
                since = 0
            else:
                end = max(lesson.end.nanos for lesson in last)
                since = max(min(lesson.until for lesson in last), end * rounds // _MOST_ROUNDS)

    def _some(self, numbers: Iterable[int], since: int | None) -> AsyncGenerator[Found]:
        """Live these futures, as lessons if there is a `since`, and tell which fail."""

        async def failures() -> AsyncGenerator[Found]:
            async with aclosing(at_a_time(self._workers, (self._live(n, since) for n in numbers))) as ends:
                async for found in ends:
                    if found:
                        yield found

        return failures()

    async def _live(self, number: int, since: int | None) -> Found | None:
        if since is not None and not self._again:
            future = plain(number)
        else:
            number += self._start
            future = plan(number, self.terrain)
        try:
            end = await self._lab.with_clone(self._point, lambda wire: self._run(wire, future, since))
        except Silent:
            if not self._lessons:  # not even the first ones, which have no pauses
                raise
            self.silent.append(future)
            return None
        self.lived += 1
        self.seconds = self._clock()
        if end.good:
            return None
        self.failed += 1
        return Found(number, future, end, self.seconds)

    async def _run(self, wire: Wire, future: Future, since: int | None) -> End:
        if since is None:
            return await wire.run(future)
        taught = await wire.learn(future, since)
        self._lessons.append(taught)
        return taught.end

    def _clock(self) -> float:
        return time.monotonic() - self._begun
