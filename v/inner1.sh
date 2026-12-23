echo '@@BLOCK 2'
bmc() {
  sshpass -p 0penBmc ssh -n -p 2222 -o StrictHostKeyChecking=no \
    -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR root@127.0.0.1 "$@"
}
rf() { curl -sk -u root:0penBmc "https://127.0.0.1:2443$1"; }
EM=xyz.openbmc_project.EntityManager
BOARD=/xyz/openbmc_project/inventory/system/board/QEMU_Board
bmc busctl introspect $EM $BOARD/QEMU_Temp \
  xyz.openbmc_project.Configuration.TMP75.Thresholds0 | grep property
HWMON=xyz.openbmc_project.HwmonTempSensor
SENSOR=/xyz/openbmc_project/sensors/temperature/QEMU_Temp
bmc busctl introspect $HWMON $SENSOR | grep -E 'Warning|Critical'
S=/redfish/v1/Chassis/QEMU_Board/Sensors/temperature_QEMU_Temp
rf $S | grep -A 12 '"Thresholds"'
echo "@@EXIT $?"
echo '@@BLOCK 3'
tools/alarm-trace 79.5 80 79 78 77.5 90 88 87.5 89.5 70 95 70
echo "@@EXIT $?"
echo '@@BLOCK 4'
bmc busctl --json=short monitor \
  --match "\"type='signal',path='$SENSOR'\"" > /tmp/signals &
sleep 5
tools/sensor-path 85 > /dev/null; sleep 1
tools/sensor-path 84 > /dev/null; sleep 1
tools/sensor-path 70 > /dev/null; sleep 1
bmc killall busctl
sed -E 's/.*"member":"([A-Za-z]*)".*"data":(\[.*\])\}\}/\1 \2/; s/xyz.openbmc_project/…/g; s/0{10,}//g' /tmp/signals
echo "@@EXIT $?"
echo '@@BLOCK 5'
bmc 'journalctl -b -o cat -u xyz.openbmc_project.hwmontempsensor' \
  | grep 'high threshold' | sort | uniq -c
rf /redfish/v1/Systems/system/LogServices/EventLog/Entries | grep count
echo "@@EXIT $?"
echo '@@BLOCK 6'
for t in 85 95 70; do
  tools/sensor-path $t > /dev/null
  echo "$t 度：" $(rf $S | grep -A 3 '"Status"')
done
echo "整塊板子：" $(rf /redfish/v1/Chassis/QEMU_Board | grep -A 2 '"Status"')
echo "@@EXIT $?"
echo '@@BLOCK 7'
tools/sensor-path 85 > /dev/null
bmc 'echo 8-004d > /sys/bus/i2c/drivers/lm75/unbind'
sleep 5
rf $S | grep -A 3 -E '"Reading":|"Status"' | head -n 8
bmc 'echo 8-004d > /sys/bus/i2c/drivers/lm75/bind
  systemctl reset-failed
  systemctl restart xyz.openbmc_project.hwmontempsensor'
sleep 10
echo "@@EXIT $?"
echo '@@BLOCK 8'
printf '%s\n' 79.5 80 78 77.5 95 70 | build/threshold-replay \
  "Severity=0,Direction=greater than,Value=80,Hysteresis=2" \
  "Severity=1,Direction=greater than,Value=90,Hysteresis=2"
echo "@@EXIT $?"
echo '@@BLOCK 9'
curve=$(for i in $(seq 60); do echo $((RANDOM % 22 + 74)).$((RANDOM % 10)); done)
tools/alarm-trace $curve | tail -n 2
echo "@@EXIT $?"
echo '@@BLOCK 10'
FILE=/usr/share/entity-manager/configurations/learn-openbmc/qemu-ast2600-evb.json
bmc "cp $FILE /tmp/original.json"
configure() {
  bmc "sed '$1' /tmp/original.json > $FILE
    systemctl stop xyz.openbmc_project.EntityManager
    rm -f /var/configuration/system.json
    systemctl reset-failed
    systemctl start xyz.openbmc_project.EntityManager xyz.openbmc_project.hwmontempsensor"
  sleep 25
}
configure '/Hysteresis/d'
tools/alarm-trace 80 79.5 78 77.5 77
tools/alarm-trace -d 2.55 80 79.5 78 77.5 77 | tail -n 2
echo "@@EXIT $?"
echo '@@BLOCK 11'
configure 's/"Severity": 1/"Severity": 0/'
bmc 'systemctl show xyz.openbmc_project.hwmontempsensor -p NRestarts
  journalctl -b -o cat -u xyz.openbmc_project.hwmontempsensor | grep -A 1 "terminate called" | tail -n 2'
rf $S | grep '"Message"'
echo "@@EXIT $?"
echo '@@BLOCK 12'
configure ''
tools/alarm-trace 70 95:0.1 70
tools/alarm-trace 70 95:1 70
echo "@@EXIT $?"
echo '@@BLOCK 13'
alarm() {
  bmc busctl get-property $HWMON $SENSOR \
    xyz.openbmc_project.Sensor.Threshold.Warning WarningAlarmHigh
}
tools/alarm-trace 85 79 | grep Alarm | tail -n 1
alarm
bmc 'systemctl reset-failed; systemctl restart xyz.openbmc_project.hwmontempsensor'
sleep 10
alarm
rf $S | grep -m 2 -E '"Reading": [0-9]*\.|"Health"'
echo "@@EXIT $?"
