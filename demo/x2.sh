. demo/lib.sh
echo @@TRAP
$B 'cd /sys/bus/i2c/devices; cd 8-004d; basename $(readlink driver); strings of_node/compatible; cat name modalias' < /dev/null
echo @@END
bmc 'cat /proc/modules; dmesg | grep 8-004d'
bmc 'modprobe learn-lm75; readlink 8-004d/driver; cat /proc/modules'
tools/sensor-path 42.3
