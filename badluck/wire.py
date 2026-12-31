# SPDX-License-Identifier: AGPL-3.0-only
"""What host and machine say to each other, line by line, over the machine's serial port.

The kernel side is kernel/badluck/wire.c and core.c. A machine that stands still answers one line at a time, and
each answer has a last line that can be recognised, so nothing here needs to guess when an answer is complete.
"""

from __future__ import annotations

import asyncio
import re
from collections.abc import AsyncIterator, Iterator, Sequence
from dataclasses import dataclass
from itertools import pairwise
from typing import Protocol

import virtax

from .future import Future

_AT_A_TIME = 200  # events, in one answer
_END = re.compile(
    r'@bl end why="(?P<why>[^"]*)" status=(?P<status>-?\d+) exits=(?P<exits>\d+) events=(?P<events>\d+) '
    r"time=(?P<time>\d+) trace=(?P<trace>[0-9a-f]{16}) memory=(?P<memory>[0-9a-f]{16})"
)


class Silent(Exception):
    """The machine did not say what it had to say in time. Carries its last lines."""


class Gone(Exception):
    """The machine's console ended, so the machine is no more."""


@dataclass(frozen=True, slots=True)
class End:
    """How a run ended. Two runs with the same `trace` did the same things at the same nanoseconds."""

    why: str
    status: int
    exits: int
    events: int
    nanos: int
    trace: str
    memory: str
    text: str

    @property
    def good(self) -> bool:
        return self.why == "done" and self.status == 0

    def __str__(self) -> str:
        said = self.text.splitlines()
        how = f"exit status {self.status}" if self.status >= 0 else self.why
        return f"{how}: {said[-1]}" if said else how


@dataclass(frozen=True, slots=True)
class Spot:
    """A place in a program that a debugger can look up: a file in the machine and an offset in that file."""

    file: str
    offset: int


@dataclass(frozen=True, slots=True)
class Place:
    """An address at which a task can affect others. `call` is the system call, -1 for an access to memory.

    `code` is a sum of the code there, 0 if that was not in memory yet. A task was `seen` there so often, and
    `contested` times its order with another one mattered."""

    pid: int
    execs: int
    address: int
    code: int
    call: int
    seen: int
    contested: int
    spot: Spot
    program: str


@dataclass(frozen=True, slots=True)
class Lesson:
    """What a run taught that was watched: where tasks met. Every access to memory was seen from `since` to `until`.

    `lost`: so many accesses were not counted, since the kernel had no room for more places."""

    end: End
    places: tuple[Place, ...]
    since: int
    until: int
    lost: int = 0


@dataclass(frozen=True, slots=True)
class Event:
    number: int
    nanos: int
    kind: str
    pid: int
    call: int
    address: int
    program: str


@dataclass(frozen=True, slots=True)
class Held:
    """What became of a pause: when it began, and the task's call stack at that moment. Empty: it never began.

    `known`: the task was in the program that the pause is for. `halfway`: it began in the middle of an instruction,
    which had read memory by then and not yet written it. `pid` is the task that was held. If that was several `times`,
    all of this is about the last one."""

    known: bool
    event: int
    nanos: int
    halfway: bool
    program: str
    stack: tuple[Spot, ...]
    pid: int = 0
    times: int = 1


@dataclass(frozen=True, slots=True)
class Moment:
    """Where a run was stopped: a task has just made a system call or a fault, and is on its way out of the kernel."""

    event: int
    nanos: int
    pid: int
    call: int
    program: str
    stack: tuple[Spot, ...]


class Console(Protocol):
    """The part of virtax's console stream that is used here."""

    async def send(self, chunk: virtax.Chunk, /) -> None: ...
    def __aiter__(self) -> AsyncIterator[virtax.Chunk]: ...


class Wire:
    def __init__(self, console: Console, patience: float = 300.0) -> None:
        self._console = console
        self._chunks = console.__aiter__()
        self._patience = patience
        self._rest = b""

    async def until_point(self) -> None:
        """Wait until a machine that boots stands at its point."""
        lines = await self._until("@bl (point|end|broken)")
        if lines[-1].startswith("@bl end"):
            raise Silent(f"the case ended before it called point, {self._end(lines)}")
        if not lines[-1].startswith("@bl point"):
            raise Silent("the machine did not get to its point:\n" + "\n".join(lines[-20:]))

    async def run(self, future: Future, *, memory: bool = False) -> End:
        """Let the machine live this future to its end."""
        return self._end(await self._ask(f"run {future}" + " mem=1" * memory, "@bl end "))

    async def learn(self, future: Future, since: int = 0) -> Lesson:
        """The same, and see where tasks meet. That takes a while longer, but none of the machine's own time."""
        end = self._end(await self._ask(f"run {future} learn={max(1, since)}", "@bl end "))
        lines = await self._ask("places", "@bl places end")
        places = tuple(_places(lines))
        numbers = dict(word.split("=") for word in lines[-1].split() if "=" in word)
        return Lesson(end, places, since, int(numbers["learnt"]) or end.nanos, int(numbers["lost"]))

    async def run_to(self, future: Future, exits: int) -> Moment:
        """Live a future up to the moment where the kernel is left for the `exits`-th time, and stand still there.

        The machine can then be told to `run` once more, and goes on from there into that other future."""
        lines = await self._ask(f"run {future} stop={exits}", "@bl stopped end")
        first = next(number for number, line in enumerate(lines) if line.startswith("@bl stopped "))
        event, nanos, pid, call, program = (word.partition("=")[2] for word in lines[first].split(" ", 6)[2:])
        return Moment(int(event), int(nanos), int(pid), int(call), program, _stack(lines[first + 1 : -1]))

    async def events(self, first: int = 0, until: int | None = None) -> list[Event]:
        """After a run: what happened, from event number `first` to the time `until`, or to the end."""
        found: list[Event] = []
        while True:
            lines = (await self._ask(f"log {first + len(found)} {_AT_A_TIME}", "@bl log end"))[:-1]
            found += map(_event, lines)
            if len(lines) < _AT_A_TIME or (until is not None and found[-1].nanos > until):
                return found

    async def held(self) -> list[Held]:
        """After a run: what became of each pause of its future."""
        lines = await self._ask("pauses", "@bl pauses end")
        begins = [number for number, line in enumerate(lines) if line.startswith("@bl pause ")]
        found = []
        for begin, end in pairwise([*begins, len(lines) - 1]):
            words = lines[begin].split(" ", 10)[3:]
            known, event, nanos, halfway, _arrived, times, pid, program = (word.partition("=")[2] for word in words)
            stack = _stack(lines[begin + 1 : end])
            held = Held(known == "1", int(event), int(nanos), halfway == "1", program, stack, int(pid), int(times))
            found.append(held)
        return found

    @staticmethod
    def _end(lines: list[str]) -> End:
        end = _END.fullmatch(lines[-1])
        if not end:
            raise ValueError(f"not an end: {lines[-1]!r}")
        begins = max((number for number, line in enumerate(lines) if line.startswith("@bl text ")), default=-1)
        text = "\n".join(lines[begins + 1 : -1]).strip()
        numbers = (int(end["exits"]), int(end["events"]), int(end["time"]))
        return End(end["why"], int(end["status"]), *numbers, end["trace"], end["memory"], text)

    async def _ask(self, question: str, last: str) -> list[str]:
        await self._console.send(virtax.Chunk(bytes=question.encode() + b"\n"))
        return await self._until("(" + re.escape(last) + "|" + re.escape("@bl what?") + ")")

    async def _until(self, pattern: str) -> list[str]:
        lines: list[str] = []
        try:
            async with asyncio.timeout(self._patience):
                while not lines or not re.match(pattern, lines[-1]):
                    lines.append(await self._line())
        except TimeoutError as error:
            last = "\n".join(lines[-20:])
            raise Silent(f"nothing like {pattern!r} from the machine. Its last lines:\n{last}") from error
        except StopAsyncIteration as error:
            raise Gone("the machine went away") from error
        if lines[-1] == "@bl what?":
            raise ValueError("the machine did not understand the question")
        return lines

    async def _line(self) -> str:
        while b"\n" not in self._rest:
            self._rest += (await anext(self._chunks)).bytes
        line, _, self._rest = self._rest.partition(b"\n")
        return line.decode(errors="replace").rstrip("\r")


def _places(lines: Sequence[str]) -> Iterator[Place]:
    """What `@bl at` lines say, with the names from `@bl name` lines. In front of a file's name is how far its code was
    moved: from the offset in the file to the address."""
    names = dict(line.split(" ", 3)[2:] for line in lines if line.startswith("@bl name "))
    for line in lines:
        if line.startswith("@bl at "):
            task, where, code, call, seen, contested, file, program = line.split(" ")[2:]
            pid, _, execs = task.partition(".")
            moved, _, path = names[file].partition(" ")
            address = int(where, 16)
            numbers = (int(pid), int(execs), address, int(code, 16), int(call), int(seen), int(contested))
            yield Place(*numbers, Spot(path, address - int(moved, 16)), names[program])


def _event(line: str) -> Event:
    number, nanos, kind, pid, call, address, _value, program = line.split(" ", 9)[2:]
    return Event(int(number), int(nanos), kind, int(pid), int(call), int(address, 16), program)


def _stack(lines: Sequence[str]) -> tuple[Spot, ...]:
    """What `@bl frame <offset> <file>` lines say."""
    frames = (line.split(" ", 3)[2:] for line in lines)
    return tuple(Spot(file, int(offset, 16)) for offset, file in frames)
