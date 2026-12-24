echo '@@BLOCK 11'
BMC="sshpass -p 0penBmc ssh -p 2222 -o StrictHostKeyChecking=no"
BMC="$BMC -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR root@127.0.0.1"
bmc() { $BMC "cd /sys/bus/i2c/devices; $*" < /dev/null; }
until bmc 'ls 8-004d' 2> /dev/null; do sleep 1; done
bmc 'cat 8-004d/name; ls i2c-8/of_node | grep -c lm75; dmesg | grep "i2c-8:"'
tools/sensor-path --step 0.0625 42.3
echo "@@EXIT $?"
echo '@@BLOCK 12'
tools/fru -o /tmp/other.bin BOARD_PRODUCT_NAME='Other Board'
$BMC 'cat > /sys/bus/i2c/devices/7-0050/eeprom' < /tmp/other.bin
bmc busctl call xyz.openbmc_project.FruDevice /xyz/openbmc_project/FruDevice \
  xyz.openbmc_project.FruDeviceManager ReScan
sleep 20
bmc 'ls -d 8-004d; dmesg | grep "i2c-8:" | tail -n 1'
echo "@@EXIT $?"
