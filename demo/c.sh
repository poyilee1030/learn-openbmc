. demo/lib2.sh
echo "=== the JSON moved away, right board (what the ROADMAP says)"
b "mv $R /root/; rm -f /var/configuration/system.json; touch /run/mark"; burn /tmp/right; b "reboot"; back; sleep 30; who; b "ls $R; ls $D; i2cdetect -y 8; i2cget -y 8 0x4d 0 w; ls $D/i2c-8/of_node"
echo "=== by hand"; b "echo lm75 0x4d > $D/i2c-8/new_device; dmesg | tail -2"; tools/sensor-path --sysfs 42.3; who
b "ls -la $D/8-004d/; cat $D/8-004d/modalias $D/8-004d/uevent; i2cdetect -y 8; i2cget -y 8 0x4d 0 w"
b "echo 0x4d > $D/i2c-8/delete_device; dmesg | tail -1"
b "echo tmp105 0x4d > $D/i2c-8/new_device; dmesg | tail -2"; tools/sensor-path --sysfs --step 0.0625 42.3
b "cat $D/8-004d/hwmon/hwmon*/update_interval; i2cget -f -y 8 0x4d 1; echo 28 > $D/8-004d/hwmon/hwmon0/update_interval; cat $D/8-004d/hwmon/hwmon*/update_interval $D/8-004d/hwmon/hwmon*/temp1_input; i2cget -f -y 8 0x4d 1"
b "echo 0x4d > $D/i2c-8/delete_device; echo national,lm75 0x4d > $D/i2c-8/new_device; ls $D/8-004d; echo 0x4d > $D/i2c-8/delete_device; echo TMP75 0x4d > $D/i2c-8/new_device; ls $D/8-004d; echo 0x4d > $D/i2c-8/delete_device"
b "echo lm75 0x4d > $D/i2c-8/new_device; touch /run/mark; reboot"; back; who
echo "=== put it back"; b "mv /root/qemu-ast2600-evb.json $R; touch /run/mark; reboot"; back; sleep 30; who
