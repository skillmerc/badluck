#!/usr/bin/env bash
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
    say "Now a rare one. A shop keeps its books in SQLite. One program sells, another copies the log into the database."
    run "tail -n 8 examples/sqlite-wal-reset/run"
    say "120 must be sold. In a loop, 1 run of 2,587,720 lost some. Nobody will ever see that one again."
    run "badluck hunt examples/sqlite-wal-reset"
    say "One pause at one instruction, and sales that were committed are gone. SQLite had this bug for 16 years."
    say "In 30 minutes one machine finds 8 such futures. Each is there again, 100 times of 100."
    ;;
  glibc)
    say "Another one: four threads, two condition variables, by the book. It cannot hang."
    run "sed -n '21,35p' examples/glibc-lost-wakeup/pool.c"
    run "badluck hunt examples/glibc-lost-wakeup"
    say "With glibc 2.40 it can. pthread_cond_signal loses a wakeup. Reported in 2020, fixed in 2025."
    say "All that is needed is the line. The same trace comes out on any server, AMD or Intel."
    ;;
esac
