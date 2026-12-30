import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable
from typing import TypeVar

import pytest
import virtax

from groundhog.future import Future
from groundhog.wire import End, Event, Held, Moment, Place, Silent, Spot, Wire

T = TypeVar("T")

RUN = (
    b"@gh text 17\r\nwal\r\nok, 110 sold\r\n\r\n"
    b'@gh end why="done" status=1 exits=985 events=1633 time=29852824 '
    b"trace=561fe4cbf01f3899 memory=00000000000000ff\r\n"
)


class FakeConsole:
    """Answers each question with the next piece of a script, cut into chunks of `size` bytes."""

    def __init__(self, script: list[bytes], size: int) -> None:
        self.asked: list[bytes] = []
        self._script = script
        self._size = size
        self._out: asyncio.Queue[bytes] = asyncio.Queue()

    async def send(self, chunk: virtax.Chunk, /) -> None:
        self.asked.append(chunk.bytes)
        answer = self._script.pop(0)
        for start in range(0, len(answer), self._size):
            self._out.put_nowait(answer[start : start + self._size])

    async def __aiter__(self) -> AsyncIterator[virtax.Chunk]:
        while True:
            yield virtax.Chunk(bytes=await self._out.get())


def ask(answer: bytes, question: Callable[[Wire], Awaitable[T]], size: int = 7) -> tuple[T, bytes]:
    async def main() -> tuple[T, bytes]:
        console = FakeConsole([answer], size)
        return await question(Wire(console, patience=0.2)), console.asked[0]

    return asyncio.run(main())


@pytest.mark.parametrize("size", [1, 7, 4096])
def test_a_run_is_read_to_its_end(size: int) -> None:
    end, asked = ask(RUN, lambda wire: wire.run(Future(3, 4), learn=True), size)
    assert asked == b"run seed=3 rand=4 learn=1\n"
    assert end == End("done", 1, 985, 1633, 29852824, "561fe4cbf01f3899", "00000000000000ff", "wal\nok, 110 sold")
    assert not end.good
    assert str(end) == "exit status 1: ok, 110 sold"


def test_a_run_that_is_stopped_on_its_way() -> None:
    answer = (
        b"@gh stopped event=474 time=8185942 pid=107 nr=18 comm=my shop\n@gh frame b1b5c /groundhog/sqlite3\n"
        b"@gh stopped end\n"
    )
    moment, asked = ask(answer, lambda wire: wire.run_to(Future(3, 4), 99))
    assert asked == b"run seed=3 rand=4 stop=99\n"
    assert moment == Moment(474, 8185942, 107, 18, "my shop", (Spot("/groundhog/sqlite3", 0xB1B5C),))


def test_places() -> None:
    answer = (
        b"@gh place 107.3 4b1b5c -1 18 11 b1b5c /groundhog/sqlite3 sqlite3\n"
        b"@gh place 9.1 40 3 1 0 40 ? my prog\n@gh places end\n"
    )
    places, _ = ask(answer, lambda wire: wire.places())
    assert places == [
        Place(107, 3, 0x4B1B5C, -1, 18, 11, Spot("/groundhog/sqlite3", 0xB1B5C), "sqlite3"),
        Place(9, 1, 0x40, 3, 1, 0, Spot("?", 0x40), "my prog"),
    ]


def test_events() -> None:
    answer = b"@gh log 0 1000 enter 107 72 55f617 8224e11615700422 sqlite3\n@gh log end\n"
    events, _ = ask(answer, lambda wire: wire.events())
    assert events == [Event(0, 1000, "enter", 107, 72, 0x55F617, "sqlite3")]


def test_pauses_that_began_and_one_that_did_not() -> None:
    answer = (
        b"@gh pause 0 togo=0 event=474 time=8185942 comm=sqlite3\n@gh frame b1b5c /groundhog/sqlite3\n"
        b"@gh frame 110d57 /groundhog/sqlite3\n@gh pause 1 togo=5 event=0 time=0 comm=\n@gh pauses end\n"
    )
    held, _ = ask(answer, lambda wire: wire.held())
    stack = (Spot("/groundhog/sqlite3", 0xB1B5C), Spot("/groundhog/sqlite3", 0x110D57))
    assert held == [Held(474, 8185942, "sqlite3", stack), Held(0, 0, "", ())]


def test_a_machine_that_falls_silent_is_quoted() -> None:
    with pytest.raises(Silent, match="Kernel panic"):
        ask(b"Kernel panic\n", lambda wire: wire.run(Future()))


def test_a_question_the_machine_does_not_know() -> None:
    with pytest.raises(ValueError, match="did not understand"):
        ask(b"@gh what?\n", lambda wire: wire.run(Future()))


def test_a_case_that_ends_before_its_point_is_quoted() -> None:
    said = (
        b"[    1.0] Run /init as init process\n@gh text 9\nno libfoo\n"
        b'@gh end why="over before its point" status=127 exits=9 events=9 time=9 '
        b"trace=561fe4cbf01f3899 memory=0000000000000000\n"
    )

    async def main() -> None:
        console = FakeConsole([said], 7)
        await console.send(virtax.Chunk(bytes=b""))
        await Wire(console, patience=0.2).until_point()

    with pytest.raises(Silent, match=r"before it called point, .*no libfoo"):
        asyncio.run(main())
