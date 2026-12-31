#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0
# From nothing to the boot disk: get Linux, patch it, build it. Usage: kernel/release.sh <out.raw>
# For Ubuntu 26.04 on x86-64. Takes about five minutes on four processors.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
out=$(realpath "$1")
sudo apt-get update -q
sudo apt-get install -y -q bc bison busybox-static dosfstools flex libelf-dev libssl-dev mtools musl-tools
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
"$here/linux.sh" "$work"
mkdir "$work/linux"
tar -xJf "$work"/linux-*.tar.xz -C "$work/linux" --strip-components 1
"$here/build.sh" "$work/linux" "$work/bzImage"
"$here/../guest/boot-disk.sh" "$work/bzImage" "$out"
