# SPDX-License-Identifier: AGPL-3.0-only
"""Where a lab gets its images from, when not every registry answers. Without a virtax."""

import asyncio
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from badluck import lab
from badluck.case import DEFAULT_IMAGE, Case, sources

GOOGLE, AMAZON, DOCKER = sources(DEFAULT_IMAGE)
READY = SimpleNamespace(ready=True, failed=None, waiting=None)
SILENT = SimpleNamespace(ready=False, failed=None, waiting="too many requests")
MISSING = SimpleNamespace(ready=False, failed="no such image", waiting=None)


class Registries:
    """In the place of virtax's disks: each disk is as its registry lets it be."""

    def __init__(self, *disks: SimpleNamespace) -> None:
        self.disks = dict(zip((GOOGLE, AMAZON, DOCKER), disks, strict=True))
        self.asked: list[str] = []

    async def from_image(self, image: str, **_: Any) -> SimpleNamespace:
        self.asked.append(image)
        return self.disks[image]

    async def get(self, disk: SimpleNamespace) -> SimpleNamespace:
        return disk

    def fetch(self) -> Any:
        client: Any = SimpleNamespace(disk=self)
        return asyncio.run(lab.Lab(client)._fetch(DEFAULT_IMAGE))


@pytest.fixture(autouse=True)
def impatient(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(lab, "_HEAD_START", 0.3)
    monkeypatch.setattr(lab, "_LONGEST_FETCH", 1.2)


def test_one_registry_is_enough() -> None:
    registries = Registries(READY, MISSING, MISSING)
    assert registries.fetch() is READY
    assert registries.asked == [GOOGLE]


def test_a_registry_that_only_says_wait_is_not_waited_for() -> None:
    registries = Registries(SILENT, SILENT, READY)
    assert registries.fetch() is READY
    assert registries.asked == [GOOGLE, AMAZON, DOCKER]


def test_an_image_that_nobody_gives() -> None:
    with pytest.raises(RuntimeError, match="nobody gave the image") as error:
        Registries(MISSING, SILENT, MISSING).fetch()
    assert f"{GOOGLE}: no such image" in str(error.value)
    assert f"{AMAZON}: too many requests" in str(error.value)


def test_an_empty_hosts_file_stays_out_unless_the_case_writes_it(tmp_path: Path) -> None:
    run = tmp_path / "run"
    run.write_text("#!/bin/sh\npoint\ncurl http://localhost\n")
    assert "! '(' -path ./etc/hosts -size 0 ')' |" in lab._fill_files(Case(tmp_path))
    run.write_text("#!/bin/sh\necho 127.0.0.1 localhost > /etc/hosts\npoint\n")
    assert "hosts" not in lab._fill_files(Case(tmp_path))
