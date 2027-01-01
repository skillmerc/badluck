# SPDX-License-Identifier: AGPL-3.0-only
"""A case: a directory with a program `run` that must succeed in every future."""

from __future__ import annotations

import io
import os
import re
import tarfile
import tomllib
from dataclasses import dataclass
from pathlib import Path

import virtax

# busybox 1.37, by its digest: a future is only the same as long as every file in the machine is.
DEFAULT_IMAGE = "docker.io/library/busybox@sha256:5b0da975d434fb4475a57a353c505122dffbe8b066b7414a3a4391e20bc41028"

_HUB = "docker.io/library/"
_MIRRORS_OF_HUB = ("mirror.gcr.io/library/", "public.ecr.aws/docker/library/")
_WRITES_HOSTS = re.compile(rb"^[^#\n]*localhost[^#\n;&|>]*>\s*/etc/hosts(?![\w.~-])", re.MULTILINE)


@dataclass(frozen=True, slots=True)
class Case:
    """`directory` is copied to /case in a machine that is made from `image`."""

    directory: Path
    image: str = DEFAULT_IMAGE
    memory: int = 256 * virtax.MiB

    @classmethod
    def load(cls, directory: Path) -> Case:
        """Read a case from a directory. An optional badluck.toml says `image` and `memory` (in MiB)."""
        if not os.access(directory / "run", os.X_OK):
            raise ValueError(f"{directory} is no case: it has no program 'run'")
        settings = directory / "badluck.toml"
        said = tomllib.loads(settings.read_text()) if settings.exists() else {}
        unknown = said.keys() - {"image", "memory"}
        if unknown:
            raise ValueError(f"{settings}: nothing is called {', '.join(sorted(unknown))}")
        image, memory = said.get("image", DEFAULT_IMAGE), said.get("memory", 256)
        if not isinstance(image, str) or not isinstance(memory, int):
            raise ValueError(f"{settings}: image is a text and memory a number of MiB")
        return cls(directory, image, memory * virtax.MiB)

    def writes_hosts(self) -> bool:
        """Does `run` make /etc/hosts itself, with localhost in it? The README of v0.2.0 told it to in Ubuntu's images.
        One that only adds a name with >> does not count: it takes for granted that localhost is there."""
        return _WRITES_HOSTS.search((self.directory / "run").read_bytes()) is not None

    def archive(self) -> bytes:
        """The directory as a tar file, the same for the same files, whoever owns them and however old they are."""

        def plain(entry: tarfile.TarInfo) -> tarfile.TarInfo:
            entry.uid = entry.gid = entry.mtime = 0
            entry.uname = entry.gname = "root"
            return entry

        out = io.BytesIO()
        # GNU's format, because USTAR has no room for a name of more than 100 characters
        with tarfile.open(fileobj=out, mode="w", format=tarfile.GNU_FORMAT) as tar:
            for path in sorted(self.directory.iterdir()):
                tar.add(path, arcname=path.name, filter=plain)
        return out.getvalue()


def sources(image: str) -> tuple[str, ...]:
    """Where an image can be had. Docker's official images are in three registries, and with a digest it is the same
    image in each. A tag may be older in one than in another, so it is only asked of the registry it names."""
    if image.startswith(_HUB) and "@sha256:" in image:
        return *(mirror + image.removeprefix(_HUB) for mirror in _MIRRORS_OF_HUB), image
    return (image,)
