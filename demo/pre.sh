. demo/lib.sh
bmc "cat > $F; systemctl stop $E; rm -f $C1; systemctl reset-failed; systemctl start $E $H; grep Probe $F" < meta-learn/recipes-phosphor/configuration/entity-manager/qemu-ast2600-evb.json
sleep 10
if [ "$1" = default ]; then time tools/sensor-path 42 25; bmc 'busctl tree --list xyz.openbmc_project.FruDevice; for p in 4_29 5_29; do busctl introspect xyz.openbmc_project.FruDevice /xyz/openbmc_project/FruDevice/$p | tail -5; done; ls /sys/bus/i2c/devices; i2cdetect -y 4; which base64 ipmitool; journalctl -b -o cat -u xyz.openbmc_project.EntityManager'; rf /redfish/v1/Chassis/QEMU_Board; bmc "busctl introspect xyz.openbmc_project.EntityManager /xyz/openbmc_project/inventory/system/board/QEMU_Board"; bmc 'cat /var/configuration/system.json'; exit; fi
scripts/accept-step10.sh -x
