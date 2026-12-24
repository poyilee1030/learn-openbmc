. demo/lib.sh
b 'which i2cget i2cdetect i2ctransfer dtc fdtdump hexdump strings lsmod zcat; uname -a; cat /proc/device-tree/model; echo; ls -la /sys/firmware/fdt'
b "ls -la $D/8-004d/ $D/8-004d/hwmon/*; cd $D/8-004d; cat name modalias uevent; readlink of_node driver subsystem; ls of_node/; cat of_node/compatible; echo"
b 'zcat /proc/config.gz | grep -E "LM75|I2C_CHARDEV|OF_OVERLAY|OF_DYNAMIC|CONFIG_OF="; lsmod | head'
b "ls $D; ls -la $D/7-002e/; cat $D/7-002e/name $D/7-002e/uevent"
b 'dmesg | grep -iE "lm75|i2c|adt74|hwmon|24c0"'
b 'i2cdetect -y 8; i2cget -y 8 0x4d 0 w; i2cget -f -y 8 0x4d 0 w; i2cget -f -y 8 0x4d 1'
for i in {1..20}; do tools/sensor-path 42.3 && break; sleep 2; done
b 'i2cget -f -y 8 0x4d 0 w; i2cget -f -y 8 0x4d 1'
b "ls -l $D/8-004d/hwmon/hwmon*/update_interval; cat $D/8-004d/hwmon/hwmon*/update_interval"
b "echo 0x4d > $D/i2c-8/delete_device; ls -d $D/8-004d; dmesg | tail -3"
b "echo lm75 0x4d > $D/i2c-8/new_device; dmesg | tail -3"
b "echo lm75 0x4e > $D/i2c-8/new_device; ls -la $D/8-004e; dmesg | tail -4; cat $D/8-004e/hwmon/hwmon*/temp1_input"
b "echo 0x4e > $D/i2c-8/delete_device; ls -d $D/8-004e; dmesg | tail -2"
b "echo nosuch 0x4e > $D/i2c-8/new_device; ls $D/8-004e; dmesg | tail -4; echo 0x4e > $D/i2c-8/delete_device"
tools/fru -o /tmp/other BOARD_PRODUCT_NAME='Other Board'
f() { timeout 60 sshpass -p 0penBmc ssh -F /dev/null -p 2222 -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR -o PubkeyAuthentication=no root@127.0.0.1 "cat > $D/7-0050/eeprom && busctl call xyz.openbmc_project.FruDevice /xyz/openbmc_project/FruDevice xyz.openbmc_project.FruDeviceManager ReScan" < $1; }
red; f /tmp/other; sleep 25; red; b "ls -d $D/8-004d; cat $D/8-004d/hwmon/hwmon*/temp1_input"
b "echo 8-004d > /sys/bus/i2c/drivers/lm75/unbind; ls $D/8-004d; cat $D/8-004d/name"
b "echo 8-004d > /sys/bus/i2c/drivers/lm75/bind; ls $D/8-004d"
b 'cat /sys/firmware/fdt | base64 -w0 | wc -c; md5sum /sys/firmware/fdt'
echo @@FDT; b 'gzip -c /sys/firmware/fdt | base64 -w0' | sed -n 2p
