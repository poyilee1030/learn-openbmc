bmc() { sshpass -p 0penBmc ssh -p 2222 -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR -o ConnectTimeout=20 root@127.0.0.1 "$@"; }
rf() { curl -sk -u root:0penBmc -w '\nHTTP %{http_code}\n' "https://127.0.0.1:2443$1"; }
S=/redfish/v1/Chassis/QEMU_Board/Sensors/temperature_QEMU_Temp
H=xyz.openbmc_project.hwmontempsensor.service; E=xyz.openbmc_project.EntityManager.service
F=/usr/share/entity-manager/configurations/learn-openbmc/qemu-ast2600-evb.json; C1=/var/configuration/system.json
P=/xyz/openbmc_project/sensors/temperature/QEMU_Temp; D=xyz.openbmc_project.HwmonTempSensor
json() { # json <thresholds...> : write the board file
  printf '{"Exposes":[{"Address":"0x4d","Bus":8,"Name":"QEMU Temp","Thresholds":[%s],"Type":"TMP75"}],"Name":"QEMU Board","Probe":"TRUE","Type":"Board"}' "$1" | bmc "cat > $F; systemctl stop $E; rm -f $C1; systemctl reset-failed; systemctl start $E $H"
  for i in $(seq 40); do bmc "busctl get-property $D $P xyz.openbmc_project.Sensor.Value Value" >/dev/null 2>&1 && break; sleep 1; done; sleep 2; }
W='{"Direction":"greater than","Hysteresis":2,"Name":"upper non critical","Severity":0,"Value":80}'
C='{"Direction":"greater than","Hysteresis":2,"Name":"upper critical","Severity":1,"Value":90}'
alarms() { for l in Warning Critical; do for d in High Low; do printf '%s ' "$l$d $(bmc "busctl get-property $D $P xyz.openbmc_project.Sensor.Threshold.$l ${l}$d; busctl get-property $D $P xyz.openbmc_project.Sensor.Threshold.$l ${l}Alarm$d" 2>&1 | tr '\n' ' ')"; done; done; echo; rf $S | python3 -c 'import sys,json; t=sys.stdin.read().rsplit("\nHTTP",1); d=json.loads(t[0]); print("Redfish", t[1].strip(), d.get("Reading"), d.get("Status"), json.dumps(d.get("Thresholds")))'; }
curve() { for t in "$@"; do tools/sensor-path $t >/dev/null; sleep 0.8; echo "== $t"; alarms; done; }
mon() { bmc "busctl --json=short monitor --match \"type='signal',path='$P'\" & p=\$!; sleep $1; kill \$p"; }
