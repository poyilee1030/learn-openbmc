. demo/lib2.sh
b 'cat /proc/version; dmesg | grep -iE "lm75|tmp105"'; sleep 8; who
tools/sensor-path --step 0.0625 42.3 -10.3; b "cat $D/8-004d/hwmon/hwmon*/update_interval; i2cget -f -y 8 0x4d 1; ls -la $D/8-004d/"
burn /tmp/other; sleep 25; who
