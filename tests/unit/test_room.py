# SPDX-License-Identifier: AGPL-3.0-only
"""ci/room.sh, with stand-ins for `df` and `sudo`: nothing here is deleted."""

import os
import subprocess
from collections.abc import Mapping
from pathlib import Path

import pytest

ROOM = Path(__file__).parents[2] / "ci" / "room.sh"
LARGE = "rm -rf /usr/local/lib/android /usr/share/dotnet /usr/local/.ghcup /opt/hostedtoolcache/CodeQL"
PRIVATE, AFTERWARDS, WHOLE = 13_005, 40_165, 73_318  # MiB, as on GitHub's machine for private repositories
GITHUB = {"GITHUB_ACTIONS": "true", "RUNNER_ENVIRONMENT": "github-hosted", "MAKE_ROOM": "false"}


class Machine:
    def __init__(self, at: Path) -> None:
        self.at = at

    def look(
        self, free: int, told: Mapping[str, str] = {}, *, whole: int = WHOLE, after: int = AFTERWARDS, ends: int = 0
    ) -> tuple[int, str]:
        (self.at / "free").write_text(f"{free}M {whole}M\n")
        for name, does in {
            "df": f'echo "Avail 1M-blocks"; cat "{self.at}/free"',
            "sudo": f'echo "$*" >> "{self.at}/deleted"; echo "{after}M {whole}M" > "{self.at}/free"; exit {ends}',
        }.items():
            (self.at / name).write_text(f"#!/bin/sh\n{does}\n")
            (self.at / name).chmod(0o755)
        plain = {name: os.environ[name] for name in ("HOME", "TMPDIR") if name in os.environ}
        path = f"{self.at}:{os.environ['PATH']}"
        done = subprocess.run([ROOM], env={**plain, "PATH": path, **told}, capture_output=True, text=True, check=False)
        return done.returncode, done.stdout + done.stderr

    @property
    def deleted(self) -> list[str]:
        log = self.at / "deleted"
        return log.read_text().splitlines() if log.exists() else []


@pytest.fixture
def machine(tmp_path: Path) -> Machine:
    return Machine(tmp_path)


def test_enough_room_is_not_worth_a_word(machine: Machine) -> None:
    assert machine.look(90_000, {**GITHUB, "MAKE_ROOM": "true"}) == (0, "")
    assert machine.deleted == []


def test_too_little_room_is_said_in_one_line_with_what_to_do(machine: Machine) -> None:
    status, said = machine.look(PRIVATE, GITHUB)
    assert status == 1
    assert said.startswith("::error title=")
    assert said.count("\n") == 1
    assert "needs 23 GB of free disk, and this machine has 12.7 GB" in said
    assert "make-room: true" in said
    assert machine.deleted == []


def test_make_room_deletes_four_directories_and_goes_on(machine: Machine) -> None:
    status, said = machine.look(PRIVATE, {**GITHUB, "MAKE_ROOM": "true"})
    assert (status, machine.deleted) == (0, [LARGE])
    assert "Now 39.2 GB are free" in said


@pytest.mark.parametrize("runner", [{"RUNNER_ENVIRONMENT": "self-hosted"}, {}])
def test_nothing_is_deleted_on_anybody_elses_machine(machine: Machine, runner: dict[str, str]) -> None:
    status, said = machine.look(PRIVATE, {"MAKE_ROOM": "true", **runner})
    assert (status, machine.deleted) == (1, [])
    assert "make-room" not in said


def test_what_is_deleted_can_be_too_little(machine: Machine) -> None:
    status, said = machine.look(2_000, {**GITHUB, "MAKE_ROOM": "true"}, after=22_000)
    assert status == 1
    assert "this machine has 21.4 GB" in said
    assert "make-room" not in said


def test_what_counts_is_the_room_and_not_how_rm_ended(machine: Machine) -> None:
    told = {**GITHUB, "MAKE_ROOM": "true"}
    assert machine.look(PRIVATE, told, ends=1)[0] == 0  # one file could not be removed, and there is room all the same
    status, said = machine.look(PRIVATE, told, after=PRIVATE, ends=1)  # as if sudo had asked for a password
    assert status == 1
    assert "needs 23 GB of free disk" in said


def test_of_a_large_disk_virtax_keeps_two_percent(machine: Machine) -> None:
    assert machine.look(44_500, whole=2_048_000)[0] == 0
    status, said = machine.look(43_500, whole=2_048_000)
    assert status == 1
    assert "virtax keeps 40 GB free" in said
