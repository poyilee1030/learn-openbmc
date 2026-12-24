. demo/lib.sh
tools/boot-timeline
$B 'dmesg | grep -E "learn|MP "; systemctl show -p ExecMainStartTimestampMonotonic xyz.openbmc_project.hwmontempsensor; readlink /sys/bus/i2c/devices/8-004d/driver' < /dev/null 2>&1 | sed 's/^/@V /'
tools/sensor-path 2>&1 | sed 's/^/@V /'
