#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-only
# A project's files as they were at one commit. Usage: fetch.sh <owner/repository> <commit> <folder to make>
set -euo pipefail
mkdir -p "$3" && cd "$3"
git init -q
git fetch -q --depth 1 "https://github.com/$1" "$2"
git checkout -q FETCH_HEAD
[ "$(git rev-parse HEAD)" = "$2" ]
