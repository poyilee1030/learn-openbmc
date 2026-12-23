. demo/lib.sh
h list; bmc "busctl list --no-pager --acquired | cut -c1-150"
h os; bmc "cat /etc/os-release; busctl --version | head -1; which python3 jq mapper busctl dbus-monitor; ps w | grep -i dbus | head"
P="/redfish/v1/Systems/system /redfish/v1/Chassis/chassis /redfish/v1/Managers/bmc /redfish/v1/Managers/bmc/NetworkProtocol /redfish/v1/Managers/bmc/EthernetInterfaces /redfish/v1/Managers/bmc/EthernetInterfaces/eth0 /redfish/v1/AccountService /redfish/v1/Systems/system/LogServices/EventLog/Entries /redfish/v1/Chassis/chassis/Sensors /redfish/v1/UpdateService/FirmwareInventory /redfish/v1"
for p in $P; do
  h "PAGE $p"
  bmc "timeout 5 busctl monitor --json=short > /tmp/m.json 2>/tmp/m.err" & sleep 1.5
  rf $p | jq -c . ; wait
  bmc "cat /tmp/m.err; wc -c /tmp/m.json; cat /tmp/m.json" > m.json
  head -2 m.json
  echo "--- calls"
  U=$(bmc "busctl call org.freedesktop.DBus /org/freedesktop/DBus org.freedesktop.DBus GetNameOwner s xyz.openbmc_project.bmcweb" | cut -d'"' -f2)
  tail -n +3 m.json | jq -r --arg u "$U" 'select(.type=="method_call" and .sender==$u) | [.destination,.path,.interface,.member,(.payload.data|tostring|.[0:200])]|join(" ")'
done
h sample; tail -n +3 m.json | head -5
h logging; bmc "busctl tree xyz.openbmc_project.Logging; ls -la /var/log/; busctl call xyz.openbmc_project.Logging /xyz/openbmc_project/logging org.freedesktop.DBus.ObjectManager GetManagedObjects --json=pretty | head -150"
h sensors; bmc "busctl call xyz.openbmc_project.ObjectMapper /xyz/openbmc_project/object_mapper xyz.openbmc_project.ObjectMapper GetSubTreePaths sias /xyz/openbmc_project/sensors 0 0; busctl call xyz.openbmc_project.ObjectMapper /xyz/openbmc_project/object_mapper xyz.openbmc_project.ObjectMapper GetSubTreePaths sias /xyz/openbmc_project/inventory 0 3 xyz.openbmc_project.Inventory.Item.Board xyz.openbmc_project.Inventory.Item.Chassis xyz.openbmc_project.Inventory.Item.Board.Motherboard"
h ipmi; ipmitool -C 17 -I lanplus -H 127.0.0.1 -p 2623 -U root -P 0penBmc sel list; ipmitool -C 17 -I lanplus -H 127.0.0.1 -p 2623 -U root -P 0penBmc sdr list | awk -F'|' '$3!~/disabled/'
h roadmap; bmc "busctl tree xyz.openbmc_project.State.BMC; busctl introspect xyz.openbmc_project.State.BMC /xyz/openbmc_project/state/bmc0; busctl get-property xyz.openbmc_project.State.BMC /xyz/openbmc_project/state/bmc0 xyz.openbmc_project.State.BMC LastRebootTime; mapper get-service /xyz/openbmc_project/state/bmc0; mapper --help"
