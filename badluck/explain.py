# SPDX-License-Identifier: AGPL-3.0-only
"""Tell what happened in a future: where a task was held, by function and line, and what the others did meanwhile."""

from __future__ import annotations

import struct
import subprocess
from collections import Counter
from collections.abc import Iterable, Iterator, Sequence
from itertools import groupby
from pathlib import Path

from .calls import name_of
from .decide import OTHERS, Decision
from .future import Future
from .wire import End, Event, Held, Moment, Spot, Wire

_HOME = "/case/"  # where a case's files are in the machine
_MOST_CALLS = 12  # that are told of one call stack
_MOST_TURNS = 8  # ... and turns of one pause
_LEAD_UP = 60  # events before the moment at which it was decided ...
_LAST_TURNS = 3  # ... and how many turns of them are told


def _address_of(binary: Path, offset: int) -> int | None:
    """The address that a byte of an ELF file was linked for."""
    with binary.open("rb") as file:
        header = file.read(64)
        if header[:5] != b"\x7fELF\x02":
            return None
        table, size, count = struct.unpack_from("<Q", header, 32)[0], *struct.unpack_from("<HH", header, 54)
        file.seek(table)
        for _ in range(count):
            kind, _flags, start, address, _physical, length = struct.unpack_from("<IIQQQQ", file.read(size))
            if kind == 1 and start <= offset < start + length:
                return int(address + offset - start)
    return None


class Symbols:
    """Names for places in the programs of a case. Needs binutils' addr2line; without it places stay numbers."""

    def __init__(self, directory: Path) -> None:
        self._directory = directory

    def lines(self, spot: Spot, *, returns: bool = False) -> list[str]:
        """The function and line at `spot`, innermost first where the compiler put one function into another.

        `returns` says that this is where a call returns to, so the call itself is just before it."""
        plain = f"{spot.file}+{spot.offset:#x}"
        if not spot.file.startswith(_HOME):
            return [plain]
        binary = self._directory / spot.file.removeprefix(_HOME)
        address = _address_of(binary, spot.offset) if binary.is_file() else None
        if address is None:
            return [plain]
        command = ["addr2line", "-f", "-i", "-s", "-C", "-e", str(binary), hex(address - returns)]
        try:
            said = subprocess.run(command, capture_output=True, text=True, check=True).stdout.splitlines()
        except (OSError, subprocess.CalledProcessError):
            return [plain]
        pairs = [(name, line.split(" ")[0]) for name, line in zip(said[::2], said[1::2], strict=True)]
        return [plain if name == "??" else name if line.endswith(":?") else f"{name}  {line}" for name, line in pairs]

    def stack(self, spots: Iterable[Spot]) -> list[str]:
        """The lines of a call stack, innermost first. The outer end of a deep one is left out."""
        lines = [f"    {line}" for line in self._calls(spots)]
        rest = len(lines) - _MOST_CALLS
        return [*lines[:_MOST_CALLS], f"    ... {rest} more"] if rest > 1 else lines

    def _calls(self, spots: Iterable[Spot]) -> Iterator[str]:
        """One line for each call, up to main: what the C library does before that is of no interest.

        Calls one after the other in a file that has no names share a line."""
        lines = ((spot.file, line) for depth, spot in enumerate(spots) for line in self.lines(spot, returns=depth > 0))
        for (_, nameless), group in groupby(lines, key=lambda one: (one[0], one[1].startswith(f"{one[0]}+"))):
            some = [line for _, line in group]
            if nameless:
                yield some[0] + (f" (and {len(some) - 1} more)" if some[1:] else "")
                continue
            for line in some:
                yield line
                if line.split(" ")[0] == "main":
                    return


def _millis(nanos: int) -> str:
    return f"{nanos / 1e6:.3f} ms"


def _work(events: Iterable[Event]) -> str:
    """What a task did, in the names of its system calls: "fcntl x 6, pwrite64 x 2"."""
    calls = Counter(name_of(event.call) for event in events if event.kind == "enter")
    return ", ".join(name if times == 1 else f"{name} x {times}" for name, times in calls.items())


def _turns(events: Iterable[Event]) -> list[str]:
    """Which task ran when, and what it did."""
    turns = []
    for pid, group in groupby((event for event in events if event.pid), key=lambda event: event.pid):
        turn = list(group)
        if work := _work(turn):
            turns.append(f"{_millis(turn[0].nanos)}  {turn[0].program} (task {pid}): {work}")
    return turns


def _shortened(turns: list[str]) -> list[str]:
    """The first and the last few, when there are many."""
    if len(turns) <= _MOST_TURNS:
        return turns
    return [*turns[:3], f"... {len(turns) - 6} more turns ...", *turns[-3:]]


async def explain(wire: Wire, future: Future, symbols: Symbols) -> tuple[End, list[str]]:
    """Let a clone live a future, ask it what happened during the pauses, and tell that."""
    end = await wire.run(future)
    held = await wire.held()
    spans = [
        (max(0, what.event - 1), what.nanos + pause.micros * 1000)
        for pause, what in zip(future.pauses, held, strict=True)
        if what.stack
    ]
    events = await wire.events(min(first for first, _ in spans), max(until for _, until in spans)) if spans else []
    return end, list(story(future, held, events, symbols))


def story(future: Future, held: Sequence[Held], events: Sequence[Event], symbols: Symbols) -> Iterator[str]:
    """The pauses of a future in the order in which they came, and who did what while the task was held."""
    began = sorted(
        (pause for pause in zip(future.pauses, held, strict=True) if pause[1].stack), key=lambda one: one[1].nanos
    )
    just_before = {event.number + 1: event for event in events if event.kind == "exit" and event.call >= 0}
    for pause, what in began:
        task = what.pid or pause.pid
        who = f"{what.program} (task {task})"
        call = just_before.get(what.event)
        after = f"comes back from {name_of(call.call)} and " if call and call.address == pause.address else ""
        halfway = " between reading and writing" * what.halfway
        yield f"{_millis(what.nanos)}  {who} {after}loses the processor for {pause.micros / 1000:g} ms{halfway}, in"
        yield from symbols.stack(what.stack)
        until = what.nanos + pause.micros * 1000
        yield from _shortened(_turns(e for e in events if what.nanos <= e.nanos <= until and e.pid != task))
        yield f"{_millis(until)}  {who} goes on"
    for pause, what in zip(future.pauses, held, strict=True):
        if not what.stack:
            why = (
                "the task did not come there so often" if what.known else "the task never was in the program it is for"
            )
            yield f"The pause {pause} never began: {why}."


async def lead_up(wire: Wire, future: Future, moment: Moment) -> list[Event]:
    """What happened just before a moment of a future."""
    await wire.run(future)
    events = await wire.events(max(0, moment.event - _LEAD_UP), moment.nanos)
    return [event for event in events if event.number <= moment.event]


def verdict(decision: Decision, before: Sequence[Event], symbols: Symbols) -> Iterator[str]:
    """The moment at which it was decided that a future fails, and what happened just before."""
    moment = decision.moment
    if not moment:
        yield f"Before it began: {OTHERS} of {OTHERS} other futures fail too."
        return
    yield from _turns(before)[-_LAST_TURNS:]
    what = name_of(moment.call) if moment.call >= 0 else "a trap"
    yield f"{_millis(moment.nanos)}  {moment.program} (task {moment.pid}) comes back from {what}, in"
    yield from symbols.stack(moment.stack)
    yield f"From here on {OTHERS} of {OTHERS} other futures fail. One step earlier it is {decision.before} of {OTHERS}."
