# SPDX-License-Identifier: AGPL-3.0-only
import io
import os
import tarfile
from pathlib import Path

import pytest
import virtax

from badluck.case import DEFAULT_IMAGE, Case, sources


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
    (directory / "badluck.toml").write_text('image = "docker.io/library/debian:13"\nmemory = 512\n')
    assert Case.load(directory) == Case(directory, "docker.io/library/debian:13", 512 * virtax.MiB)


@pytest.mark.parametrize("text", ["imige = 'x'", "memory = '512M'", "image = 7"])
def test_settings_that_mean_nothing_are_refused(directory: Path, text: str) -> None:
    (directory / "badluck.toml").write_text(text)
    with pytest.raises(ValueError, match=r"badluck\.toml"):
        Case.load(directory)


@pytest.mark.parametrize(
    ("line", "writes"),
    [
        ("echo 127.0.0.1 localhost > /etc/hosts", True),
        ("echo '127.0.0.1 localhost' >/etc/hosts && point", True),
        ("echo 127.0.0.1 localhost > /etc/hosts; echo 127.0.0.1 db >> /etc/hosts", True),
        ("echo 127.0.0.1 db >> /etc/hosts", False),
        ("grep -q localhost /etc/hosts || echo 127.0.0.1 localhost >>/etc/hosts", False),
        ("sed 's/localhost/& db/' /etc/hosts > /tmp/hosts && cat /tmp/hosts > /etc/hosts", False),
        ("grep localhost /etc/hosts > /etc/hosts-before", False),
        ("# echo 127.0.0.1 localhost > /etc/hosts", False),
        ("cat /etc/hosts > seen", False),
        ("echo ALL > /etc/hosts.allow", False),
        ("curl http://localhost", False),
    ],
)
def test_whether_run_writes_the_hosts_itself(directory: Path, line: str, writes: bool) -> None:
    (directory / "run").write_text(f"#!/bin/sh\n{line}\npoint\n")
    assert Case.load(directory).writes_hosts() is writes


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


def test_names_and_links_longer_than_a_hundred_characters(directory: Path) -> None:
    deep = Path("d" * 90, "e" * 90, "f" * 90, "g" * 150)
    (directory / deep).parent.mkdir(parents=True)
    (directory / deep).write_text("here")
    (directory / "link").symlink_to(deep)
    with tarfile.open(fileobj=io.BytesIO(Case.load(directory).archive())) as tar:
        content = tar.extractfile(str(deep))
        assert content is not None
        assert content.read() == b"here"
        assert tar.getmember("link").linkname == str(deep)


def test_an_image_with_a_digest_is_the_same_in_every_registry() -> None:
    digest = DEFAULT_IMAGE.partition("@")[2]
    assert sources(DEFAULT_IMAGE) == (
        f"mirror.gcr.io/library/busybox@{digest}",
        f"public.ecr.aws/docker/library/busybox@{digest}",
        DEFAULT_IMAGE,
    )


@pytest.mark.parametrize("image", ["docker.io/library/debian:13", "ghcr.io/skillmerc/thing@sha256:12", "debian"])
def test_any_other_image_comes_from_where_it_says(image: str) -> None:
    assert sources(image) == (image,)
