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
  sqlite)
    say "A shop with an SQLite database. One program sells, another copies the log into the database."
    run "tail -n 8 examples/sqlite-wal-reset/run"
    say "120 must be sold. In a loop, about one run in a million loses some, and nobody can repeat it."
    say "badluck boots the shop once and takes a virtax point. Every clone of it lives another future."
    run "badluck hunt examples/sqlite-wal-reset"
    say "One pause at one instruction, and sales that were committed are gone. SQLite had this bug for 16 years."
    ;;
  install)
    say "Two jobs of a parallel make, on Ubuntu 26.04 as it is delivered. Nothing here is ours."
    run "tail -n 5 examples/parallel-install/run"
    run "badluck hunt examples/parallel-install"
    say "install -D saw that a directory is missing, and fails because the other one has made it by now."
    ;;
  glibc)
    say "Another one: four threads, two condition variables, by the book. It cannot hang."
    run "sed -n '21,35p' examples/glibc-lost-wakeup/pool.c"
    run "badluck hunt examples/glibc-lost-wakeup"
    say "With glibc 2.40 it can. pthread_cond_signal loses a wakeup. Reported in 2020, fixed in 2025."
    say "All that is needed is the line. The same trace comes out on any server, AMD or Intel."
    ;;
esac
