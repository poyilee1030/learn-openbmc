. demo/lib.sh
bmc 'cat /proc/modules; readlink 8-004d/driver; cat 8-004d/name; ls /usr/lib/modules/*; dmesg | grep -iE "learn|taint|8-004d"; df -h / /run/initramfs/ro 2>/dev/null; cat /proc/mtd'
tools/sensor-path 42.3
bmc 'ls /sys/bus/i2c/devices/; for d in *-*; do [ -e $d/driver ] || echo "$d $(cat $d/modalias)"; done'
