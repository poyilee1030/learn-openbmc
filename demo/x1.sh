. demo/lib.sh
bmc 'cat /proc/modules; ls -d 8-004d/driver && readlink 8-004d/driver; cat 8-004d/name 8-004d/modalias; cat 8-004d/uevent; ls 8-004d 8-004d/hwmon/*; grep . 8-004d/hwmon/*/temp1_* 8-004d/hwmon/*/name'
bmc 'dmesg | grep -iE "learn|taint|8-004d|udev"; cat /proc/sys/kernel/tainted; systemd-analyze 2>&1 | head -2; journalctl -b -o short-monotonic | grep -iE "learn|modprobe|udev" | head'
bmc 'modinfo learn-lm75; find /usr/lib/modules /lib/udev/rules.d/80* | xargs ls -ld; ls -la /boot; readlink -f /sbin/modprobe; uname -r; zcat /proc/config.gz | grep -iE "MODUL|KALLSYMS|LM75"; cat /usr/lib/modules/*/modules.alias'
tools/sensor-path 42.3 -10.3 127.9 -128
bmc 'i2cdetect -y 8 | sed -n "1p;6p"'
bmc 'dmesg | grep -E "learn_lm75|i2c-8|Run /" ; journalctl -b -o short-monotonic --no-pager | grep -iE "udev|hwmontemp|EntityManager|entity-manager" | head -20; systemctl show -p ExecMainStartTimestampMonotonic xyz.openbmc_project.hwmontempsensor; systemctl show -p ActiveEnterTimestampMonotonic systemd-udev-trigger systemd-udevd'
echo "=== write limits"; bmc 'cd 8-004d/hwmon/hwmon*; for v in 80250 -10250 200000 -200000 abc; do echo $v > temp1_max; cat temp1_max; i2cget -f -y 8 0x4d 3 w; done; echo 80000 > temp1_max; echo 5 > temp1_input'
echo "=== no chip"; bmc 'echo learn-lm75 0x4e > i2c-8/new_device; ls 8-004e; dmesg | tail -3; echo 0x4e > i2c-8/delete_device'
echo "=== rmmod"; bmc 'rmmod learn_lm75; ls 8-004d; cat /proc/modules; dmesg | tail -2'; sleep 3; rf; tools/sensor-path
bmc 'busctl get-property xyz.openbmc_project.HwmonTempSensor /xyz/openbmc_project/sensors/temperature/QEMU_Temp xyz.openbmc_project.Sensor.Value Value; systemctl --failed --no-pager'
echo "=== asleep"; bmc 'i2cset -y 8 0x4d 1 1; i2cget -y 8 0x4d 1; modprobe learn-lm75; i2cget -f -y 8 0x4d 1'; tools/sensor-path --sysfs 33; sleep 8; rf; bmc 'journalctl -b -u xyz.openbmc_project.hwmontempsensor --no-pager | tail -5'
bmc 'systemctl restart xyz.openbmc_project.hwmontempsensor'; sleep 6; tools/sensor-path 34
make -C learn-lm75 > /dev/null 2>&1; $B 'cat > /tmp/x86.ko' < learn-lm75/learn-lm75.ko; bmc 'rmmod learn_lm75; insmod /tmp/x86.ko; dmesg | tail -2; modprobe learn-lm75'
echo "=== without the rule"; bmc 'rm /usr/lib/udev/rules.d/80-learn-modprobe.rules; touch /run/x; reboot'; ready; bmc 'ls /run/x; cat /proc/modules; ls 8-004d; systemctl --failed --no-pager; journalctl -b -u xyz.openbmc_project.hwmontempsensor --no-pager | tail -5'; rf; tools/sensor-path -t 5
bmc 'modprobe learn-lm75; ls 8-004d'; sleep 5; rf
