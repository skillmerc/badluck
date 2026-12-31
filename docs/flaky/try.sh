#!/usr/bin/env bash
# Runs each of the three tests N times in four settings and prints one table.
set -u
N=${N:-1000}
go test -c -o plain.test . && go test -race -c -o race.test . || exit 1
run() { # the command in front, the test: how many of N runs fail, one process for all as with go test -count
  $1 -test.run "^$2\$" -test.count="$N" -test.v 2>&1 | awk '
    /^--- (PASS|FAIL):/ { n++; if ($2 == "FAIL:") { c++; if (!f) f = n } }
    END { printf "%d of %d", c, n; if (f) printf ", first in run %d", f }'
}
race() { # the test: in how many of N runs does the race detector report a race? A new process for each run, as with
  # go test -race, because within one process it reports the same race only once. Without GORACE each start sleeps for a
  # second at its end
  for _ in $(seq "$N"); do GORACE=atexit_sleep_ms=0 ./race.test -test.run "^$1\$" 2>&1 | grep -c 'WARNING: DATA RACE'; done | awk '
    { n++; if ($1 > 0) { c++; if (!f) f = n } }
    END { printf "%d of %d", c, n; if (f) printf ", first in run %d", f }'
}
load() { for _ in 1 2 3 4 5 6 7 8; do yes > /dev/null & done; }
echo "Processors: $(nproc). $(go version). $(sed -n 's/^model name.*: //p' /proc/cpuinfo | head -1). Kernel $(uname -r)."
echo
echo "| Test | As it is | One processor | Eight times 'yes' beside it | go test -race: runs with a race reported |"
echo "|---|---|---|---|---|"
for t in TestFixedWait TestWorkerHasStarted TestTwoAdd; do
  a=$(run ./plain.test $t)
  b=$(run "taskset -c 0 ./plain.test" $t)
  load; c=$(run ./plain.test $t); kill $(jobs -p) 2>/dev/null; wait 2>/dev/null
  d=$(race $t)
  echo "| $t | $a | $b | $c | $d |"
done
