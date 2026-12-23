#!/bin/bash
# 只在 step-3-demo 用：不從外面一直問，用 busctl monitor 錄下狀態變化。$1 是要執行的指令
set -u
B=https://127.0.0.1:2443
R() { curl -sk --max-time 30 -u root:0penBmc "$B$1"; }
I() { timeout 40 ipmitool -C 17 -I lanplus -H 127.0.0.1 -p 2623 -U root -P 0penBmc "$@"; }
bmc() { sshpass -p 0penBmc ssh -F /dev/null -p 2222 -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR -o PubkeyAuthentication=no -o ConnectTimeout=20 root@127.0.0.1 "$@" < /dev/null; }
M="busctl monitor --json=short --match \"type='signal',interface='org.freedesktop.DBus.Properties',member='PropertiesChanged',path_namespace='/xyz/openbmc_project/state'\" --match \"type='signal',path_namespace='/org/openbmc/control'\""
bmc "$M" > dbus.log 2> dbus.err & W=$!
sleep 8
b=$(date +%s.%N); echo "@@ ACTION $1 at $b (BMC $(bmc date +%s))"
bmc "$1"
sleep "${2:-110}"
kill $W
echo "@@ DBUS"; cat dbus.err
jq -rc --argjson b "$(bmc date +%s.%N | cut -d. -f1)" 'select(.type=="signal") | [((.["timestamp-realtime"] // .timestamp) / 1000000 | tostring), .path, .member, (.payload.data | tostring | .[0:330])] | join(" ")' dbus.log || head -c 3000 dbus.log
for p in Systems/system Chassis/chassis; do R /redfish/v1/$p | jq -c '["FINAL",.Id,.PowerState,.Status.State]'; done; I power status
bmc obmcutil state
echo "@@ JOURNAL"
bmc "journalctl -b --no-pager -o short-monotonic | grep -vE 'netipmid|ipmid\[|dropbear|Per-Connection|kernel:' | tail -n 170"
echo "@@ TARGETS"
bmc 'systemctl cat --no-pager phosphor-reboot-host@.service phosphor-wait-power-on@.service start_host@.service obmc-host-quiesce@.target; systemctl show -p OnFailure --value phosphor-wait-power-on@0.service'
