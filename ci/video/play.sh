#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-only
# What is recorded for the video: real commands on a real virtax, and a word in between. Usage: play.sh <part>
# cut.py then takes the waiting out.
set -uo pipefail
cd "$(dirname "$0")/../.." || exit

say() { printf '\n\033[1;33m# %s\033[0m\n' "$1"; }

run() {
  printf '\n\033[1;32m$\033[0m '
  for ((i = 0; i < ${#1}; i++)); do printf '%s' "${1:i:1}"; sleep 0.03; done
  echo
  eval "$1"
}

case $1 in
  mkdir)
    say "A lock as many shell scripts have it: whoever makes the directory may go in."
    run "cat examples/mkdir-lock/run"
    say "Let us look for a future in which that goes wrong, on Ubuntu 26.04 as it is delivered."
    say "badluck boots it once and takes a virtax point. Every clone of the point lives another future."
    run "badluck hunt examples/mkdir-lock"
    say "Both have looked before either made it. The kernel refuses the second one, and mkdir says that all is well."
    ;;
  sqlite)
    say "Now a rare one. A shop keeps its books in SQLite. One program sells, one copies the log into the database."
    run "tail -n 8 examples/sqlite-wal-reset/run"
    say "120 must be sold. In a loop, 3 runs of 4,086,494 lost some. Nobody will ever see one of them again."
    run "badluck hunt examples/sqlite-wal-reset --minutes 30"
    say "One pause at one instruction, and sales that were committed are gone. SQLite had this bug from 2010 to 2026."
    say "With the line that starts with seed it is there again, as often as you like."
    ;;
  postgres)
    say "The last one is in Postgres. Two clerks write invoices. SERIALIZABLE promises that no number comes twice."
    run "sed -n '26,37p' examples/postgres-serializable/run"
    run "badluck hunt examples/postgres-serializable"
    say "One clerk found the book empty, and is about to note that he looked. In that moment the other one writes."
    say "This was in Postgres from 2011 on. The fix, in August 2026, is just below nbtsearch.c:2712: look again."
    say "All that is needed is the line that starts with seed. It fails like this on AMD and on Intel."
    ;;
esac
