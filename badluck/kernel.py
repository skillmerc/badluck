# SPDX-License-Identifier: AGPL-3.0-only
"""The boot disk with badluck's kernel: one that is given, or the released one, fetched once and checked."""

from __future__ import annotations

import hashlib
import os
import urllib.request
from pathlib import Path

_URL = "https://github.com/skillmerc/badluck/releases/download/kernel-6/badluck-boot.raw"
_SHA256 = "0" * 64  # kernel-6 is not out yet: until then give a boot disk, as CI does


def boot_disk(given: Path | None, *, url: str = _URL, sha256: str = _SHA256) -> Path:
    if given:
        return given
    if sha256 == "0" * 64:
        raise RuntimeError(
            "no kernel is released for this version yet. Make one with kernel/release.sh and give it with --kernel, "
            "or take the last release from the branch main"
        )
    cache = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "badluck"
    kept = cache / f"{sha256}.raw"
    if kept.exists():
        return kept
    with urllib.request.urlopen(url, timeout=60) as answer:
        content = answer.read()
    if (is_really := hashlib.sha256(content).hexdigest()) != sha256:
        raise RuntimeError(f"{url} is not the kernel that this version of badluck was made with (sha256 {is_really})")
    cache.mkdir(parents=True, exist_ok=True)
    partial = kept.with_suffix(f".{os.getpid()}")
    partial.write_bytes(content)
    return partial.rename(kept)
