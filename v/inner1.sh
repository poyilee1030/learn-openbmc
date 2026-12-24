echo '@@BLOCK 3'
BMC="sshpass -p 0penBmc ssh -p 2222 -o StrictHostKeyChecking=no"
BMC="$BMC -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR root@127.0.0.1"
bmc() { $BMC "cd /sys/bus/i2c/devices; $*" < /dev/null; }
bmc 'cd 8-004d; basename $(readlink driver); strings of_node/compatible; cat name modalias'
bmc 'grep learn /usr/lib/modules/*/modules.alias; cat /proc/modules'
tools/sensor-path 42.3 -10.3
echo "@@EXIT $?"
echo '@@BLOCK 5'
bmc 'zcat /proc/config.gz | grep -E "MODULES=|MODULE_UNLOAD=|SENSORS_LM75="'
bmc 'ls /usr/lib/udev/rules.d | grep ^80; find /usr/lib/modules -name "*.ko"; ls /boot | wc -l'
bmc 'dmesg | grep learn'
echo "@@EXIT $?"
echo '@@BLOCK 6'
bmc 'rmmod learn_lm75; ls 8-004d'
sleep 2
curl -sk -u root:0penBmc https://127.0.0.1:2443/redfish/v1/Chassis/QEMU_Board/Sensors/temperature_QEMU_Temp | grep -m 1 '"Reading"'
bmc 'i2cset -y 8 0x4d 1 1; modprobe learn-lm75; i2cget -f -y 8 0x4d 1; cat 8-004d/hwmon/hwmon*/temp1_input'
bmc 'systemctl restart xyz.openbmc_project.hwmontempsensor'
tools/sensor-path 61.5
echo "@@EXIT $?"
echo '@@BLOCK 7'
bmc 'echo learn-lm75 0x4e > i2c-8/new_device; ls 8-004e; dmesg | tail -n 2'
bmc 'echo 0x4e > i2c-8/delete_device'
echo "@@EXIT $?"
echo '@@BLOCK 9'
$BMC 'cat > /tmp/learn-lm75.ko' < /tmp/learn-lm75.ko
bmc 'rmmod learn_lm75; insmod /tmp/learn-lm75.ko; dmesg | tail -n 1; cat 8-004d/hwmon/hwmon*/temp1_input'
echo "@@EXIT $?"
