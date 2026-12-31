#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-only
# The boot disk of every badluck machine. Usage: boot-disk.sh <bzImage> <out.raw>
#
# It has two partitions. The first holds the kernel, which UEFI starts without
# a boot loader; its command line is built in. The second is the file system
# that the machine works in: empty, and the same one in every machine. What
# would be random in it is fixed here. The file is only the beginning of the
# disk, up to the last byte that is not zero; how large the whole disk has to
# be is in the partition table.
set -euo pipefail
kernel=$1 out=$2
export SOURCE_DATE_EPOCH=1798761600
one=4241444c-5543-4b00-0001-000000000001
two=4241444c-5543-4b00-0002-000000000002
MiB=$((1024 * 1024))
disk=$((4096 * MiB)) begins=$((32 * MiB)) matters=$((96 * MiB))

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
truncate -s "$disk" "$work/disk"
sfdisk -q "$work/disk" <<END
label: gpt
label-id: $one
start=1MiB, size=31MiB, type=U, uuid=$one, name=badluck
start=32MiB, size=4063MiB, type=L, uuid=$two, name=root
END

truncate -s $((31 * MiB)) "$work/fat"
mkfs.vfat --invariant -n BADLUCK "$work/fat" > /dev/null
mmd -i "$work/fat" ::/EFI ::/EFI/BOOT
mcopy -i "$work/fat" "$kernel" ::/EFI/BOOT/BOOTX64.EFI
dd if="$work/fat" of="$work/disk" bs=1M seek=1 conv=notrunc status=none

mke2fs -q -t ext4 -U "$two" -m 0 -N 65536 -J size=8 -O sparse_super2,^resize_inode \
  -E "offset=$begins,hash_seed=$two,packed_meta_blocks=1,num_backup_sb=0,lazy_itable_init=1,nodiscard" \
  "$work/disk" 4063M

# all but the second copy of the partition table, at the very end
cmp -s -i "$matters" -n $((disk - matters - MiB)) "$work/disk" /dev/zero
head -c "$matters" "$work/disk" > "$out"
