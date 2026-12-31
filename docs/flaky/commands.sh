#!/usr/bin/env bash
# Tries every command that the guide prints, on tests that are meant to pass. One line for each.
set -u
ok() { if "$@" > /tmp/o 2>&1; then echo "OK    $*   -> $(tail -1 /tmp/o | cut -c1-100)"; else echo "FAIL $? $*"; tail -4 /tmp/o; bad=1; fi; }
bad=0
cd "$(mktemp -d)"
printf 'module a\n\ngo 1.22\n' > go.mod
printf 'package a\n\nimport "testing"\n\nfunc TestName(t *testing.T) {}\n' > a_test.go
ok go test -run '^TestName$' -count=1000 -failfast .
ok go test -shuffle=on .
ok taskset -c 0 go test -run '^TestName$' -count=1000 .
ok go test -race .
printf 'def test_name():\n    assert True\n' > test_file.py
ok pip install --break-system-packages pytest pytest-repeat pytest-randomly
ok python3 -m pytest -x --count=1000 test_file.py::test_name
ok docker run --rm --cpuset-cpus 0 alpine nproc
ok docker run --rm --network none alpine true
printf "import { test, expect } from '@playwright/test';\ntest('a', () => { expect(1).toBe(1); });\n" > file.spec.ts
ok npm install --no-fund --no-audit @playwright/test
ok npx playwright test file.spec.ts --repeat-each=100 --retries=0 -x
i=0; for i in $(seq 1 1000); do /bin/true || { echo "run $i failed"; break; }; done; echo "OK    the loop, last run $i"
sudo apt-get update > /dev/null 2>&1; sudo apt-get install -y rr > /dev/null 2>&1
echo "rr, for information, it needs hardware counters:"; rr record --chaos /bin/true 2>&1 | tail -3
exit $bad
