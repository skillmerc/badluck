#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-only
# Install a one-server virtax on this machine, reached over SSH to itself.
# Usage: ci/virtax-up.sh [directory for cluster.toml and its state]
# Writes VIRTAX_API and VIRTAX_API_KEY to $GITHUB_ENV when that is set.
set -euo pipefail

dir=${1:-$HOME/virtax-one}
size=${VIRTAX_POOL_SIZE:-48GiB}
release=${VIRTAX_RELEASE:-latest}  # or a number, as 0.1.28

[ -e /dev/kvm ] || { echo "no /dev/kvm on this machine" >&2; exit 1; }
"$(dirname "$0")/room.sh"

# The server's own card and address: the way out, unless told otherwise.
read -r card address < <(ip -o route get 1.1.1.1 | sed -E 's/.* dev ([^ ]+).* src ([^ ]+).*/\1 \2/')
card=${VIRTAX_CARD:-$card} address=${VIRTAX_ADDRESS:-$address}

# SSH to this machine with a key made here, and sudo without a question.
if ! ssh -o BatchMode=yes -o StrictHostKeyChecking=accept-new "$USER@$address" 'sudo -n true' 2>/dev/null; then
  dpkg -s openssh-server >/dev/null 2>&1 || sudo apt-get install -y -q openssh-server
  mkdir -p ~/.ssh && chmod 700 ~/.ssh
  [ -f ~/.ssh/id_ed25519 ] || ssh-keygen -q -t ed25519 -N '' -f ~/.ssh/id_ed25519
  cat ~/.ssh/id_ed25519.pub >> ~/.ssh/authorized_keys
  chmod 600 ~/.ssh/authorized_keys
  chmod go-w ~
  sudo systemctl start ssh
  ssh -o BatchMode=yes -o StrictHostKeyChecking=accept-new "$USER@$address" 'sudo -n true'
fi

[ "$release" = latest ] || export VIRTAX_VERSION=$release
mkdir -p "$dir" && cd "$dir"
[ -x virtax-install ] || curl -fsSL https://storage.googleapis.com/virtax-releases/install-virtax-install.sh | sh
cat > cluster.toml <<TOML
[release]
version = "$release"

[cluster]
ssh = "$USER@$address"
at = "$address"
name_servers = ["1.1.1.1", "8.8.8.8"]

[[cluster.ranges]]
name = "ports"
use = "ports"
blocks = ["$address/32"]
only = [{ from = 30000, to = 32767 }]

[[cluster.ranges]]
name = "hosts"
use = "hosts"
blocks = ["$address/32"]

[cluster.worker]
outside = "$card"

[[control]]
name = "ctl-0"

[[worker]]
name = "worker-0"

[worker.storage.pools.local]
file = "/var/lib/virtax/pool.img"
size = "$size"

[[ingress]]
name = "ingress-0"
addresses = ["$address"]
TOML
./virtax-install up cluster.toml --dry-run
./virtax-install up cluster.toml

command -v vx >/dev/null || [ -x ~/.local/bin/vx ] || curl -fsSL https://storage.googleapis.com/virtax-releases/install-vx.sh | sh
key=$(cat .virtax-state/api-key)
if [ -n "${GITHUB_ENV:-}" ]; then
  echo "::add-mask::$key"
  { echo "VIRTAX_API=$address"; echo "VIRTAX_API_KEY=$key"; } >> "$GITHUB_ENV"
  echo "$HOME/.local/bin" >> "$GITHUB_PATH"
fi
VIRTAX_API=$address VIRTAX_API_KEY=$key ~/.local/bin/vx node list
