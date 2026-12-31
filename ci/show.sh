#!/usr/bin/env bash
# Run a command, and put what it says on the summary page of the workflow's run too.
set -uo pipefail
said=${RUNNER_TEMP:-$(mktemp -d)}/badluck-said
"$@" 2>&1 | tee "$said"
status=${PIPESTATUS[0]}
{
  printf '```text\n$ %s\n' "${*##*/bin/}"
  grep -v '^  [0-9]* futures in ' "$said"
  printf '```\n'
} >> "${GITHUB_STEP_SUMMARY:-/dev/null}"
exit "$status"
