B="sshpass -p 0penBmc ssh -p 2222 -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR root@127.0.0.1"
bmc() { echo "--- $*"; $B "cd /sys/bus/i2c/devices; $*" < /dev/null 2>&1; echo "(exit $?)"; }
rf() { curl -sk -u root:0penBmc https://127.0.0.1:2443/redfish/v1/Chassis/QEMU_Board/Sensors/temperature_QEMU_Temp | grep -E 'Reading"|Health"|State"|MessageId|code'; }
ready() { sleep 20; until $B obmcutil state < /dev/null 2> /dev/null | grep -q BMCState.Ready; do sleep 4; done; }
