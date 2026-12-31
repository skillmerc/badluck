#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0
# Build the badluck guest kernel. Usage: kernel/build.sh <linux tree> <output bzImage>
# The tree is a plain Linux 6.18; the patch is applied once.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
tree=$1
out=$2
cd "$tree"
cc="gcc"
command -v ccache >/dev/null && cc="ccache gcc"
if [ ! -d drivers/virt/badluck ]; then
  mkdir drivers/virt/badluck
  cp "$here"/badluck/* drivers/virt/badluck/
  mv drivers/virt/badluck/badluck.h drivers/virt/badluck/badluck_task.h include/linux/
  patch -s -p1 < "$here/hooks.patch"
fi
# the files that the kernel begins with: the first program, and a busybox
musl-gcc -static -march=x86-64 -Os -Wall -Wextra -s -idirafter /usr/include \
  -idirafter /usr/include/x86_64-linux-gnu -I "$here/badluck" -o badluck-init "$here/../guest/init.c"
cat > badluck-files <<END
dir /dev 0755 0 0
nod /dev/console 0600 0 0 c 5 1
file /init $PWD/badluck-init 0755 0 0
file /busybox $(command -v busybox) 0755 0 0
END
make -s allnoconfig >/dev/null
./scripts/kconfig/merge_config.sh -m .config "$here/config" >/dev/null
./scripts/config --set-str INITRAMFS_SOURCE "$PWD/badluck-files"
make -s olddefconfig
# Every line of the fragment must have made it into the real config.
missing=$(grep -E '^CONFIG_|is not set$' "$here/config" | sed 's/^# \(CONFIG_[A-Z0-9_]*\) is not set/\1 off/' | while read -r a b; do
  case "$b" in
    off) grep -q "^$a=" .config && echo "$a is on" || true ;;
    *) grep -qxF "$a${b:+ $b}" .config || echo "$a${b:+ $b}" ;;
  esac
done)
[ -z "$missing" ] || { echo "not in the kernel's config:"; echo "$missing"; exit 1; }
make -s -j"$(nproc)" CC="$cc" KBUILD_BUILD_USER=skillmerc KBUILD_BUILD_HOST=badluck \
  KBUILD_BUILD_TIMESTAMP="Fri Jan 1 00:00:00 UTC 2027" bzImage
cp arch/x86/boot/bzImage "$out"
ls -l "$out"
