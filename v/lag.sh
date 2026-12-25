#!/bin/bash
# 在 BMC 開著時跑：Reset 回來的那一刻，和一秒後，QEMU 寫進檔案的筆數差多少
BMC="sshpass -p 0penBmc ssh -p 2222 -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR root@127.0.0.1"
bmc() { $BMC "$*" < /dev/null; }
N=io.github.poyilee1030.BootCounter
n() { tools/flash-replay "$WRITE_LOG"; }
round() {
  local a b c d
  a=$(n); sleep 2; b=$(n)
  bmc "busctl call $N /io/github/poyilee1030/boot_counter $N Reset"; c=$(n); sleep 2; d=$(n)
  echo "$1 idle=$((b-a)) at_return=$((c-b)) two_seconds_later=$((d-b))"
}
sleep 20
for i in $(seq 12); do round quiet; done
for j in 1 2 3 4 5 6; do (while :; do dd if=/dev/zero of=/tmp/load$j bs=1M count=200 conv=fsync status=none; done) & P+=" $!"; done
for i in $(seq 25); do round busy; done
kill $P
