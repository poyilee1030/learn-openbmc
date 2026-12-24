#!/bin/bash
O=$1; export SSHPASS=0penBmc
bmc() { /usr/bin/sshpass -p 0penBmc ssh -F /dev/null -p 2222 -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR -o PubkeyAuthentication=no root@127.0.0.1 "$@" < /dev/null; }
bmc 'cat /proc/uptime; systemctl show multi-user.target dropbearkey.service obmc-host-reset@0.target xyz.openbmc_project.State.Host@0.service xyz.openbmc_project.Time.Manager.service mapper-wait@-xyz-openbmc_project-state-host0.service -p Id,InactiveExitTimestampMonotonic,ActiveEnterTimestampMonotonic,CPUUsageNSec; systemctl show -p UserspaceTimestampMonotonic,FinishTimestampMonotonic; journalctl -b -o short-monotonic --no-pager -u xyz.openbmc_project.State.BMC.service | grep "BMC_READY"; ls -la --time-style=+%s /etc/dropbear 2>/dev/null || ls -la /etc/dropbear' > $O/facts
mkdir -p ~/.ssh; printf 'Host bmc\n HostName 127.0.0.1\n Port 2222\n User root\n StrictHostKeyChecking no\n UserKnownHostsFile /dev/null\n LogLevel ERROR\n' > ~/.ssh/config
a=$SECONDS; /usr/bin/sshpass -p 0penBmc systemd-analyze -H bmc critical-chain --no-pager > $O/chain 2>&1; echo "critical-chain took $((SECONDS-a))"
if [ $2 = 1 ]; then a=$SECONDS; /usr/bin/sshpass -p 0penBmc systemd-analyze -H bmc plot > $O/plot.svg 2> $O/plot.err; echo "plot took $((SECONDS-a)) $(wc -c < $O/plot.svg)"; fi
if [ $3 = keyless ]; then bmc 'rm -f /etc/dropbear/dropbear_*_host_key; ls -la /etc/dropbear'; fi
bmc sync
exit 0
