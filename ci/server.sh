#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-only
# Try all of this on a server of your own, over SSH: install a virtax there, do what the README says word for word,
# measure, and hunt. Usage: ci/server.sh <user@address> <private key> [minutes for each of the two hunts]
# The server needs Ubuntu 24.04 or later, KVM, and sudo without a question. It takes about an hour. What it finds comes
# back into the directory server-<address>. If the connection breaks, call it again: it goes on where it was.
set -uo pipefail

# This part runs on the server. The other part follows what it says; a line with @@ is for that one.
there() {
  set -eE -o pipefail
  trap 'echo "@@ failed"' ERR
  export DEBIAN_FRONTEND=noninteractive
  mkdir -p out
  {
    grep -m 1 'model name' /proc/cpuinfo
    echo "$(nproc) processors, Linux $(uname -r), virtualization: $(systemd-detect-virt || true)"
  } | tee out/machine
  sudo apt-get update -q > /dev/null

  if [ "$(printf '%s\n' 6.17 "$(uname -r)" | sort -V | head -n 1)" != 6.17 ]; then
    [ ! -e newer-linux ] || { echo "It still starts with Linux $(uname -r)." && false; }
    echo "== virtax needs Linux 6.17 or later. Getting Ubuntu's newer one, and starting the server again"
    sudo apt-get install -y -q linux-generic-hwe-24.04 | tee newer-linux > /dev/null
    echo "@@ again"
    sudo systemctl reboot
    exit
  fi

  echo "== KVM"
  [ -e /dev/kvm ] || sudo modprobe kvm_intel 2> /dev/null || sudo modprobe kvm_amd 2> /dev/null || true
  [ -e /dev/kvm ] || { echo "There is no /dev/kvm. Is virtualization switched on in the BIOS?" && false; }

  echo "== virtax"
  sudo apt-get install -y -q git python3-venv binutils curl openssh-server "linux-headers-$(uname -r)" > /dev/null
  [ -d badluck ] || git clone -q https://github.com/skillmerc/badluck
  read -r card address < <(ip -o route get 1.1.1.1 | sed -E 's/.* dev ([^ ]+).* src ([^ ]+).*/\1 \2/')
  if [ -n "${OWN_CARD:-}" ] || [ ! -e "/sys/class/net/$card/device" ]; then
    # A bond or a VLAN. No machine of badluck has a network, so a pair of cards that leads nowhere will do.
    card=badluck0 address=10.213.0.1
    [ -e /sys/class/net/$card ] || sudo ip link add $card type veth peer name badluck1
    sudo ip addr replace $address/24 dev $card
    sudo ip link set badluck1 up && sudo ip link set $card up
  fi
  VIRTAX_CARD=$card VIRTAX_ADDRESS=$address badluck/ci/virtax-up.sh
  VIRTAX_API=$address VIRTAX_API_KEY=$(cat ~/virtax-one/.virtax-state/api-key)
  export VIRTAX_API VIRTAX_API_KEY

  echo "== What the README says, word for word"
  python3 -u badluck/ci/readme.py badluck/README.md 2>&1 | tee out/readme || echo "== NOT THE SAME HERE"

  cd badluck
  [ -d .venv ] || python3 -m venv .venv
  .venv/bin/pip install -q -c ci/tested-with.txt .
  examples/sqlite-wal-reset/get && examples/glibc-lost-wakeup/get
  echo "== Times"
  .venv/bin/python bench/timings.py examples/sqlite-wal-reset "" 200 20 | tee ../out/times
  for bug in sqlite-wal-reset glibc-lost-wakeup; do
    echo "== $bug, from nothing"
    .venv/bin/badluck hunt "examples/$bug" --minutes "$1" --all 2>&1 | tee "../out/$bug" || [ "${PIPESTATUS[0]}" = 1 ]
  done
  echo "@@ finished"
}

if [ "${1:-}" = --there ]; then
  there "$2"
  exit
fi

target=${1:?user@address} key=${2:?the private key} minutes=${3:-10}
back=server-${target#*@}
mkdir -p "$back"
on() {
  ssh -i "$key" -o BatchMode=yes -o StrictHostKeyChecking=accept-new -o UserKnownHostsFile="$back/known_hosts" \
    -o ConnectTimeout=10 -o ServerAliveInterval=10 "$target" "$@"
}
which_boot() { on 'cat /proc/sys/kernel/random/boot_id' 2> /dev/null; }
start() {
  seen=0
  on "cd badluck-run && { [ ! -e log ] || cat log >> before; }
    OWN_CARD=${OWN_CARD:-} setsid nohup bash server.sh --there $minutes > log 2>&1 < /dev/null &"
}

on 'mkdir -p badluck-run && cat > badluck-run/server.sh' < "$0" || exit
boot=$(which_boot) seen=0 end=
on 'pgrep -f "[s]erver.sh --there" || tail -n 1 badluck-run/log | grep "^@@ finished"' > /dev/null 2>&1 || start
until [ "$end" = finished ] || [ "$end" = failed ]; do
  sleep 5
  on "tail -c +$((seen + 1)) badluck-run/log" > "$back/news" 2> /dev/null || continue
  seen=$((seen + $(wc -c < "$back/news")))
  grep -v '^@@ ' "$back/news"
  end=$(sed -n 's/^@@ //p' "$back/news" | tail -n 1)
  if [ "$end" = again ]; then
    until now=$(which_boot) && [ "$now" != "$boot" ]; do sleep 5; done
    boot=$now
    start
  fi
done
on 'tar -cz -C badluck-run out log' | tar -xz -C "$back"
rm -f "$back/news" "$back/known_hosts"

echo
echo "It has $end. What it found is in $back:"
grep -h -E 'model name|virtualization|clones: |did not come out|futures a second|futures in [0-9]+ s, [0-9]+ failed\.' "$back"/out/*
echo
echo "If you pay for this server by the hour: delete the machine now."
[ "$end" = finished ]
