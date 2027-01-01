#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-only
# Run a Python case once, without network, and leave out the packages that its test does not load: a machine of badluck
# has room for 4 GB and 65,536 files. Files with a name of more than 100 characters go too: badluck could not pack them
# before v0.2.1.
# Usage: slim.sh <built case> <image>
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
cp "$here/point_plugin.py" "$1/"
docker run --rm --network none -v "$1:/case" -v "$here/keep.py:/keep.py:ro" -w /case -e BLIND_LOADED=/tmp/loaded "$2" sh -euc '
  echo "#!/bin/sh" > /usr/local/bin/point && chmod +x /usr/local/bin/point
  ./run
  venv/bin/python /keep.py /tmp/loaded
  find . -regextype posix-extended -type f -regex ".*/[^/]{101,}" -print -delete
  rm log
'
