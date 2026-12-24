#!/bin/bash
O=$1
bmc() { /usr/bin/sshpass -p 0penBmc ssh -F /dev/null -p 2222 -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR -o PubkeyAuthentication=no root@127.0.0.1 "$@" < /dev/null; }
date +%s.%N > $O/inside
for i in 1 2 3 4 5; do a=$EPOCHREALTIME; u=$(bmc 'cat /proc/uptime'); echo "$a $EPOCHREALTIME $u"; done > $O/clock
bmc 'systemctl list-jobs --no-pager; systemctl --failed --no-pager; ls -la /usr/bin/systemd-stdio-bridge /usr/bin/systemd-analyze; systemctl --version; cat /proc/loadavg /proc/stat' > $O/misc 2>&1
bmc 'systemctl show --no-pager' > $O/manager
time bmc "systemctl show '*' --all --no-pager -p Id,Type,ActiveState,Result,InactiveExitTimestampMonotonic,ActiveEnterTimestampMonotonic,ActiveExitTimestampMonotonic,InactiveEnterTimestampMonotonic,ExecMainStartTimestampMonotonic,CPUUsageNSec,After,Requires,Wants,NRestarts" > $O/units
bmc 'journalctl -b -o short-monotonic --no-pager' > $O/journal
bmc dmesg > $O/dmesg
if [ $2 = 1 ]; then mkdir -p ~/.ssh
 printf 'Host bmc\n HostName 127.0.0.1\n Port 2222\n User root\n StrictHostKeyChecking no\n UserKnownHostsFile /dev/null\n' > ~/.ssh/config
 (/usr/bin/sshpass -p 0penBmc systemd-analyze -H bmc time; /usr/bin/sshpass -p 0penBmc systemd-analyze -H bmc blame --no-pager | head -40; /usr/bin/sshpass -p 0penBmc systemd-analyze -H bmc critical-chain --no-pager) > $O/analyze 2>&1; fi
exit 0
