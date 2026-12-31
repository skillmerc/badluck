#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0
# Fetch the Linux that we build on. Usage: kernel/linux.sh <directory>
set -euo pipefail
version=6.18.71
sum=d11c81147c62c5e79497a5b21c53e157cc76ffca768b677f52d8433664896536
curl -fsSL --retry 5 -o "$1/linux-$version.tar.xz" "https://cdn.kernel.org/pub/linux/kernel/v6.x/linux-$version.tar.xz"
echo "$sum  $1/linux-$version.tar.xz" | sha256sum -c -
