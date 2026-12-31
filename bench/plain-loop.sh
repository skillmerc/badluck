#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-only
# The obvious way to look for a rare failure: the same case in a loop, natively, many at a time. A run that takes a
# minute has failed.
# Usage: bench/plain-loop.sh <case> <seconds> <loops>
set -euo pipefail
case=$(realpath "$1") seconds=$2 loops=$3
work=$(mktemp -d /dev/shm/plain.XXXXXX)
trap 'rm -rf "$work"' EXIT
mkdir "$work/bin"
printf '#!/bin/sh\n' > "$work/bin/point"
chmod +x "$work/bin/point"
export PATH=$work/bin:$PATH

one_loop() {
  local runs=0 failures=0
  while [ "$SECONDS" -lt "$seconds" ]; do
    cp -R "$case" "$work/$1"
    (cd "$work/$1" && timeout 60 ./run > said 2>&1) || { failures=$((failures + 1)); tail -n 1 "$work/$1/said" >&2; }
    rm -rf "${work:?}/$1"
    runs=$((runs + 1))
  done
  echo "$runs $failures" > "$work/count.$1"
}

for ((i = 0; i < loops; i++)); do one_loop "$i" & done
wait
cat "$work"/count.* | awk -v s="$seconds" -v l="$loops" '
  { runs += $1; failures += $2 }
  END { printf "%d runs in %d s, %d at a time, %.0f a second: %d failed\n", runs, s, l, runs / s, failures }'
