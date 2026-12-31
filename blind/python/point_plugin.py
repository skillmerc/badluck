# SPDX-License-Identifier: AGPL-3.0-only
"""For a test under pytest. The point comes when all is imported and set up and the test is about to start. The run is
over when the test is: to take pytest and Python down would come on top of every future. The last line tells the end."""

import os
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

OUT = os.dup(1)  # before pytest takes it for itself


def say(text: str) -> None:
    os.write(OUT, f"\n{text}\n".encode())  # pytest may be in the middle of a line


def chain(error: BaseException | None) -> Iterator[BaseException]:
    """The error, and those that it came from."""
    while error:
        yield error
        if isinstance(error, BaseExceptionGroup):
            for one in error.exceptions:
                yield from chain(one)
        error = error.__cause__ or error.__context__


def places(error: BaseException) -> Iterator[str]:
    at = error.__traceback__
    while at:
        yield f"{Path(at.tb_frame.f_code.co_filename).name}:{at.tb_lineno} {at.tb_frame.f_code.co_name}"
        at = at.tb_next


def note_what_was_loaded(to: str) -> None:
    files = {str(getattr(module, "__dict__", {}).get("__file__") or "") for module in list(sys.modules.values())}
    maps = (line.split(maxsplit=5) for line in Path("/proc/self/maps").read_text().splitlines())
    Path(to).write_text("\n".join(sorted(files | {words[5] for words in maps if len(words) > 5})))


@pytest.hookimpl(wrapper=True)
def pytest_runtest_call(item):
    _, status = os.waitpid(os.posix_spawnp("point", ["point"], os.environ), 0)
    if status:
        say("said: no point")
        os._exit(3)
    return (yield)


@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(item, call):
    report = yield
    if report.passed and report.when != "call":
        return report
    if report.passed:
        if "BLIND_LOADED" in os.environ:
            note_what_was_loaded(os.environ["BLIND_LOADED"])
        say("said: passed")
        os._exit(0)
    say(str(report.longrepr)[-5000:])
    error = call.excinfo.value
    first = (str(error).splitlines() or [""])[0]
    where = dict.fromkeys(place for one in chain(error) for place in places(one))
    here = [place for place in where if place.startswith("test_") or " wait_" in place]
    say(f"said: {type(error).__name__}: {first} (in {report.when}: {', '.join(here)})")
    os._exit(1)
