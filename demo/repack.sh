#!/bin/bash
# repack.sh IN OUT '在 squashfs-root 裡執行的指令'
set -eu
IN=$(realpath "$1"); OUT=$(realpath -m "$2"); D=$(mktemp -d); cd "$D"
sudo unsquashfs -q -n -o $((0xa00000)) -d root "$IN" > /dev/null
( cd root && sudo bash -euc "$3" )
unsquashfs -s -o $((0xa00000)) "$IN" | grep -E 'Compression|Block size|dict|filters' >&2 || true
sudo mksquashfs root r.sq -comp "$(unsquashfs -s -o $((0xa00000)) "$IN" | awk '/^Compression/{print $2}')" -b 262144 -noappend -quiet -no-progress > /dev/null
[ "$(stat -c %s r.sq)" -le $((0x2000000)) ]
cp "$IN" "$OUT"; dd if=/dev/zero bs=1M count=32 status=none | tr '\0' '\377' | dd of="$OUT" bs=1M seek=10 conv=notrunc status=none
dd if=r.sq of="$OUT" bs=1M seek=10 conv=notrunc status=none; stat -c '%s %n' r.sq >&2; sudo rm -rf "$D"
