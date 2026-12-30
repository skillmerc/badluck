#!/usr/bin/env bash
# From nothing to the boot disk: get Linux, patch it, build it. Usage: kernel/release.sh <out.raw>
# For Ubuntu 26.04 on x86-64. Takes about five minutes on four processors.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
out=$(realpath "$1")
version=6.18.71
sum=d11c81147c62c5e79497a5b21c53e157cc76ffca768b677f52d8433664896536
sudo apt-get update -q
sudo apt-get install -y -q bc bison busybox-static dosfstools flex libelf-dev libssl-dev mtools musl-tools
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
curl -fsSL -o "$work/linux.tar.xz" "https://cdn.kernel.org/pub/linux/kernel/v6.x/linux-$version.tar.xz"
echo "$sum  $work/linux.tar.xz" | sha256sum -c -
tar -xJf "$work/linux.tar.xz" -C "$work"
"$here/build.sh" "$work/linux-$version" "$work/bzImage"
"$here/../guest/boot-disk.sh" "$work/bzImage" "$out"
