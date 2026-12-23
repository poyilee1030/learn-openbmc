. demo/lib.sh
tools/sensor-path 42
json "$W,$C"
echo "### tree"; bmc "busctl introspect --no-pager $D $P; busctl tree --no-pager xyz.openbmc_project.EntityManager; busctl introspect --no-pager xyz.openbmc_project.EntityManager /xyz/openbmc_project/inventory/system/board/QEMU_Board/QEMU_Temp"
bmc "busctl --json=short call xyz.openbmc_project.EntityManager /xyz/openbmc_project/inventory org.freedesktop.DBus.ObjectManager GetManagedObjects"; rf $S
rf /redfish/v1/Chassis/QEMU_Board; rf /redfish/v1/Systems/system/LogServices; rf /redfish/v1/Systems/system/LogServices/EventLog/Entries
echo "### monitor"; mon 40 & sleep 4; curve 79.5 80 79 78 77.5 90 88 87.5 70; wait
echo "### journal"; bmc "journalctl -b --no-pager -u $H -u $E | tail -40"; bmc "journalctl -b --no-pager | grep -i thresh | tail; systemctl list-units --no-pager | grep -i -E 'log|sel|telemetry|event'"
rf /redfish/v1/Systems/system/LogServices/EventLog/Entries; bmc "busctl tree --no-pager xyz.openbmc_project.Logging"
echo "### restart inside the band"; curve 81 79; bmc "systemctl reset-failed; systemctl restart $H"; sleep 5; alarms
echo "### restart above"; curve 85; bmc "systemctl reset-failed; systemctl restart $H"; sleep 5; alarms
echo "### unbind while asserted"; curve 85; bmc 'echo 8-004d > /sys/bus/i2c/drivers/lm75/unbind'; sleep 5; alarms; tools/sensor-path; bmc 'echo 8-004d > /sys/bus/i2c/drivers/lm75/bind; systemctl reset-failed; systemctl restart '$H; sleep 5; alarms; 
