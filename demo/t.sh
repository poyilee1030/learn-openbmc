. demo/lib.sh
tools/boot-timeline
$B 'systemd-analyze blame --no-pager; echo ==; systemctl show -p ExecMainStartTimestampMonotonic xyz.openbmc_project.hwmontempsensor; dmesg | grep learn; systemctl list-units --all --no-pager --no-legend "modprobe@*"; journalctl -b -o short-monotonic --no-pager | tail -40' < /dev/null 2>&1 | sed 's/^/@V /'
