# SPDX-License-Identifier: AGPL-3.0-only
"""One hour of Falsim in a case. The rules are in README.md, and image.sh has made the image.

Usage: hour.py look <built case>    the test once with nothing disturbed, then 8 schedules. This is no hunt
       hour.py hunt <built case>    the hour, and then 100 times more what it found"""

import json
import os
import re
import signal
import subprocess
import sys
import threading
import time
import tomllib
from collections import defaultdict
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

HOUR = 3600
REPLAYS = 15 * 60  # seconds for the replays of the second and the third failure. After that no more start
LONG_PAUSES = "500ms"  # for part 3. The default is 1.28 ms, and gbrain's limit is about 250 ms away
LONGER = 10 * 60  # seconds for part 3, which comes after the hour and does not count
NO_HOUR = {"chatto"}  # badluck had none in it either
FALSIMS_MEMORY = 1024  # MiB, its default
AS_MANY_AS_FIT = 1_000_000
COUNT = ("--all", "--no-narrow")  # go on after the first failure, and leave the search for its deciding step for later


@dataclass(frozen=True, slots=True)
class Run:
    part: int
    schedule: int
    after: float  # seconds since the hour began, when Falsim printed its line
    ending: str
    id: str


def say(text: str) -> None:
    """In the log and on the page of the job."""
    print(text, flush=True)
    with open(os.environ.get("GITHUB_STEP_SUMMARY", os.devnull), "a", encoding="utf-8") as page:
        page.write(f"{text}\n\n")


def falsim(*words: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["falsim", *words], capture_output=True, text=True, errors="replace", check=False)


def job(case: Path) -> list[str]:
    """What Falsim is to run. The memory is a setting only where badluck's machine has more than Falsim's default."""
    settings = case / "badluck.toml"
    memory = tomllib.loads(settings.read_text()).get("memory", 0) if settings.exists() else 0
    more = ["--mem", str(memory)] if memory > FALSIMS_MEMORY else []
    return ["--image", f"falsim-{case.name}", *more, "--", "./run"]


def last_line(run: str) -> str:
    lines = [line.strip() for line in falsim("log", run).stdout.splitlines() if line.strip()]
    return lines[-1] if lines else "nothing was said"


def undisturbed(case: Path) -> tuple[str, str, int]:
    """The test once, as schedule 0: its run, how it ended, and the step at which it calls `point`."""
    words = ["run", "--json", *job(case)]
    print("$ falsim", *words, flush=True)
    begin = time.monotonic()
    done = falsim(*words)
    took = time.monotonic() - begin
    print(done.stderr[-3000:], flush=True)
    if not done.stdout.strip():
        sys.exit(f"Falsim did not run it, exit status {done.returncode}")
    run = json.loads(done.stdout.strip().splitlines()[-1])
    events = falsim("events", run["id"]).stdout
    point = re.search(r'^ *(\d+) +\S+ +execve\("[^"]*/point"', events, re.MULTILINE)
    if not point:
        sys.exit(f"{run['ending']}, and it never called `point`. The last it said: {last_line(run['id'])}")
    say(
        f"With nothing disturbed: {run['ending']} after {took:.0f} s and {run['steps']} steps, "
        f"`{last_line(run['id'])[:400]}`. It calls `point` at step {point[1]}"
    )
    clock = re.search(r"^runs will use (\w+ time)", falsim("pmu", "status").stdout, re.MULTILINE)
    processor = re.search(r"^model name\s*: (.+)$", Path("/proc/cpuinfo").read_text(), re.MULTILINE)
    say(f"{processor[1] if processor else 'A processor'}, and Falsim's clock on it: {clock[1] if clock else 'unknown'}")
    return run["id"], run["ending"], int(point[1])


def search(part: int, begin: float, end: float | None, *words: str) -> Iterator[Run]:
    """What `falsim check` tries, line by line. At `end` it is stopped, and what is not over then does not count."""
    words = ("check", *words)
    print(f"$ falsim {' '.join(words)}", flush=True)
    check = subprocess.Popen(["falsim", *words], stdout=subprocess.PIPE, text=True, errors="replace")
    assert check.stdout
    alarms = [threading.Timer(max(0, end - time.monotonic()), check.send_signal, [signal.SIGINT])] if end else []
    alarms += [threading.Timer(max(0, end - time.monotonic()) + 30, check.kill)] if end else []
    for alarm in alarms:
        alarm.start()
    for line in check.stdout:
        after = time.monotonic() - begin
        print(f"{after:7.1f} {line}", end="", flush=True)
        told = re.match(r"schedule +(\d+): (\S+).* run ([0-9a-f]{16})\b", line)
        if told and int(told[1]) and (end is None or time.monotonic() <= end):
            yield Run(part, int(told[1]), after, told[2].rstrip(","), told[3])
    for alarm in alarms:
        alarm.cancel()
    if check.wait() not in (0, 1) and (end is None or time.monotonic() < end):  # 1: something failed
        say(f"`falsim check` stopped by itself after {time.monotonic() - begin:.0f} s, exit status {check.returncode}")


def replayed(run: str, workers: int, stop: float | None) -> tuple[int, int]:
    """How many of 100 replays, each with a machine that boots anew, were the recorded run again, and how many ran."""

    def once(_: int) -> bool | None:
        return falsim("replay", run).returncode == 0 if stop is None or time.monotonic() < stop else None

    with ThreadPoolExecutor(workers) as pool:
        said = [one for one in pool.map(once, range(100)) if one is not None]
    return sum(said), len(said)


def look(case: Path) -> None:
    run, ending, point = undisturbed(case)
    begin = time.monotonic()
    some = list(search(2, begin, None, "--run", run, "--schedule-from", str(point), "--schedules", "8", *COUNT))
    took = time.monotonic() - begin
    say(f"{len(some)} schedules from `point` on in {took:.0f} s: {', '.join(one.ending for one in some)}")
    again = falsim("replay", run)
    say(f"`falsim replay`: {(again.stdout.strip() or again.stderr.strip())[:300]}")
    if ending != "exited:0" or len(some) != 8 or again.returncode:
        sys.exit("This does not stand yet")


def sort_out(runs: list[Run], usual: str, message: str) -> list[Run]:
    """Say how those ended that did not end as usual, and return the ones with the message of the issue."""
    others = [run for run in runs if run.ending != usual]
    with ThreadPoolExecutor(os.cpu_count() or 1) as pool:
        said = dict(zip(others, pool.map(last_line, [run.id for run in others]), strict=True))
    right = [run for run in others if run.ending == "exited:1" and re.search(message, said[run])]
    say(f"Ended in another way than with nothing disturbed: {len(others)}. With the message of the issue: {len(right)}")
    kinds = defaultdict(list)
    for run in others:
        kinds[run in right, run.ending, re.sub(r"\d+", "N", said[run])[:200]].append(run)
    for (issue, how, kind), these in sorted(kinds.items(), key=lambda item: -len(item[1])):
        say(f"- {len(these)} times{', the issue' if issue else ''}: {how}, `{kind}`")
    if right:
        say(f"The first of these: schedule {right[0].schedule} of part {right[0].part}, after {right[0].after:.0f} s")
    return right


def hunt(case: Path) -> None:
    first, usual, point = undisturbed(case)
    if usual != "exited:0" and case.name not in NO_HOUR:
        say("It fails with nothing disturbed, so there is no hour, and it counts neither way")
        return
    file = Path(__file__).parent.parent / "blind" / "cases" / case.name / "message"
    message = file.read_text().strip() if file.exists() else ""  # our own example has one bug and no issue
    image = job(case)
    cut = image.index("--")
    from_point = ("--run", first, "--schedule-from", str(point), "--schedules", str(AS_MANY_AS_FIT), *COUNT)

    begin = time.monotonic()
    end = None if case.name in NO_HOUR else begin + HOUR
    runs = list(search(1, begin, end, *image[:cut], *COUNT, *image[cut:]))
    if end and time.monotonic() < end:
        runs += search(2, begin, end, *from_point)
    took = time.monotonic() - begin
    parts = [sum(run.part == part for run in runs) for part in (1, 2)]
    split = f"{parts[0]} from the start and {parts[1]} from `point` on"
    say(f"**{case.name}: {len(runs)} schedules in {took:.0f} s**, {split}")
    right = sort_out(runs, usual, message)

    stop = None  # the first one decides, so it has the time it needs
    for run in right[:3]:
        same, tried = replayed(run.id, os.cpu_count() or 1, stop)
        stop = stop or time.monotonic() + REPLAYS
        told = f"{same} of {tried} replays were the same run" if tried else "no time was left to replay it"
        say(f"Schedule {run.schedule} of part {run.part}: {told}")
    if end and not right:
        say(f"Outside the count, ten minutes with longer pauses, `--stall-max {LONG_PAUSES}`:")
        begin = time.monotonic()
        more = list(search(3, begin, begin + LONGER, *from_point, "--stall-max", LONG_PAUSES))
        say(f"{len(more)} schedules from `point` on")
        sort_out(more, usual, message)


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] not in ("look", "hunt"):
        sys.exit(__doc__)
    {"look": look, "hunt": hunt}[sys.argv[1]](Path(sys.argv[2]).resolve())
