import io
import os
import tarfile
from pathlib import Path

import pytest
import virtax

from groundhog.case import Case


@pytest.fixture
def directory(tmp_path: Path) -> Path:
    run = tmp_path / "run"
    run.write_text("#!/bin/sh\npoint\n")
    run.chmod(0o755)
    return tmp_path


def test_a_directory_with_a_program_run_is_enough(directory: Path) -> None:
    case = Case.load(directory)
    assert case.memory == 256 * virtax.MiB
    assert "busybox" in case.image


def test_settings(directory: Path) -> None:
    (directory / "groundhog.toml").write_text('image = "docker.io/library/debian:13"\nmemory = 512\n')
    assert Case.load(directory) == Case(directory, "docker.io/library/debian:13", 512 * virtax.MiB)


@pytest.mark.parametrize("text", ["imige = 'x'", "memory = '512M'", "image = 7"])
def test_settings_that_mean_nothing_are_refused(directory: Path, text: str) -> None:
    (directory / "groundhog.toml").write_text(text)
    with pytest.raises(ValueError, match=r"groundhog\.toml"):
        Case.load(directory)


def test_no_program_run(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="no program 'run'"):
        Case.load(tmp_path)


def test_the_same_files_make_the_same_archive(directory: Path) -> None:
    case = Case.load(directory)
    before = case.archive()
    os.utime(directory / "run", (1, 1))
    assert case.archive() == before
    with tarfile.open(fileobj=io.BytesIO(before)) as tar:
        assert [(entry.name, entry.mode, entry.uid) for entry in tar] == [("run", 0o755, 0)]
