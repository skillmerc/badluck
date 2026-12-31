#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-only
# Live the line of a known failure in 100 clones. Each has to fail with the message of the issue.
# Usage: replay.sh <case that its `get` has made ready>
set -euo pipefail
cd "$(dirname "$0")"
seen=$(mktemp) code=0 summary=${GITHUB_STEP_SUMMARY:-/dev/null}
line=$(sed -n "s/^$1: //p" lines)
echo "$1: $line" | tee -a "$summary"
grep -m 1 'model name' /proc/cpuinfo | tee -a "$summary"
badluck replay "$1" "$line" --times 100 | tee "$seen" || code=$?
grep ' clones: ' "$seen" >> "$summary" || echo "It did not come to its end, exit status $code" | tee -a "$summary"
grep -E "^[0-9]+ of 100 clones: exit status 1: said: .*$(cat "messages/$1")" "$seen" |
  awk '{ failed += $1 } END { exit failed != 100 }'
