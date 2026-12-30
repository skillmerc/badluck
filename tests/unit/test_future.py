import pytest

from groundhog.future import Future, Pause

LINE = "seed=723 rand=9 pauses=107.3:4b1b5c*4+6536,106.12:55cddb*1+722"


def test_a_line_says_it_all() -> None:
    future = Future.parse(LINE)
    assert future == Future(723, 9, (Pause(107, 3, 0x4B1B5C, 4, 6536), Pause(106, 12, 0x55CDDB, 1, 722)))
    assert str(future) == LINE


def test_no_pauses() -> None:
    assert str(Future(3, 4)) == "seed=3 rand=4"
    assert Future.parse("seed=3 rand=4") == Future(3, 4)
    assert Future.parse("") == Future()


@pytest.mark.parametrize(
    "line", ["seed", "speed=3", "seed=x", "pauses=1.1:zz*1+1", "pauses=1.1:40*1", "pauses=1:40*1+5"]
)
def test_nonsense_is_refused(line: str) -> None:
    with pytest.raises(ValueError, match=r".+"):
        Future.parse(line)
