#!/bin/bash
# 只在 step-3-demo 用：故意讓 QEMU 變慢，看 poweron 停在哪裡。$1 = 和 QEMU 搶同一顆 CPU 的忙碌迴圈數
bmc() { sshpass -p 0penBmc ssh -F /dev/null -p 2222 -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR -o PubkeyAuthentication=no -o ConnectTimeout=60 root@127.0.0.1 "$@" < /dev/null; }
for ((i = 0; i < $1; i++)); do taskset -c 0 bash -c 'while :; do :; done' & B+=($!); done
S=$(bmc "cut -d' ' -f1 /proc/uptime"); echo "@@ poweron at $S"
bmc obmcutil poweron
sleep $((110 + 70 * $1))
kill "${B[@]}" 2>/dev/null
echo "@@ END load=$1"; bmc obmcutil state | sed -n 2,3p; tools/bmc-status
sleep 45; echo "@@ LATER"; bmc obmcutil state | sed -n 2,3p
bmc "journalctl -b --no-pager -o short-monotonic | grep -E 'avsbus-disable@0.service: (Main|Start)|Host0 State|Power State|boot count|BOOTCOUNT|Quiesce|Chassis0 \(Power Off\)|Power0 \(?Off|Power is off|powered-off|wait-power-off|power OFF|Power0 to turn off|start-limit' | cut -c1-200"
