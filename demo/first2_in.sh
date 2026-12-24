#!/bin/bash
O=$1
bmc() { sshpass -p 0penBmc ssh -F /dev/null -p 2222 -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR -o PubkeyAuthentication=no root@127.0.0.1 "$@" < /dev/null; }
tools/boot-timeline $SPL > $O/timeline
bmc 'echo UP $(cat /proc/uptime); echo STAT $(head -1 /proc/stat); for u in dropbearkey logrotate xyz.openbmc_project.User.Manager xyz.openbmc_project.Time.Manager phosphor-ipmi-host systemd-hwdb-update systemd-journal-catalog-update xyz.openbmc_project.Network; do systemctl show $u.service -p Id,InactiveExitTimestampMonotonic,ActiveEnterTimestampMonotonic,InactiveEnterTimestampMonotonic,CPUUsageNSec | tr "\n" " "; echo; done; echo COW $(du -sk /run/initramfs/rw/cow); find /run/initramfs/rw/cow -type f -size +15k -exec ls -l {} \; | tr -s " " | cut -d" " -f5,9; systemctl show xyz.openbmc_project.User.Manager.service -p Id >/dev/null; journalctl -b -o short-monotonic --no-pager | grep -i "Initial clock\|logrotate\|groupadd\|new group\|Set NTP\|useradd\|usermod" | cut -c1-150 | sed "s/^/J /"; find /run/initramfs/rw/cow | cut -c23- | tr "\n" " " | fold -w 3000 | sed "s/^/F /"; echo; systemctl list-units --state=failed --no-legend --plain | cut -c1-90 | sed "s/^/FAILED /"' > $O/facts
bmc "$2; sync; sync" >> $O/facts 2>&1
exit 0
