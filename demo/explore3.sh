Q=$(realpath $1); IMG=$(realpath $2)
cat > inside3.sh <<'I'
bmc() { sshpass -p 0penBmc ssh -p 2222 -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR -o ConnectTimeout=20 root@127.0.0.1 "$@"; }
rf() { curl -sk -u root:0penBmc -w ' HTTP %{http_code}\n' "https://127.0.0.1:2443$1" | tr -d '\n ' | cut -c1-900; echo; }
C=/redfish/v1/Chassis; S=$C/QEMU_Board/Sensors/temperature_QEMU_Temp
look() { echo "--- $1"; bmc 'cat /sys/bus/i2c/devices/8-004d/hwmon/hwmon*/temp1_input; busctl get-property xyz.openbmc_project.HwmonTempSensor /xyz/openbmc_project/sensors/temperature/QEMU_Temp xyz.openbmc_project.Sensor.Value Value; busctl get-property xyz.openbmc_project.HwmonTempSensor /xyz/openbmc_project/sensors/temperature/QEMU_Temp xyz.openbmc_project.State.Decorator.Availability Available' 2>&1; rf $S; rf $C/QEMU_Board/Sensors; rf $C; }
tools/sensor-path 42; look normal
bmc 'systemctl list-jobs --no-pager; systemctl --failed --no-pager; find /usr/share/entity-manager/configurations/learn-openbmc /usr/share/phosphor-led-manager; ls -la /usr/lib/systemd/system/mapper-wait*; busctl get-property io.github.poyilee1030.BootCounter /io/github/poyilee1030/boot_counter io.github.poyilee1030.BootCounter Count; busctl get-property xyz.openbmc_project.State.Chassis0 /xyz/openbmc_project/state/chassis0 xyz.openbmc_project.State.Chassis CurrentPowerState'
H=xyz.openbmc_project.hwmontempsensor.service
bmc systemctl stop $H; look "hwmontempsensor stopped"; bmc systemctl start $H; sleep 5; look "started again"
bmc 'echo 8-004d > /sys/bus/i2c/drivers/lm75/unbind'; sleep 3; look "driver unbound"; tools/sensor-path; echo "exit $?"; bmc "journalctl -b -u $H --no-pager | tail -5"
bmc 'echo 8-004d > /sys/bus/i2c/drivers/lm75/bind'; sleep 8; look "driver bound again"; bmc "journalctl -b -u $H --no-pager | tail -5"
bmc systemctl restart $H; sleep 5; look "after restarting hwmontempsensor"
E=xyz.openbmc_project.EntityManager.service
bmc systemctl stop $E; sleep 5; look "EntityManager stopped"; bmc systemctl start $E; sleep 15; look "EntityManager started"
F=/usr/share/entity-manager/configurations/learn-openbmc/qemu-ast2600-evb.json
bmc "cp $F /tmp/keep; sed -i 's/0x4d/0x4e/' $F; systemctl restart $E"; sleep 15; look "wrong address"; bmc "journalctl -b --no-pager -u $E -u $H | tail -8; ls /sys/bus/i2c/devices | grep ^8-"
bmc "cp /tmp/keep $F; sed -i 's/\"TMP75\"/\"TMP75\",/' $F; systemctl restart $E"; sleep 15; look "extra comma"; bmc "journalctl -b --no-pager -u $E | tail -8"
bmc "cp /tmp/keep $F; sed -i 's/TMP75/LM999/' $F; systemctl restart $E"; sleep 15; look "unknown type"; bmc "journalctl -b --no-pager -u $E -u $H | tail -8"
bmc "cp /tmp/keep $F; systemctl restart $E"; sleep 15; look "restored"
bmc 'busctl --user 2>/dev/null; timeout 1 true; cat /var/configuration/system.json | head -c 600; cat /sys/bus/i2c/devices/8-004d/hwmon/hwmon*/update_interval; dmesg | grep lm75'
tools/sensor-path 30 & sleep 0; bmc "busctl --json=short monitor --match=\"type='signal',member='PropertiesChanged',path='/xyz/openbmc_project/sensors/temperature/QEMU_Temp'\" & sleep 4; kill %1" | cut -c1-500
I
time scripts/boot-bmc.sh -M ast2600-evb -q "$Q" "$IMG" -- bash inside3.sh
for i in 1 2 3 4; do scripts/boot-bmc.sh -M ast2600-evb -q "$Q" "$IMG" | grep -E 'login|Ready|multi'; done
