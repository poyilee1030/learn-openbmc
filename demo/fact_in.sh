#!/bin/bash
O=$1
bmc() { /usr/bin/sshpass -p 0penBmc ssh -F /dev/null -p 2222 -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR -o PubkeyAuthentication=no root@127.0.0.1 "$@" < /dev/null; }
tools/boot-timeline $SPL > $O/timeline
bmc 'cat /proc/uptime /proc/pressure/io /proc/pressure/cpu 2>&1; grep -h "" /proc/mtd; for p in /proc/[0-9]*; do [ -s $p/cmdline ] || echo "KT $(cut -d" " -f2,14,15 $p/stat 2>/dev/null)"; done | grep -E "jffs|mtd|spi|kworker"; systemctl show dropbearkey.service logrotate.service xyz.openbmc_project.User.Manager.service xyz.openbmc_project.Time.Manager.service systemd-timedated.service multi-user.target -p Id,InactiveExitTimestampMonotonic,ActiveEnterTimestampMonotonic,InactiveEnterTimestampMonotonic,CPUUsageNSec; dmesg | grep -i jffs2' > $O/facts
exit 0
