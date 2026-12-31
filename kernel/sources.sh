#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0
# The sources of all GPL programs in the boot disk that are not in this repository. Usage: kernel/sources.sh <directory>
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
out=$(realpath "$1")
"$here/linux.sh" "$out"
sudo sed -i 's/^Types: deb$/Types: deb deb-src/' /etc/apt/sources.list.d/ubuntu.sources
sudo apt-get update -q
cd "$out"
apt-get source --download-only -q busybox
