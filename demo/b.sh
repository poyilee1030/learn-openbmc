. demo/lib2.sh
b 'cat /proc/version; dmesg | grep -iE "lm75|i2c-8|tmp75|bus 8 "; journalctl -b -o short-monotonic --no-pager | grep -iE "hwmontemp|tmp75|QEMU.Temp" | tail -8'
sleep 8; who; for i in {1..10}; do tools/sensor-path --step 0.0625 42.3 && break; sleep 2; done; tools/sensor-path --step 0.0625 -10.3 42.1 127.99
b "ls -la $D/8-004d/; ls -l $D/8-004d/hwmon/hwmon*/; dmesg | grep -iE 'lm75|i2c-8|tmp75'"
echo "=== delete by hand while the service runs"; b "echo 0x4d > $D/i2c-8/delete_device"; who; sleep 20; who; red
echo "=== add lm75 by hand instead"; b "echo lm75 0x4d > $D/i2c-8/new_device"; sleep 10; who; b 'systemctl restart xyz.openbmc_project.hwmontempsensor'; sleep 10; who; red
echo "=== other board"; burn /tmp/other; sleep 25; who; red
echo "=== right board"; burn /tmp/right; sleep 25; who; red
b 'journalctl -b -o short-monotonic --no-pager -u xyz.openbmc_project.hwmontempsensor | tail -12; dmesg | grep -iE "i2c-8" | tail'
echo "=== restart the service: does the device go away?"; b "systemctl stop xyz.openbmc_project.hwmontempsensor; sleep 2; ls -d $D/8-004d; systemctl reset-failed; systemctl start xyz.openbmc_project.hwmontempsensor"; sleep 10; who
