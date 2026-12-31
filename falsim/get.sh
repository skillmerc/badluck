#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-only
# Install Falsim on a machine of GitHub's: the file of its own release, and what its docs say to do once on AMD.
# Usage: get.sh
set -euo pipefail
version=v0.4.0 sum=c3d5860abdd9ec1f35651b8880ee1ef88f0967eac31bd54d0adefad180a1c58c
curl -fsSL --retry 5 -o /tmp/falsim.tar.gz \
  "https://github.com/semistrict/falsim/releases/download/$version/falsim-x86_64-linux.tar.gz"
echo "$sum  /tmp/falsim.tar.gz" | sha256sum -c -
mkdir -p ~/falsim && tar xzf /tmp/falsim.tar.gz -C ~/falsim --strip-components 1
echo "$HOME/falsim/bin" >> "$GITHUB_PATH"
sudo chmod 666 /dev/kvm
grep -m 1 'model name' /proc/cpuinfo
nproc
# Its docs/pmu.md. If this machine does not let itself be set, Falsim says so and takes the other of its two clocks.
! grep -q AuthenticAMD /proc/cpuinfo || sudo ~/falsim/bin/falsim pmu enable || true
~/falsim/bin/falsim --version
~/falsim/bin/falsim doctor || true
~/falsim/bin/falsim pmu status || true
