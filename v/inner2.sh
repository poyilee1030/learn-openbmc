echo '@@BLOCK 7'
BMC="sshpass -p 0penBmc ssh -p 2222 -o StrictHostKeyChecking=no"
BMC="$BMC -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR root@127.0.0.1"
bmc() { $BMC "cd /sys/bus/i2c/devices; $*" < /dev/null; }
bmc 'ls -d i2c-8 8-004d'
bmc i2cdetect -y 8 | sed -n '1p;6p'
bmc i2cget -y 8 0x4d 0 w
echo "@@EXIT $?"
echo '@@BLOCK 8'
bmc 'echo lm75 0x4d > i2c-8/new_device; ls -d 8-004d; ls 8-004d; dmesg | tail -n 2'
tools/sensor-path --sysfs 42.3
echo "@@EXIT $?"
echo '@@BLOCK 9'
bmc 'echo 0x4d > i2c-8/delete_device; ls -d 8-004d'
bmc 'echo LM75 0x4d > i2c-8/new_device; ls 8-004d; echo 0x4d > i2c-8/delete_device'
bmc 'echo lm75 0x4d > i2c-8/new_device'
bmc reboot
sleep 30
until bmc obmcutil state 2> /dev/null | grep -q BMCState.Ready; do sleep 5; done
bmc 'ls -d 8-004d'
echo "@@EXIT $?"
