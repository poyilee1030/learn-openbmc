. demo/lib.sh
bmc 'cat /proc/modules; readlink 8-004d/driver; cat 8-004d/name 8-004d/modalias; tr "\0" " " < 8-004d/of_node/compatible; cat 8-004d/hwmon/*/name; dmesg | grep -iE "learn|8-004d"; ls /sys/bus/i2c/drivers | grep -i lm75'
bmc 'modprobe learn-lm75; readlink 8-004d/driver; cat /proc/modules'
tools/sensor-path 42.3
