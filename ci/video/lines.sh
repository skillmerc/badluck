#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-only
# Live the lines that the film shows, each in 100 clones after a new boot. What comes out has to be what the film shows,
# word for word, trace included. Usage: lines.sh
set -uo pipefail
cd "$(dirname "$0")/../.." || exit
machine=$(grep -m 1 'model name' /proc/cpuinfo | sed 's/.*: //') wrong=0
while IFS='|' read -r case line film; do
  here=$(badluck replay "examples/$case" "$line" --times 100 < /dev/null | grep -m 1 ' clones: ')
  [ "$here" = "$film" ] && word=same || { word=DIFFERENT wrong=1; }
  echo "$machine, $case: $word: $here" | tee -a "${GITHUB_STEP_SUMMARY:-/dev/null}"
done < ci/video/lines
exit $wrong
