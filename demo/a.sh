. demo/lib.sh
h help; bmc "busctl --help" ; bmc "mapper; cat /usr/lib/systemd/system/xyz.openbmc_project.ObjectMapper.service; ls /usr/share/dbus-1/system-services/; systemctl cat bmcweb.service"
P="/redfish/v1/Systems/system /redfish/v1/Chassis/chassis /redfish/v1/Managers/bmc /redfish/v1/Managers/bmc/NetworkProtocol /redfish/v1/Managers/bmc/EthernetInterfaces/eth0 /redfish/v1/AccountService /redfish/v1/Systems/system/LogServices/EventLog/Entries /redfish/v1/Chassis/chassis/Sensors /redfish/v1/UpdateService/FirmwareInventory/3f02c098 /redfish/v1"
OUT=m.json
for p in $P; do
  h "PAGE $p"; mon "--json=short xyz.openbmc_project.bmcweb"; rf $p > /dev/null; monstop; cat m.json.err; wc m.json
  jq -r 'select(.type=="method_call") | [.sender,.destination,.path,.interface,.member,(.payload.data|tostring|.[0:200])]|join(" ")' m.json
  case $p in */Chassis/chassis) echo "--- raw"; cut -c1-1200 m.json;; esac
done
h plain; OUT=p.txt; mon xyz.openbmc_project.bmcweb; rf /redfish/v1/Managers/bmc >/dev/null; monstop; head -80 p.txt; tail -40 p.txt
h logging; bmc "busctl tree xyz.openbmc_project.Logging; ls -la /var/log/; busctl call xyz.openbmc_project.Logging /xyz/openbmc_project/logging org.freedesktop.DBus.ObjectManager GetManagedObjects --json=pretty" | cut -c1-400 | head -150
M="busctl call xyz.openbmc_project.ObjectMapper /xyz/openbmc_project/object_mapper xyz.openbmc_project.ObjectMapper"
h sensors; bmc "$M GetSubTreePaths sias /xyz/openbmc_project/sensors 0 0; $M GetSubTreePaths sias /xyz/openbmc_project/inventory 0 3 xyz.openbmc_project.Inventory.Item.Board xyz.openbmc_project.Inventory.Item.Chassis xyz.openbmc_project.Inventory.Item.Board.Motherboard; $M GetObject sas /xyz/openbmc_project/state/host0 0; busctl tree xyz.openbmc_project.ObjectMapper | grep -n sensor"
h ipmi; ipmitool -C 17 -I lanplus -H 127.0.0.1 -p 2623 -U root -P 0penBmc sel list; ipmitool -C 17 -I lanplus -H 127.0.0.1 -p 2623 -U root -P 0penBmc sdr list | awk -F'|' '$3!~/disabled/'
h tree; bmc "busctl tree xyz.openbmc_project.State.BMC; busctl introspect xyz.openbmc_project.State.BMC /xyz/openbmc_project/state/bmc0; busctl get-property xyz.openbmc_project.State.BMC /xyz/openbmc_project/state/bmc0 xyz.openbmc_project.State.BMC LastRebootTime"
h mapperstop; bmc "systemctl show xyz.openbmc_project.ObjectMapper -p ActiveState,NRestarts,ExecMainPID; systemctl stop xyz.openbmc_project.ObjectMapper; sleep 3; systemctl show xyz.openbmc_project.ObjectMapper -p ActiveState,NRestarts,ExecMainPID; date"
for i in 1 2 3; do rf /redfish/v1/Chassis/chassis | jq -c '[.PowerState,.error.code]'; bmc "systemctl show xyz.openbmc_project.ObjectMapper -p ActiveState,ExecMainPID"; done; bmc "journalctl -n 20 --no-pager -u xyz.openbmc_project.ObjectMapper; journalctl -b --no-pager | grep -i mapper | tail"
