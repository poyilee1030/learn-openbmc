#!/bin/bash
# QEMU, with every flash write also recorded in $WRITE_LOG
args=()
for a in "$@"; do
  case $a in file=*,format=raw,if=mtd) f=${a#file=}; f=${f%,format=raw,if=mtd}
    a="if=mtd,driver=blklogwrites,file.driver=raw,file.file.driver=file,file.file.filename=$f,log.driver=file,log.filename=$WRITE_LOG,log-super-update-interval=1" ;; esac
  args+=("$a")
done
exec "$REAL_QEMU" "${args[@]}"
