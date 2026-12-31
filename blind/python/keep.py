# SPDX-License-Identifier: AGPL-3.0-only
"""Of the Python packages of a case keep only those that its test loads, and compile what it loads. Python would do that
in every boot otherwise: in the machine all files are from 1970, and it takes what it has compiled for out of date.

Usage: keep.py <file with the paths that were loaded>"""

import py_compile
import shutil
import sys
import sysconfig
from pathlib import Path

packages = Path(sysconfig.get_path("purelib"))
loaded = [Path(path) for path in Path(sys.argv[1]).read_text().splitlines()]
used = {path.relative_to(packages).parts[0] for path in loaded if path.is_relative_to(packages)}
for entry in packages.iterdir():
    if entry.name in used or entry.suffix in {".dist-info", ".pth"}:
        continue
    if entry.is_dir():
        shutil.rmtree(entry)
    else:
        entry.unlink()
print("kept:", *sorted(used))
for path in loaded:
    if path.suffix == ".py" and path.is_relative_to("/case"):
        py_compile.compile(str(path), invalidation_mode=py_compile.PycInvalidationMode.UNCHECKED_HASH)
