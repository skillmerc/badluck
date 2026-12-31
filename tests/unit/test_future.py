# SPDX-License-Identifier: AGPL-3.0-only
import pytest

from badluck.future import Future, Pause

LINE = "seed=723 rand=9 turns=4 pauses=107.3:4b1b5c~a03f*4+6536,106.12:55cddb~0001*1+722"


def test_a_line_says_it_all() -> None:
    future = Future.parse(LINE)
    pauses = Pause(107, 3, 0x4B1B5C, 0xA03F, 4, 6536), Pause(106, 12, 0x55CDDB, 1, 1, 722)
    assert future == Future(723, 9, pauses, turns=4)
    assert str(future) == LINE


def test_a_pause_for_anybody_at_many_arrivals() -> None:
    line = "seed=1 rand=1 pauses=any:4b1b5c~a03f*3-70+20,any:4b1b60~a040*5+20"
    future = Future.parse(line)
    assert future.pauses == (Pause(0, 0, 0x4B1B5C, 0xA03F, 3, 20, last=70), Pause(0, 0, 0x4B1B60, 0xA040, 5, 20))
    assert [pause.times for pause in future.pauses] == [68, 1]
    assert str(future) == line


def test_no_pauses() -> None:
    assert str(Future(3, 4)) == "seed=3 rand=4"
    assert Future.parse("seed=3 rand=4") == Future(3, 4)
    assert Future.parse("") == Future()


@pytest.mark.parametrize(
    "line", ["seed", "speed=3", "seed=x", "pauses=1.1:zz~0001*1+1", "pauses=1.1:40~0001*1", "pauses=1.1:40*1+5"]
)
def test_nonsense_is_refused(line: str) -> None:
    with pytest.raises(ValueError, match=r".+"):
        Future.parse(line)
