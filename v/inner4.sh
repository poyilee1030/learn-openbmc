echo '@@BLOCK 14'
BMC="sshpass -p 0penBmc ssh -p 2222 -o StrictHostKeyChecking=no"
BMC="$BMC -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR root@127.0.0.1"
bmc() { $BMC "cd /sys/bus/i2c/devices; $*" < /dev/null; }
bmc 'cat 8-004d/name; strings 8-004d/of_node/compatible; cat 8-004d/hwmon/hwmon*/update_interval'
tools/sensor-path 42.3
bmc i2cget -f -y 8 0x4d 1
echo "@@EXIT $?"
echo '@@BLOCK 15'
bmc 'cd 8-004d/hwmon/hwmon*; echo 220 > update_interval; i2cget -f -y 8 0x4d 1'
tools/sensor-path --step 0.0625 42.3 -10.3
echo "@@EXIT $?"
