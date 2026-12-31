#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-only
# Does the test run without badluck? The same `run` in the same image, 20 times, one after the other, without network.
# `point` does nothing here. At least 19 have to pass. Usage: alone.sh <built case>
set -euo pipefail
case=$(realpath "$1") name=alone-$(basename "$1") said=$(mktemp)
image=$(sed -n 's/^image = "\(.*\)"$/\1/p' "$case/badluck.toml")
docker build -q -t "$name" -f - "$case" <<END
FROM $image
USER 0
COPY . /case
RUN echo '#!/bin/sh' > /usr/local/bin/point && chmod +x /usr/local/bin/point
WORKDIR /case
END
passed=0
for i in $(seq 20); do
  begin=$(date +%s%N) code=0
  timeout 300 docker run --rm --network none "$name" ./run > "$said" 2>&1 || code=$?
  [ "$code" != 0 ] || passed=$((passed + 1))
  echo "$i: exit status $code after $((($(date +%s%N) - begin) / 1000000)) ms. $(tail -n 1 "$said")"
  if [ "$code" != 0 ] && [ "$i" -le 3 ]; then cat "$said"; fi
done
echo "$(basename "$case"): $passed of 20 passed without badluck and without network" |
  tee -a "${GITHUB_STEP_SUMMARY:-/dev/null}"
[ "$passed" -ge 19 ]
