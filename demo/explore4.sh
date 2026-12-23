Q=$(realpath $1); IMG=$(realpath $2)
cat > inside4.sh <<'I'
bmc() { sshpass -p 0penBmc ssh -p 2222 -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR -o ConnectTimeout=20 root@127.0.0.1 "$@"; }
rf() { curl -sk -u root:0penBmc -w ' HTTP %{http_code}\n' "https://127.0.0.1:2443$1" | tr -d '\n ' | python3 -c 'import re,sys; t=sys.stdin.read(); print(re.sub(r"@odata[^,]*,","",t)[:420])'; }
C=/redfish/v1/Chassis; S=$C/QEMU_Board/Sensors/temperature_QEMU_Temp
look() { echo "--- $1"; bmc 'cat /sys/bus/i2c/devices/8-004d/hwmon/hwmon*/temp1_input; busctl get-property xyz.openbmc_project.HwmonTempSensor /xyz/openbmc_project/sensors/temperature/QEMU_Temp xyz.openbmc_project.Sensor.Value Value; busctl get-property xyz.openbmc_project.HwmonTempSensor /xyz/openbmc_project/sensors/temperature/QEMU_Temp xyz.openbmc_project.State.Decorator.Availability Available' 2>&1; rf $S; rf $C/QEMU_Board/Sensors; rf $C; }
tools/sensor-path 42; look normal
H=xyz.openbmc_project.hwmontempsensor.service; E=xyz.openbmc_project.EntityManager.service
F=/usr/share/entity-manager/configurations/learn-openbmc/qemu-ast2600-evb.json; C1=/var/configuration/system.json
info() { bmc "grep -E 'Address|Type' $C1 | tr -d '\n'; echo; ls /sys/bus/i2c/devices | grep ^8-; ls -d /sys/bus/i2c/devices/8-*/hwmon/hwmon* 2>/dev/null; busctl get-property xyz.openbmc_project.EntityManager /xyz/openbmc_project/inventory/system/board/QEMU_Board/QEMU_Temp xyz.openbmc_project.Configuration.TMP75 Address; systemctl is-active $E $H; journalctl -b --no-pager -u $E -u $H | grep -E 'entity-manager|hwmontemp' | tail -4 | cut -c1-250" 2>&1; }
again() { bmc "systemctl restart $E; systemctl start $H"; sleep 20; }
clean() { bmc "systemctl stop $E; rm -f $C1; systemctl start $E $H"; sleep 20; }
bmc "cp $F /tmp/keep; cat $C1; ls -la /var/configuration"
bmc "sed -i 's/0x4d/0x4e/' $F; grep Address $F"; again; look "0x4e, only restart"; info
clean; look "0x4e, cache removed"; info; tools/sensor-path 30; echo "exit $?"
bmc "cp /tmp/keep $F"; clean; look "restored"; info
bmc "sed -i 's/\"TMP75\"/\"TMP75\",/' $F; tail -9 $F"; clean; look "extra comma, cache removed"; info
bmc "cp /tmp/keep $F; sed -i 's/TMP75/LM999/' $F"; clean; look "LM999, cache removed"; info
bmc "cp /tmp/keep $F"; again; look "restored, only restart"; info
clean; look "restored, cache removed"; info; tools/sensor-path 30; echo "exit $?"
I
time scripts/boot-bmc.sh -M ast2600-evb -q "$Q" "$IMG" -- bash inside4.sh
