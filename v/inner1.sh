echo '@@BLOCK 2'
tools/sensor-path 42 25 61.5
echo "@@EXIT $?"
echo '@@BLOCK 3'
bmc() {
  sshpass -p 0penBmc ssh -n -p 2222 -o StrictHostKeyChecking=no \
    -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR root@127.0.0.1 "$@"
}
EM=xyz.openbmc_project.EntityManager
BOARD=/xyz/openbmc_project/inventory/system/board/QEMU_Board
bmc busctl tree --list $EM | grep board
bmc busctl introspect $EM $BOARD/QEMU_Temp \
  xyz.openbmc_project.Configuration.TMP75
HWMON=xyz.openbmc_project.HwmonTempSensor
SENSOR=/xyz/openbmc_project/sensors/temperature/QEMU_Temp
bmc busctl get-property $HWMON $SENSOR \
  xyz.openbmc_project.Association.Definitions Associations
echo "@@EXIT $?"
echo '@@BLOCK 4'
bmc 'dmesg | grep 8-004d; cat /sys/bus/i2c/devices/8-004d/name'
bmc ls /sys/bus/i2c/devices/8-004d/hwmon/hwmon0
tools/sensor-path 42.3 -10.3
echo "@@EXIT $?"
echo '@@BLOCK 5'
echo "$BMC_QMP"
nc -N -U "$BMC_QMP" << 'END' | grep -oE '"version".{60}|"name": "[^"]*", "type": "child<tmp105>"|"return": [0-9]+'
{"execute": "qmp_capabilities"}
{"execute": "qom-list", "arguments": {"path": "/machine/unattached"}}
END
echo "@@EXIT $?"
echo '@@BLOCK 6'
for t in 30 40 50 60 70 31 41 51 61 71; do
  tools/sensor-path $t | awk '/秒/ { printf "%s %s  ", $1, $4 } END { print "" }'
done
echo "@@EXIT $?"
echo '@@BLOCK 7'
rf() { curl -sk -u root:0penBmc "https://127.0.0.1:2443$1"; }
S=/redfish/v1/Chassis/QEMU_Board/Sensors/temperature_QEMU_Temp
bmc 'echo 8-004d > /sys/bus/i2c/drivers/lm75/unbind'
sleep 5
tools/sensor-path
rf $S | grep -A 3 -E '"Reading"|"Status"'
echo "@@EXIT $?"
echo '@@BLOCK 8'
bmc 'echo 8-004d > /sys/bus/i2c/drivers/lm75/bind'
bmc systemctl restart xyz.openbmc_project.hwmontempsensor.service
sleep 10
tools/sensor-path
echo "@@EXIT $?"
echo '@@BLOCK 9'
bmc systemctl list-jobs --no-pager
bmc obmcutil state | head -n 1
bmc ls -l '/usr/lib/systemd/system/mapper-wait@*' /usr/share/phosphor-led-manager
echo "@@EXIT $?"
echo '@@BLOCK trap'
bmc 'sed -i s/0x4d/0x4e/ /usr/share/entity-manager/configurations/learn-openbmc/qemu-ast2600-evb.json
systemctl stop xyz.openbmc_project.EntityManager
rm /var/configuration/system.json
systemctl start xyz.openbmc_project.EntityManager xyz.openbmc_project.hwmontempsensor'
sleep 20
bmc journalctl -b --no-pager -o cat -u xyz.openbmc_project.hwmontempsensor | tail -2
rf $S | grep -m1 code
echo "@@EXIT $?"
