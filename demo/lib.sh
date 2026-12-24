b() { echo "\$ $*"; timeout 90 sshpass -p 0penBmc ssh -F /dev/null -p 2222 -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR -o PubkeyAuthentication=no root@127.0.0.1 "$@" < /dev/null 2>&1; echo "[$?]"; }
D=/sys/bus/i2c/devices
red() { curl -sk -m 60 -u root:0penBmc -o /tmp/r -w '%{http_code} ' https://127.0.0.1:2443/redfish/v1/Chassis/QEMU_Board/Sensors/temperature_QEMU_Temp; grep '"Reading"' /tmp/r; echo; }
