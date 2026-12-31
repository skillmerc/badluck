#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-only
# The second half of "found": a line that a hunt gave lives again in 100 clones, after a new boot. The hunts' own jobs
# had no room for it, see README.md. This ends well only if all 100 fail with the message of the issue.
# Usage: replay.sh <built case> <which line of its file in lines>
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd) case=$(basename "$1") seen=$(mktemp) code=0
summary=${GITHUB_STEP_SUMMARY:-/dev/null}
line=$(sed -n "$2p" "$here/lines/$case")
echo "$case, line $2: $line" | tee -a "$summary"
grep -m 1 'model name' /proc/cpuinfo | tee -a "$summary"
badluck replay "$1" "$line" --times 100 | tee "$seen" || code=$?
grep ' clones: ' "$seen" >> "$summary" || echo "It did not come to its end, exit status $code" | tee -a "$summary"
grep -E "^[0-9]+ of 100 clones: exit status 1: said: .*$(cat "$here/cases/$case/message")" "$seen" |
  awk '{ failed += $1 } END { exit failed != 100 }'
