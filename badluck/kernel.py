"""The boot disk with badluck's kernel: one that is given, or the released one, fetched once and checked."""

from __future__ import annotations

import hashlib
import os
import urllib.request
from pathlib import Path

_URL = "https://github.com/skillmerc/badluck/releases/download/kernel-3/badluck-boot.raw"
_SHA256 = "6f81b90139fd27fa6e1d590e718d83f75c9fb4e78a20316c229fa5a1c7304b2e"


def boot_disk(given: Path | None, *, url: str = _URL, sha256: str = _SHA256) -> Path:
    if given:
        return given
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
