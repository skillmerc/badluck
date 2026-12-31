# SPDX-License-Identifier: AGPL-3.0-only
import shutil
import subprocess
from pathlib import Path

import pytest

from badluck.decide import Decision
from badluck.explain import Symbols, story, verdict
from badluck.future import Future, Pause
from badluck.wire import Event, Held, Moment, Spot

SOURCE = """
#include <unistd.h>
__attribute__((noinline)) int buy(int n)
{
    return getpid() + n;
}
int main(void) { return buy(1) == 0; }
"""


@pytest.fixture(scope="module")
def case(tmp_path_factory: pytest.TempPathFactory) -> Path:
    if not (shutil.which("gcc") and shutil.which("readelf")):
        pytest.skip("needs gcc and binutils")
    directory = tmp_path_factory.mktemp("case")
    (directory / "shop.c").write_text(SOURCE)
    subprocess.run(["gcc", "-g", "-O1", "-o", "shop", "shop.c"], cwd=directory, check=True)
    return directory


def offset_of(binary: Path, function: str) -> int:
    said = subprocess.run(["readelf", "-sW", binary], capture_output=True, text=True, check=True).stdout
    address = next(int(line.split()[1], 16) for line in said.splitlines() if line.endswith(f" {function}"))
    parts = subprocess.run(["readelf", "-lW", binary], capture_output=True, text=True, check=True).stdout
    for line in parts.splitlines():
        words = line.split()
        if words[:1] == ["LOAD"] and int(words[2], 16) <= address < int(words[2], 16) + int(words[4], 16):
            return address - int(words[2], 16) + int(words[1], 16)
    raise AssertionError(function)


def test_a_place_in_a_program_gets_its_name(case: Path) -> None:
    offset = offset_of(case / "shop", "buy")
    assert Symbols(case).lines(Spot("/case/shop", offset)) == ["buy  shop.c:4"]


def test_a_stack_ends_at_main(case: Path) -> None:
    # from the second on they are return addresses, and point behind the call
    spots = [Spot("/case/shop", offset_of(case / "shop", name) + 1) for name in ("buy", "main", "buy")]
    assert [line.split()[0] for line in Symbols(case).stack(spots)] == ["buy", "main"]


def test_a_place_without_symbols_stays_a_number(tmp_path: Path) -> None:
    (tmp_path / "text").write_text("no program")
    symbols = Symbols(tmp_path)
    assert symbols.lines(Spot("/bin/busybox", 0x40)) == ["/bin/busybox+0x40"]
    assert symbols.lines(Spot("/case/text", 0x40)) == ["/case/text+0x40"]
    assert symbols.lines(Spot("/case/gone", 0x40)) == ["/case/gone+0x40"]


def test_calls_without_names_share_a_line(tmp_path: Path) -> None:
    spots = [Spot(file, offset) for file, offset in (("libc", 1), ("libc", 2), ("mkdir", 3), ("libc", 4), ("libc", 5))]
    assert Symbols(tmp_path).stack(spots) == [
        "    libc+0x1 (and 1 more)",
        "    mkdir+0x3",
        "    libc+0x4 (and 1 more)",
    ]


def test_of_a_deep_stack_the_outer_calls_are_left_out(tmp_path: Path) -> None:
    calls = [Spot(f"library{depth}", depth) for depth in range(15)]
    lines = [f"    library{depth}+{depth:#x}" for depth in range(15)]
    assert Symbols(tmp_path).stack(calls[:13]) == lines[:13]
    assert Symbols(tmp_path).stack(calls) == [*lines[:12], "    ... 3 more"]


def test_a_story(tmp_path: Path) -> None:
    future = Future(1, 1, (Pause(107, 3, 0x40, 7, 2, 2000), Pause(9, 1, 0x50, 7, 1, 10), Pause(9, 1, 0x50, 8, 1, 10)))
    held = [
        Held(True, 3, 1_000_000, True, "copy", (Spot("/bin/copy", 0x40),)),
        Held(True, 0, 0, False, "", ()),
        Held(False, 0, 0, False, "", ()),
    ]
    events = [
        Event(1, 900_000, "enter", 107, 0, 0x40, "copy"),
        Event(4, 1_100_000, "enter", 106, 72, 0x60, "sell"),
        Event(5, 1_200_000, "enter", 106, 72, 0x60, "sell"),
        Event(6, 1_300_000, "idle", 0, 0, 0, "idle"),
        Event(7, 1_400_000, "enter", 106, 18, 0x60, "sell"),
        Event(8, 3_100_000, "enter", 106, 18, 0x60, "sell"),
    ]
    assert list(story(future, held, events, Symbols(tmp_path))) == [
        "1.000 ms  copy (task 107) loses the processor for 2 ms between reading and writing, in",
        "    /bin/copy+0x40",
        "1.100 ms  sell (task 106): fcntl x 2, pwrite64",
        "3.000 ms  copy (task 107) goes on",
        "The pause 9.1:50~0007*1+10 never began: the task did not come there so often.",
        "The pause 9.1:50~0008*1+10 never began: the task never was in the program it is for.",
    ]


def test_a_pause_behind_a_system_call_is_told_as_such(tmp_path: Path) -> None:
    held = [Held(True, 3, 1_000_000, False, "copy", (Spot("/bin/copy", 0x40),))]
    exits = [Event(2, 999_000, "exit", 107, call, 0x40, "copy") for call in (72, -1)]
    told = [
        next(story(Future(1, 1, (Pause(107, 3, 0x40, 7, 2, 9),)), held, [event], Symbols(tmp_path))) for event in exits
    ]
    assert told == [
        "1.000 ms  copy (task 107) comes back from fcntl and loses the processor for 0.009 ms, in",
        "1.000 ms  copy (task 107) loses the processor for 0.009 ms, in",
    ]


def test_a_long_story_is_told_in_short(tmp_path: Path) -> None:
    future = Future(1, 1, (Pause(107, 3, 0x40, 7, 2, 2000),))
    held = [Held(True, 3, 0, False, "copy", (Spot("/bin/copy", 0x40),))]
    events = [Event(n, n * 100_000, "enter", 105 + n % 2, 202, 0x60, "pool") for n in range(20)]
    told = list(story(future, held, events, Symbols(tmp_path)))
    assert told[2:9] == [
        "0.000 ms  pool (task 105): futex",
        "0.100 ms  pool (task 106): futex",
        "0.200 ms  pool (task 105): futex",
        "... 14 more turns ...",
        "1.700 ms  pool (task 106): futex",
        "1.800 ms  pool (task 105): futex",
        "1.900 ms  pool (task 106): futex",
    ]


def test_a_verdict(tmp_path: Path) -> None:
    moment = Moment(5, 1_200_000, 106, 18, "sell", (Spot("/bin/sell", 0x60),))
    before = [
        Event(n, 1_100_000 + n * 10_000, "enter", pid, 18, 0x60, "sell")
        for n, pid in enumerate((105, 106, 106, 0, 107, 106))
    ]
    assert list(verdict(Decision(moment, 21), before, Symbols(tmp_path))) == [
        "1.110 ms  sell (task 106): pwrite64 x 2",
        "1.140 ms  sell (task 107): pwrite64",
        "1.150 ms  sell (task 106): pwrite64",
        "1.200 ms  sell (task 106) comes back from pwrite64, in",
        "    /bin/sell+0x60",
        "From here on 40 of 40 other futures fail. One step earlier it is 21 of 40.",
    ]
    always = Decision(None, 40)
    assert list(verdict(always, [], Symbols(tmp_path))) == ["Before it began: 40 of 40 other futures fail too."]
