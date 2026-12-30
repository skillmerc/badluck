"""A future: the line of text that decides everything a machine does after its point."""

from __future__ import annotations

import re
from dataclasses import dataclass

_PAUSE = re.compile(r"(\d+)\.(\d+):([0-9a-f]+)~([0-9a-f]{4})\*(\d+)\+(\d+)")


@dataclass(frozen=True, slots=True)
class Pause:
    """Hold task `pid` for `micros` of the machine's time when it comes to `address` for the `arrival`-th time.

    A task can become another program, and then the address is another place. `execs` says which program is meant, and
    `code` is a sum of the code there: where the code is another one, nothing happens."""

    pid: int
    execs: int
    address: int
    code: int
    arrival: int
    micros: int

    def __str__(self) -> str:
        return f"{self.pid}.{self.execs}:{self.address:x}~{self.code:04x}*{self.arrival}+{self.micros}"

    @classmethod
    def parse(cls, text: str) -> Pause:
        match = _PAUSE.fullmatch(text)
        if not match:
            raise ValueError(f"not a pause: {text!r}")
        pid, execs, address, code, arrival, micros = match.groups()
        return cls(int(pid), int(execs), int(address, 16), int(code, 16), int(arrival), int(micros))


@dataclass(frozen=True, slots=True)
class Future:
    """`seed` orders the tasks and times the disk, `rand` feeds the random numbers, `pauses` take the processor away.

    `turns`: the tasks get on together, as on many processors. A task that leaves the kernel lets another one run, once
    in so many times. 0: it goes on until it has to wait."""

    seed: int = 0
    rand: int = 0
    pauses: tuple[Pause, ...] = ()
    turns: int = 0

    def __str__(self) -> str:
        line = f"seed={self.seed} rand={self.rand}"
        if self.turns:
            line += f" turns={self.turns}"
        if self.pauses:
            line += " pauses=" + ",".join(map(str, self.pauses))
        return line

    @classmethod
    def parse(cls, text: str) -> Future:
        values = {"seed": "0", "rand": "0", "turns": "0", "pauses": ""}
        for word in text.split():
            name, equals, value = word.partition("=")
            if not equals or name not in values:
                raise ValueError(f"not part of a future: {word!r}")
            values[name] = value
        pauses = tuple(Pause.parse(one) for one in values["pauses"].split(",") if one)
        return cls(int(values["seed"]), int(values["rand"]), pauses, int(values["turns"]))
