#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-only
# Build a case of the blind test: its `run`, and what its `get` fetches and builds.
# Usage: blind/build.sh <case> <folder to make>
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd) case=$1
mkdir -p "$2" && out=$(cd "$2" && pwd)
cp "$here/cases/$case/run" "$here/cases/$case/badluck.toml" "$out/"
"$here/cases/$case/get" "$out"
chmod -R go-w "$out" # as the cache gives them back
# a machine of badluck has room for 65,536 files and 4 GB, those of the image included
echo "$case: $(find "$out" | wc -l) files, $(du -sm "$out" | cut -f1) MB"
