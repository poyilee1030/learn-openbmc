Q=$1; cp "$2" run.mtd
bmc() { sshpass -p 0penBmc ssh -p 2222 -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR -o ConnectTimeout=20 root@127.0.0.1 "$@"; }
rf() { curl -sk --max-time 60 -u root:0penBmc "https://127.0.0.1:2443$1"; }
qmp() { { echo '{"execute":"qmp_capabilities"}'; sleep 0.3; echo "$1"; sleep 0.5; } | socat -t 2 - UNIX-CONNECT:qmp.sock | tail -n +3; }
S=$SECONDS; t() { echo "@@@ [$((SECONDS - S)) s] $*"; }
$Q --version | head -1; grep -m1 'model name' /proc/cpuinfo
$Q -M ast2600-evb -display none -monitor none -serial file:console.log -qmp unix:qmp.sock,server=on,wait=off \
  -drive file=run.mtd,format=raw,if=mtd -net nic \
  -net user,hostfwd=:127.0.0.1:2222-:22,hostfwd=:127.0.0.1:2443-:443,hostname=qemu &
until grep -aq "login:" console.log || [ $((SECONDS - S)) -gt 300 ]; do sleep 1; done; t login
sleep 60
bmc 'obmcutil state; systemctl list-jobs --no-pager; systemctl --failed --no-pager; systemctl show multi-user.target -p ActiveState,SubState; systemctl status xyz.openbmc_project.LED.GroupManager.service --no-pager; ls -la /usr/share/phosphor-led-manager /etc/phosphor-led-manager; busctl list | grep -i led; ls /sys/class/leds'
t "wait for one start timeout"; sleep 60
bmc 'journalctl -b --no-pager -u xyz.openbmc_project.LED.GroupManager.service | tail -20; systemctl show xyz.openbmc_project.LED.GroupManager.service -p TimeoutStartUSec,NRestarts,RestartUSec; systemctl list-jobs --no-pager'
t "give it a config"
bmc 'mkdir -p /etc/phosphor-led-manager; cat > /etc/phosphor-led-manager/led-group-config.json; systemctl restart xyz.openbmc_project.LED.GroupManager.service; for i in 1 2 3 4 5 6 7 8 9 10 11 12; do sleep 5; obmcutil state | grep BMCState; done; systemctl list-jobs --no-pager; systemctl --failed --no-pager; busctl tree xyz.openbmc_project.LED.GroupManager; systemctl status obmc-led-group-start@bmc_booted.service --no-pager' <<'J'
{"leds": [{"group": "bmc_booted", "members": []}, {"group": "power_on", "members": []}]}
J
t "sensor before config"
bmc 'dmesg | grep -i -E "lm75|i2c"; cat /sys/bus/i2c/devices/8-004d/name; ls /sys/bus/i2c/devices/8-004d/ /sys/bus/i2c/devices/8-004d/hwmon/*; readlink /sys/bus/i2c/devices/8-004d/driver; cat /sys/bus/i2c/devices/8-004d/hwmon/*/temp1_input; ls /usr/share/entity-manager/configurations | head -5; ls /usr/share/entity-manager/configurations | wc -l; systemctl list-units --no-pager | grep -i sensor; busctl tree xyz.openbmc_project.HwmonTempSensor; busctl tree xyz.openbmc_project.EntityManager'
rf /redfish/v1/Chassis
bmc 'mkdir -p /etc/entity-manager/configurations; cat > /etc/entity-manager/configurations/qemu.json; systemctl restart xyz.openbmc_project.EntityManager.service' <<'J'
{"Exposes":[{"Address":"0x4d","Bus":8,"Name":"QEMU Temp","Type":"TMP75"}],"Name":"QEMU Board","Probe":"TRUE","Type":"Board"}
J
for i in $(seq 40); do sleep 1; bmc busctl get-property xyz.openbmc_project.HwmonTempSensor /xyz/openbmc_project/sensors/temperature/QEMU_Temp xyz.openbmc_project.Sensor.Value Value 2>/dev/null && break; done; t "on D-Bus after $i tries"
bmc 'busctl introspect xyz.openbmc_project.HwmonTempSensor /xyz/openbmc_project/sensors/temperature/QEMU_Temp; busctl tree xyz.openbmc_project.EntityManager; busctl introspect xyz.openbmc_project.EntityManager /xyz/openbmc_project/inventory/system/board/QEMU_Board; busctl introspect xyz.openbmc_project.EntityManager /xyz/openbmc_project/inventory/system/board/QEMU_Board/QEMU_Temp; ls /var/configuration; cat /sys/bus/i2c/devices/8-004d/name'
for p in /redfish/v1/Chassis /redfish/v1/Chassis/QEMU_Board /redfish/v1/Chassis/QEMU_Board/Sensors /redfish/v1/Chassis/QEMU_Board/Sensors/temperature_QEMU_Temp; do echo "== $p"; rf $p | jq .; done
t "qom"
qmp '{"execute":"qom-list","arguments":{"path":"/machine/unattached"}}' | grep -o '"name": "[^"]*", "type": "child<tmp105>"'
P=$(qmp '{"execute":"qom-list","arguments":{"path":"/machine/unattached"}}' | grep -o '"name": "[^"]*", "type": "child<tmp105>"' | cut -d'"' -f4 | head -1); echo "path $P"
qmp "{\"execute\":\"qom-list\",\"arguments\":{\"path\":\"/machine/unattached/$P\"}}"
for v in 42000 42300 25000 61500 -10300 -5000 0 127900 85100; do
  qmp "{\"execute\":\"qom-set\",\"arguments\":{\"path\":\"/machine/unattached/$P\",\"property\":\"temperature\",\"value\":$v}}"; sleep 3
  echo "== $v: qom $(qmp "{\"execute\":\"qom-get\",\"arguments\":{\"path\":\"/machine/unattached/$P\",\"property\":\"temperature\"}}" | tr -d '\r\n') sysfs $(bmc cat /sys/bus/i2c/devices/8-004d/hwmon/hwmon*/temp1_input) dbus $(bmc busctl get-property xyz.openbmc_project.HwmonTempSensor /xyz/openbmc_project/sensors/temperature/QEMU_Temp xyz.openbmc_project.Sensor.Value Value) redfish $(rf /redfish/v1/Chassis/QEMU_Board/Sensors/temperature_QEMU_Temp | jq -c .Reading)"
done
qmp "{\"execute\":\"qom-set\",\"arguments\":{\"path\":\"/machine/unattached/$P\",\"property\":\"temperature\",\"value\":128000}}"
t "delete then new_device tmp75 instead"
bmc 'time cat /sys/bus/i2c/devices/8-004d/hwmon/hwmon*/temp1_input; time busctl get-property xyz.openbmc_project.HwmonTempSensor /xyz/openbmc_project/sensors/temperature/QEMU_Temp xyz.openbmc_project.Sensor.Value Value; nproc; free; uptime'
time rf /redfish/v1/Chassis/QEMU_Board/Sensors/temperature_QEMU_Temp > /dev/null
curl -sk -o i.html -w 'web UI HTTP %{http_code} %{content_type}\n' https://127.0.0.1:2443/
t "reboot with the led config kept"
bmc reboot; sleep 5; R=$SECONDS; : > console.log
until bmc obmcutil state 2>/dev/null | grep -q BMCState.Ready || [ $((SECONDS - R)) -gt 250 ]; do sleep 2; done; t "ready after $((SECONDS-R))"
bmc 'obmcutil state; systemctl list-jobs --no-pager; systemctl --failed --no-pager; systemctl show multi-user.target -p ActiveEnterTimestampMonotonic; busctl get-property xyz.openbmc_project.HwmonTempSensor /xyz/openbmc_project/sensors/temperature/QEMU_Temp xyz.openbmc_project.Sensor.Value Value; journalctl -b --no-pager -p err | tail -30'
