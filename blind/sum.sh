#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-only
# A sum over all files of a built case, to see that the one that is hunted in is the one that stood.
# Usage: sum.sh <built case>
set -euo pipefail
sum=$(tar --sort=name --mtime=@0 --owner=0 --group=0 --numeric-owner -cf - -C "$1" . | sha256sum | cut -c1-16)
echo "$(basename "$1"), all files: $sum" | tee -a "${GITHUB_STEP_SUMMARY:-/dev/null}"
