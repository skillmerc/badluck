# SPDX-License-Identifier: AGPL-3.0-only
"""Take the waiting out of a recording. What took minutes takes a moment, what came at once comes line by line, and what
is to be read stays for a while. Reads and writes asciicast v2."""

import json
import re
import sys
from collections.abc import Iterator

LONGEST_WAIT = 0.35
NEXT_LINE = 0.07
COUNTER = 0.1  # each step of it
PROGRESS = re.compile(r"^  \d+ futures in \d+ s, \d+ failed\r?\n")
READ = (  # how many seconds to look at a line
    (re.compile(r"\x1b\[1;33m# "), 3.6),
    (re.compile(r"^After \d+ s future"), 2.0),
    (re.compile(r"^  seed=.*pauses="), 1.5),
    (re.compile(r"^100 of 100 clones"), 2.5),
    (re.compile(r"loses the processor"), 1.0),
    (re.compile(r"^From here on"), 3.0),
)


def retimed(events: list[tuple[float, str, str]]) -> Iterator[tuple[float, str, str]]:
    now = before = 0.0
    counting = False
    for time, kind, data in events:
        wait, before = min(time - before, LONGEST_WAIT), time
        for line in re.findall(r"[^\n]*\n|[^\n]+", data) if kind == "o" else ():
            progress = PROGRESS.match(line)
            now += COUNTER if progress else wait
            # progress is shown in one place, as a counter
            shown = line.rstrip("\r\n") + "\r" if progress else line
            yield round(now, 3), kind, ("\x1b[K" if counting else "") + shown  # the last count goes, it may be longer
            counting = bool(progress)
            now += sum(seconds for pattern, seconds in READ if pattern.search(line))
            wait = NEXT_LINE


def main() -> None:
    header, *events = (json.loads(line) for line in sys.stdin)
    print(json.dumps(header))
    for event in retimed(events):
        print(json.dumps(event))


if __name__ == "__main__":
    main()
