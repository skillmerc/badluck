# SPDX-License-Identifier: AGPL-3.0-only
"""plain-loop.sh for examples/postgres-serializable, where most of a run would be the start of the server.

Here the server stays, as both clerks do, and every round has a new book.
Usage: python bench/postgres_loop.py <seconds> <loops>
"""

import multiprocessing
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from subprocess import DEVNULL, PIPE

CASE = Path(__file__).resolve().parent.parent / "examples/postgres-serializable"


class Session:
    """One psql, and with it one process of the server."""

    def __init__(self) -> None:
        self._psql = subprocess.Popen(["psql", "-qAt"], stdin=PIPE, stdout=PIPE, stderr=DEVNULL, text=True)

    def ask(self, sql: str) -> None:
        assert self._psql.stdin
        self._psql.stdin.write(f"{sql}\n\\echo done\n")
        self._psql.stdin.flush()

    def answer(self) -> str:
        assert self._psql.stdout
        return "".join(iter(self._psql.stdout.readline, "done\n")).strip()


def loop(number: int, end: float) -> tuple[int, int]:
    """Runs, and how many of them failed."""
    book, clerks, keeper = f"invoice_{number}", (Session(), Session()), Session()
    last = f"SELECT number FROM {book} ORDER BY number DESC LIMIT 1"
    write = f"INSERT INTO {book} SELECT 1 + coalesce(({last}), 0)"
    runs = failures = 0
    while time.monotonic() < end:
        keeper.ask(f"DROP TABLE IF EXISTS {book}; CREATE TABLE {book} (number int); CREATE INDEX ON {book} (number);")
        keeper.answer()
        for sql in (f"{last};", f"BEGIN ISOLATION LEVEL SERIALIZABLE; {write}; COMMIT;"):
            for clerk in clerks:
                clerk.ask(sql)
            for clerk in clerks:
                clerk.answer()
        keeper.ask(f"SELECT string_agg(number::text, ' and ') FROM {book};")
        failures += keeper.answer() == "1 and 1"
        runs += 1
    return runs, failures


def main() -> None:
    seconds, loops = int(sys.argv[1]), int(sys.argv[2])
    with tempfile.TemporaryDirectory(dir="/dev/shm") as here:
        os.environ |= {
            "PATH": f"{CASE}/postgres/bin:{os.environ['PATH']}",
            "LD_LIBRARY_PATH": f"{CASE}/postgres/lib",
            "PGHOST": here,
            "PGUSER": "postgres",
        }
        initdb = ["initdb", "-D", f"{here}/data", "-U", "postgres", "-A", "trust", "-N"]
        subprocess.run(initdb, check=True, stdout=DEVNULL)
        options = ["-c", "listen_addresses=", "-c", f"max_connections={3 * loops + 10}"]
        with open(f"{here}/log", "w") as log:
            server = subprocess.Popen(["postgres", "-D", f"{here}/data", "-k", here, *options], stderr=log)
        while subprocess.run(["psql", "-c", "SELECT 1"], check=False, stdout=DEVNULL, stderr=DEVNULL).returncode:
            time.sleep(0.1)
        end = time.monotonic() + seconds
        with multiprocessing.Pool(loops) as pool:
            done = pool.starmap(loop, [(number, end) for number in range(loops)], chunksize=1)
        server.terminate()
        server.wait()
    runs, failures = (sum(column) for column in zip(*done, strict=True))
    print(f"{runs} runs in {seconds} s, {loops} at a time, {runs / seconds:.0f} a second: {failures} failed")


if __name__ == "__main__":
    main()
