. demo/lib.sh
I="ipmitool -C 17 -I lanplus -H 127.0.0.1 -p 2623 -U root -P 0penBmc"
S=xyz.openbmc_project.State
h patch; OUT=p.json; mon "--json=short xyz.openbmc_project.bmcweb xyz.openbmc_project.Settings"; curl -sk -u root:0penBmc -X PATCH -H 'Content-Type: application/json' -d '{"PowerRestorePolicy":"AlwaysOn"}' -w '%{http_code}\n' https://127.0.0.1:2443/redfish/v1/Systems/system; monstop; cat p.json p.json.err
rf /redfish/v1/Systems/system | jq .PowerRestorePolicy
h setprop; OUT=q.txt; mon "xyz.openbmc_project.State.Chassis"; bmc "busctl set-property $S.Chassis /xyz/openbmc_project/state/chassis0 $S.Chassis CurrentPowerState s $S.Chassis.PowerState.On"; monstop; cat q.txt
bmc "busctl set-property $S.Host /xyz/openbmc_project/state/host0 $S.Host CurrentHostState s $S.Host.HostState.Running"
sleep 2; rf /redfish/v1/Systems/system | jq -c '{PowerState,Status}'; rf /redfish/v1/Chassis/chassis | jq -c '{PowerState,Status}'; $I power status; tools/bmc-status; echo rc $?; bmc obmcutil state
sleep 45; tools/bmc-status; echo rc $?
bmc "busctl set-property $S.Host /xyz/openbmc_project/state/host0 $S.Host CurrentHostState s $S.Host.HostState.Off;busctl set-property $S.Chassis /xyz/openbmc_project/state/chassis0 $S.Chassis CurrentPowerState s $S.Chassis.PowerState.Off"
h poweron; OUT=s.json; mon "--json=short --match=\"type='signal',member='PropertiesChanged',path_namespace='/xyz/openbmc_project/state'\""; bmc obmcutil poweron; sleep 30; monstop; cat s.json.err s.json
h text; OUT=t.txt; mon "--match=\"type='signal',member='PropertiesChanged',path='/xyz/openbmc_project/state/chassis0'\""; sleep 25; monstop; cat t.txt | head -60
