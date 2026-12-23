echo '@@BLOCK 2'
bmc() {
  sshpass -p 0penBmc ssh -p 2222 -o StrictHostKeyChecking=no \
    -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR root@127.0.0.1 "$@"
}
bmc busctl tree xyz.openbmc_project.State.BMC
bmc busctl introspect xyz.openbmc_project.State.BMC \
  /xyz/openbmc_project/state/bmc0 xyz.openbmc_project.State.BMC
echo "@@EXIT $?"
echo '@@BLOCK 3'
bmc busctl get-property xyz.openbmc_project.State.BMC \
  /xyz/openbmc_project/state/bmc0 xyz.openbmc_project.State.BMC LastRebootTime
curl -sk -u root:0penBmc https://127.0.0.1:2443/redfish/v1/Managers/bmc | jq .LastResetTime
echo "@@EXIT $?"
echo '@@BLOCK 4'
ms=$(bmc busctl get-property xyz.openbmc_project.State.BMC \
  /xyz/openbmc_project/state/bmc0 xyz.openbmc_project.State.BMC LastRebootTime | cut -d' ' -f2)
date -u -d "@$((ms / 1000))" +%FT%T%:z
echo "@@EXIT $?"
echo '@@BLOCK 5'
tools/redfish-trace; echo "結束碼 $?"
echo "@@EXIT $?"
echo '@@BLOCK 6'
tools/redfish-trace -v | grep -A 4 Systems.PowerRestorePolicy
echo "@@EXIT $?"
echo '@@BLOCK 7'
tools/redfish-trace /redfish/v1/Systems/system | tail -n +2 |
  awk '{print $1, $2}' | sort | uniq -c | sort -rn
echo "@@EXIT $?"
echo '@@BLOCK 8'
bmc mapper get-service /xyz/openbmc_project/state/host0
bmc busctl --json=short call xyz.openbmc_project.ObjectMapper \
  /xyz/openbmc_project/object_mapper xyz.openbmc_project.ObjectMapper \
  GetSubTreePaths sias /xyz/openbmc_project/sensors 0 0 | jq -r '.data[0][]'
echo "@@EXIT $?"
echo '@@BLOCK 9'
tools/redfish-trace /redfish/v1/Systems/system/LogServices/EventLog/Entries
bmc "busctl tree --list xyz.openbmc_project.Logging | grep entry/; ls /var/log"
ipmitool -I lanplus -C 17 -H 127.0.0.1 -p 2623 -U root -P 0penBmc sel list
echo "@@EXIT $?"
echo '@@BLOCK 10'
tools/redfish-trace /redfish/v1/Chassis/chassis/Sensors
echo "@@EXIT $?"
echo '@@BLOCK 11'
bmc "busctl --json=short monitor --match=\"type='signal',path='/xyz/openbmc_project/state/chassis0'\" &
  sleep 3; obmcutil chassison > /dev/null; sleep 20; kill %1" |
  jq -c '[(."timestamp-realtime" / 1e6 | floor | strftime("%T")), (.payload.data[1] | map_values(.data))]' | cut -c1-140
echo "@@EXIT $?"
echo '@@BLOCK 12'
bmc systemctl stop xyz.openbmc_project.State.Host@0.service
tools/redfish-trace
curl -sk -u root:0penBmc -w '\n狀態碼 %{http_code}\n' https://127.0.0.1:2443/redfish/v1/Systems/system |
  grep -E 'PowerState|"State"|狀態碼'
bmc systemctl start xyz.openbmc_project.State.Host@0.service
echo "@@EXIT $?"
echo '@@BLOCK 13'
bmc systemctl stop xyz.openbmc_project.Settings.service
curl -sk -u root:0penBmc -o /dev/null -w '狀態碼 %{http_code}\n' https://127.0.0.1:2443/redfish/v1/Systems/system
bmc "journalctl -u bmcweb -o cat | grep 'DBUS response error' | tail -n 1"
bmc systemctl start xyz.openbmc_project.Settings.service
echo "@@EXIT $?"
echo '@@BLOCK 14'
S=xyz.openbmc_project.State
bmc busctl set-property $S.Host /xyz/openbmc_project/state/host0 \
  $S.Host CurrentHostState s $S.Host.HostState.Running
bmc busctl set-property $S.Chassis /xyz/openbmc_project/state/chassis0 \
  $S.Chassis CurrentPowerState s $S.Chassis.PowerState.On
tools/bmc-status
echo "@@EXIT $?"
echo '@@BLOCK 15'
exit
