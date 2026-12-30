import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable
from typing import TypeVar

import pytest
import virtax

from badluck.future import Future
from badluck.wire import End, Event, Held, Moment, Place, Silent, Spot, Wire

T = TypeVar("T")

RUN = (
    b"@bl text 17\r\nwal\r\nok, 110 sold\r\n\r\n"
    b'@bl end why="done" status=1 exits=985 events=1633 time=29852824 '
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


def ask(answer: bytes | list[bytes], question: Callable[[Wire], Awaitable[T]], size: int = 7) -> tuple[T, bytes]:
    """What `question` makes of the machine's answers, and the first line that it asked."""

    async def main() -> tuple[T, bytes]:
        console = FakeConsole([answer] if isinstance(answer, bytes) else answer, size)
        return await question(Wire(console, patience=0.2)), console.asked[0]

    return asyncio.run(main())


@pytest.mark.parametrize("size", [1, 7, 4096])
def test_a_run_is_read_to_its_end(size: int) -> None:
    end, asked = ask(RUN, lambda wire: wire.run(Future(3, 4), memory=True), size)
    assert asked == b"run seed=3 rand=4 mem=1\n"
    assert end == End("done", 1, 985, 1633, 29852824, "561fe4cbf01f3899", "00000000000000ff", "wal\nok, 110 sold")
    assert not end.good
    assert str(end) == "exit status 1: ok, 110 sold"


def test_a_run_that_is_stopped_on_its_way() -> None:
    answer = (
        b"@bl stopped event=474 time=8185942 pid=107 nr=18 comm=my shop\n@bl frame b1b5c /case/sqlite3\n"
        b"@bl stopped end\n"
    )
    moment, asked = ask(answer, lambda wire: wire.run_to(Future(3, 4), 99))
    assert asked == b"run seed=3 rand=4 stop=99\n"
    assert moment == Moment(474, 8185942, 107, 18, "my shop", (Spot("/case/sqlite3", 0xB1B5C),))


@pytest.mark.parametrize(("learnt", "until", "times"), [(0, 29852824, 1), (11_000_000, 11_000_000, 29)])
def test_a_lesson(learnt: int, until: int, times: int) -> None:
    answer = (
        b"@bl place 107.3 4b1b5c a03f -1 18 11 b1b5c /case/sqlite3 sqlite3\n"
        b"@bl place 9.1 40 0001 3 1 0 40 ? my prog\n@bl places end learnt=%d\n" % learnt
    )
    lesson, asked = ask([RUN, answer], lambda wire: wire.learn(Future(3, 4), 10_000_000))
    assert asked == b"run seed=3 rand=4 learn=10000000\n"
    memory = Place(107, 3, 0x4B1B5C, 0xA03F, -1, 18, 11, Spot("/case/sqlite3", 0xB1B5C), "sqlite3")
    call = Place(9, 1, 0x40, 1, 3, 1, 0, Spot("?", 0x40), "my prog")
    assert lesson.places == (memory, call)
    assert (lesson.end.nanos, lesson.since, lesson.until) == (29852824, 10_000_000, until)
    assert (lesson.arrivals(memory), lesson.arrivals(call)) == (18 * times, 1), "what was not watched is estimated"


def test_events() -> None:
    answer = b"@bl log 0 1000 enter 107 72 55f617 8224e11615700422 sqlite3\n@bl log end\n"
    events, _ = ask(answer, lambda wire: wire.events())
    assert events == [Event(0, 1000, "enter", 107, 72, 0x55F617, "sqlite3")]


def test_pauses_that_began_and_one_that_did_not() -> None:
    answer = (
        b"@bl pause 0 known=1 event=474 time=8185942 halfway=1 arrived=9 held=2 who=107 comm=the shop\n"
        b"@bl frame b1b5c /case/sqlite3\n@bl frame 110d57 /case/sqlite3\n"
        b"@bl pause 1 known=0 event=0 time=0 halfway=0 arrived=0 held=0 who=0 comm=\n@bl pauses end\n"
    )
    held, _ = ask(answer, lambda wire: wire.held())
    stack = (Spot("/case/sqlite3", 0xB1B5C), Spot("/case/sqlite3", 0x110D57))
    assert held == [Held(True, 474, 8185942, True, "the shop", stack, 107, 2), Held(False, 0, 0, False, "", (), 0, 0)]


def test_a_machine_that_falls_silent_is_quoted() -> None:
    with pytest.raises(Silent, match="Kernel panic"):
        ask(b"Kernel panic\n", lambda wire: wire.run(Future()))


def test_a_question_the_machine_does_not_know() -> None:
    with pytest.raises(ValueError, match="did not understand"):
        ask(b"@bl what?\n", lambda wire: wire.run(Future()))


def test_a_case_that_ends_before_its_point_is_quoted() -> None:
    said = (
        b"[    1.0] Run /init as init process\n@bl text 9\nno libfoo\n"
        b'@bl end why="over before its point" status=127 exits=9 events=9 time=9 '
        b"trace=561fe4cbf01f3899 memory=0000000000000000\n"
    )

    async def main() -> None:
        console = FakeConsole([said], 7)
        await console.send(virtax.Chunk(bytes=b""))
        await Wire(console, patience=0.2).until_point()

    with pytest.raises(Silent, match=r"before it called point, .*no libfoo"):
        asyncio.run(main())
