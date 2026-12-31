#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-only
# How often does badluck find the bug of an example, and is each failure there again? With a version of the program that
# does not have the bug, nothing may fail.
# Usage: bench/hunt.sh <example> <version> <minutes> [number of the first future]
# Two machines that start at different numbers look at different futures. Exit status 0: all is as it should be.
set -euo pipefail
example=$1 version=$2 minutes=$3 start=${4:-0}
case=examples/$example
seen=$(mktemp -d)
trap 'rm -rf "$seen"' EXIT
summary=${GITHUB_STEP_SUMMARY:-/dev/null}

grep -m 1 'model name' /proc/cpuinfo
nproc
[ ! -e "$case/build" ] || "$case/build" "$version"
if [ "$version" = GNU ]; then # Ubuntu 26.04 has them beside the ones by uutils
  sed -i -E 's/\b(mkdir|install) /gnu\1 /' "$case/run"
  cat "$case/run"
fi

badluck hunt "$case" --minutes "$minutes" --start "$start" --all | tee "$seen/found" || [ "${PIPESTATUS[0]}" = 1 ]
grep '^[0-9]* futures in' "$seen/found" | sed "s/^/$example $version from $start on, /" | tee -a "$summary"
echo "What virtax says about clones that it lost:"
sudo journalctl -u 'virtax-*' --no-pager -o cat | grep -E ' WARN|ERROR' | grep -i vmm | grep -v 'frozen layer' |
  tail -n 50 || true

grep '^  seed=' "$seen/found" | sort -u | sed -n 1,40p > "$seen/lines" || true
case $version in
  3.51.3 | 18.6 | 2.41 | GNU)
    [ ! -s "$seen/lines" ] || { echo "It failed, and it should not."; exit 1; }
    exit
    ;;
esac
[ -s "$seen/lines" ] || { echo "It found nothing."; exit 1; }

# Each failure has to be there again in every one of 100 clones, after a new boot. Of the frequent ones only 40.
while read -r future; do
  badluck replay "$case" "$future" --times 100 < /dev/null || [ $? -le 2 ] # 1: it fails, 2: not in every clone
done < "$seen/lines" | grep ' clones: ' | tee -a "$seen/again" "$summary"
if grep -v '^100 of 100 clones: ' "$seen/again" || grep ' exit status 0' "$seen/again"; then
  echo "These did not fail in every clone."
  exit 1
fi
[ "$(wc -l < "$seen/again")" -eq "$(wc -l < "$seen/lines")" ]
