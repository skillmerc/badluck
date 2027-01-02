#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-only
# A built case of a Java test once more, with Java's serial garbage collector: one more line in its `jvm.args`, and every
# other file as it was. README.md says why, under "A later hour". Usage: later.sh <built case> <folder to make>
set -euo pipefail
mkdir -p "$(dirname "$2")"
cp -R "$1" "$2"
echo '"-XX:+UseSerialGC"' >> "$2/jvm.args"
echo "What is different now:"
code=0
diff -r "$1" "$2" || code=$?
[ "$code" = 1 ] # 0 would be no difference, and 2 that it could not compare
