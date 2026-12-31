#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-only
# Before the first hunt: is badluck's machine large enough for the case, and does the test pass there while nobody is
# paused? This is no hunt. Usage: inside.sh <built case>
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
python "$here/look.py" "$1" "seed=0 rand=0"
badluck replay "$1" "seed=0 rand=0" | tee -a "${GITHUB_STEP_SUMMARY:-/dev/null}"
