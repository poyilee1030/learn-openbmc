. demo/lib.sh
FD="xyz.openbmc_project.FruDevice /xyz/openbmc_project/FruDevice xyz.openbmc_project.FruDeviceManager"
now() { date +%s.%N; }
sensor() { bmc "busctl get-property $D $P xyz.openbmc_project.Sensor.Value Value 2>&1"; }
st() { echo "--- $1"; bmc "busctl tree --list xyz.openbmc_project.FruDevice | grep FruDevice/; busctl get-property $D $P xyz.openbmc_project.Sensor.Value Value 2>&1; busctl tree --list xyz.openbmc_project.EntityManager | grep -i board"; rf $S | tail -1; }
wr() { python3 demo/mk.py - "$1" $2 > /tmp/w.bin; bmc "busctl call $FD WriteFru qyay 7 80 $(stat -c %s /tmp/w.bin) $(od -An -v -tu1 /tmp/w.bin | tr -s '\n ' ' ')" 2>&1; }
waitfor() { local t=$(now); for i in $(seq 200); do r=$(sensor); case "$1$r" in on*d\ *|off*o\ prop*|off*nknown*|off*rrno*|off*ould*|off*ailed*) break;; esac; sleep .1; done; echo "$1 after $(python3 -c "print(round($(now)-$t,2))") s: $r"; }
echo "=== hw"; bmc 'ls -l /sys/bus/i2c/devices/ | sed "s/.*devices.//"; ls -l /sys/bus/i2c/devices/7-0050/; cat /sys/bus/i2c/devices/7-0050/name; hexdump -C /sys/bus/i2c/devices/7-0050/eeprom | head -40; dmesg | grep -iE "at24|eeprom|adt|7-00"'
bmc 'systemctl show xyz.openbmc_project.FruDevice -p ExecStart,ActiveState,NRestarts; journalctl -b --no-pager -o short-monotonic -u xyz.openbmc_project.FruDevice; busctl introspect xyz.openbmc_project.FruDevice /xyz/openbmc_project/FruDevice; which i2cget i2cdetect i2ctransfer hexdump od dd ipmitool md5sum'
st "Probe TRUE"
echo "=== probe"; bmc "sed -i \"s/\\\"TRUE\\\"/\\\"xyz.openbmc_project.FruDevice({'PRODUCT_PRODUCT_NAME': '^Learn EVB\$'})\\\"/\" $F; grep Probe $F; systemctl stop $E; rm -f $C1; systemctl reset-failed; systemctl start $E $H"; sleep 12; st "FRU probe, EEPROM as booted"
wr "Learn EVB"; waitfor on; st "right name"
bmc "busctl introspect xyz.openbmc_project.FruDevice /xyz/openbmc_project/FruDevice/Learn_EVB; hexdump -C /sys/bus/i2c/devices/7-0050/eeprom | head -20"
wr "Other"; waitfor off; st "other name"
wr "Learn EVB"; waitfor on
wr "Learn EVB 2"; waitfor off; st "longer name"
wr "Learn EVB"; waitfor on
for bad in hdrsum areasum len0 lenbig fieldlong oneletter; do echo "=== WriteFru $bad"; wr "Learn EVB" $bad; done
sleep 3; st "after refused"
for bad in hdrsum areasum len0 lenbig fieldlong oneletter; do echo "=== raw $bad"; python3 demo/mk.py /tmp/b.bin "Learn EVB" $bad; bmc 'cat > /sys/bus/i2c/devices/7-0050/eeprom' < /tmp/b.bin; T=$(bmc 'cut -d. -f1 /proc/uptime'); bmc "busctl call $FD ReScan"; sleep 6; st "raw $bad"; bmc "journalctl -b --no-pager -o cat -u xyz.openbmc_project.FruDevice --since -7s"; done
python3 demo/mk.py /tmp/b.bin "Learn EVB"; bmc 'cat > /sys/bus/i2c/devices/7-0050/eeprom' < /tmp/b.bin; bmc "busctl call $FD ReScan"; waitfor on
echo "=== set-property"; bmc "busctl set-property xyz.openbmc_project.FruDevice /xyz/openbmc_project/FruDevice/Learn_EVB xyz.openbmc_project.FruDevice PRODUCT_PRODUCT_NAME s Renamed" 2>&1; waitfor off; st renamed
bmc 'cat /sys/bus/i2c/devices/7-0050/eeprom' > /tmp/after.bin; xxd /tmp/after.bin
bmc 'cat > /sys/bus/i2c/devices/7-0050/eeprom' < /tmp/b.bin; bmc "busctl call $FD ReScan"; waitfor on
[ -z "$FRUFILE" ] || { echo "=== host file"; cmp "$FRUFILE" /tmp/b.bin && echo same; }
echo "=== reboot"; bmc 'sync; echo 1 > /tmp/mark; reboot'; sleep 20; for i in $(seq 60); do bmc 'test ! -e /tmp/mark && obmcutil state' 2>/dev/null | grep -q BMCState.Ready && break; sleep 3; done; sleep 10
bmc 'uptime; hexdump -C /sys/bus/i2c/devices/7-0050/eeprom | head -8; grep Probe '$F; st "after reboot"
bmc 'journalctl -b --no-pager -o short-monotonic -u xyz.openbmc_project.FruDevice -u xyz.openbmc_project.EntityManager | tail -20'
