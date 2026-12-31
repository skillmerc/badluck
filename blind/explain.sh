#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-only
# For reading, after the count: what badluck says about the first failure of a row. If it had come as far as a shorter
# line in the hunt, that one is explained, after a look whether it also gives the message of the issue in 100 clones.
# Usage: explain.sh <built case>
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd) case=$(basename "$1") said=$(mktemp) summary=${GITHUB_STEP_SUMMARY:-/dev/null}
line=$(head -n 1 "$here/lines/$case")
if [ -f "$here/lines/$case.short" ]; then
  line=$(cat "$here/lines/$case.short")
  badluck replay "$1" "$line" --times 100 | tee "$said" || true
  grep -qE "^100 of 100 clones: exit status 1: said: .*$(cat "$here/cases/$case/message")" "$said"
fi
badluck explain "$1" "$line" | tee -a "$said"
{ echo '```text' && echo "$line" && cat "$said" && echo '```'; } >> "$summary"
