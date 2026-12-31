#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-only
# The name under which a built case is kept from one job to the next. Another recipe has another name, so what is
# hunted in is what stood. Usage: key.sh <case>
set -euo pipefail
cd "$(dirname "$0")"
parts=(build.sh fetch.sh "cases/$1")
! grep -q python/slim.sh "cases/$1/get" || parts+=(python)
echo "blind-$1-$(find "${parts[@]}" -type f | LC_ALL=C sort | xargs sha256sum | sha256sum | cut -c1-16)"
