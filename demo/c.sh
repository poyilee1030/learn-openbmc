. demo/lib.sh
bmc "timeout 30 busctl monitor --json=short --match=\"type='signal',interface='org.freedesktop.DBus.Properties',member='PropertiesChanged',path_namespace='/xyz/openbmc_project/state'\" > /tmp/s.json 2>/tmp/s.err" &
bmc "timeout 25 busctl monitor --match=\"type='signal',member='PropertiesChanged',path='/xyz/openbmc_project/state/chassis0'\" > /tmp/t.txt 2>&1" &
sleep 3; h set; bmc "date +%s.%N; busctl get-property xyz.openbmc_project.Settings /xyz/openbmc_project/control/host0/power_restore_policy xyz.openbmc_project.Control.Power.RestorePolicy PowerRestorePolicy; obmcutil poweron; echo rc \$?"
wait
h signals; bmc "cat /tmp/s.err /tmp/s.json"
h text; bmc "cat /tmp/t.txt"
sleep 40
h patch; bmc "timeout 8 busctl monitor --json=short --match=\"path_namespace='/xyz/openbmc_project/control'\" > /tmp/p.json 2>&1" & sleep 2
curl -sk -u root:0penBmc -X PATCH -H 'Content-Type: application/json' -d '{"PowerRestorePolicy":"AlwaysOn"}' -w '%{http_code}\n' https://127.0.0.1:2443/redfish/v1/Systems/system; wait; bmc cat /tmp/p.json
rf /redfish/v1/Systems/system | jq .PowerRestorePolicy
h bogus; bmc "busctl set-property xyz.openbmc_project.State.Host /xyz/openbmc_project/state/host0 xyz.openbmc_project.State.Host CurrentHostState s xyz.openbmc_project.State.Host.HostState.Running; echo rc \$?; busctl introspect xyz.openbmc_project.State.Host /xyz/openbmc_project/state/host0"
rf /redfish/v1/Systems/system | jq -c '{PowerState,Status}'; ipmitool -C 17 -I lanplus -H 127.0.0.1 -p 2623 -U root -P 0penBmc power status
