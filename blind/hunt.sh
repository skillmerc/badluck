#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-only
# One hour of hunting, once, from future 0 on or from another one. Then up to three failures with the message of the
# issue live 100 times more, each after a new boot. At last one failure of each kind lives again and all it says is
# printed. Usage: hunt.sh <built case> <file with the message of the issue> [number of the first future]
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd) case=$1 message=$2 seen=$(mktemp -d)
summary=${GITHUB_STEP_SUMMARY:-/dev/null}
grep -m 1 'model name' /proc/cpuinfo
nproc
# After its hour badluck makes the first line shorter and explains it. If that takes more than 20 minutes it is stopped,
# and has five to remove its machines. In the blind test it was killed at once: Ubuntu's `timeout` sends the signal to
# its own group too and hears it itself. With --foreground only badluck gets it. What stays behind all the same would
# hold the memory that the replays need.
code=0
timeout --foreground --signal=INT --kill-after=5m 80m badluck hunt "$case" --minutes 60 --start "${3:-0}" --all |
  tee "$seen/found" || code=$?
[ "$code" -le 1 ] || echo "badluck hunt ended with $code" | tee -a "$summary"
badluck clean || echo "badluck clean ended with $?" | tee -a "$summary"
python "$here/kinds.py" "$seen/found" "$message" "$seen" | tee -a "$summary"
while IFS= read -r line; do
  code=0
  badluck replay "$case" "$line" --times 100 < /dev/null | tee "$seen/replay" || code=$?
  grep ' clones: ' "$seen/replay" | tee -a "$summary" ||
    echo "This replay did not come to its end, exit status $code" | tee -a "$summary"
done < "$seen/again"
if [ -s "$seen/read" ]; then
  lines=()
  while IFS= read -r line; do lines+=("$line"); done < "$seen/read"
  python "$here/look.py" "$case" "${lines[@]}"
fi
