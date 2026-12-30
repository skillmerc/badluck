from groundhog.hunt import Terrain, plan
from groundhog.wire import End, Place, Spot

PLACES = tuple(Place(100 + n % 3, 2, 0x400000 + n, n, n + 1, 1, Spot("/groundhog/x", n), "x") for n in range(40))
TERRAIN = Terrain(PLACES, 30_000_000)


def test_a_number_always_means_the_same_future() -> None:
    # Written down once: a change here would make every line that a user kept mean something else.
    assert str(plan(9, TERRAIN)) == "seed=9 rand=9 pauses=102.2:40000e*3+483,100.2:400000*1+432,100.2:400003*3+1157"


def test_pauses_are_where_and_as_long_as_they_may_be() -> None:
    seen = {place.address: place for place in PLACES}
    futures = [plan(number, TERRAIN) for number in range(8, 2008)]
    assert {len(future.pauses) for future in futures} == {1, 2, 3, 4, 5, 6}
    pauses = [pause for future in futures for pause in future.pauses]
    assert {pause.address for pause in pauses} == set(seen)
    assert all(
        pause.pid == seen[pause.address].pid and 1 <= pause.arrival <= seen[pause.address].seen for pause in pauses
    )
    assert all(300 <= pause.micros <= 10_000 for pause in pauses)


def test_the_first_futures_have_no_pauses() -> None:
    assert all(not plan(number, TERRAIN).pauses for number in range(8))


def test_what_lessons_teach() -> None:
    def place(call: int, seen: int, contested: int, address: int = 0x40) -> Place:
        return Place(100, 2, address, call, seen, contested, Spot("/groundhog/x", address), "x")

    fcntl, getpid, memory = 72, 39, -1
    first = End("done", 0, 9, 9, 5_000_000, "0" * 16, "0" * 16, "")
    second = End("done", 0, 9, 9, 7_000_000, "1" * 16, "0" * 16, "")
    terrain = Terrain.of(
        [
            (first, [place(fcntl, 3, 1), place(getpid, 9, 9, 0x50), place(memory, 2, 0, 0x60)]),
            (second, [place(fcntl, 8, 4), place(memory, 5, 5, 0x30)]),
        ]
    )
    assert terrain == Terrain((place(memory, 5, 5, 0x30), place(fcntl, 8, 1)), 7_000_000)
