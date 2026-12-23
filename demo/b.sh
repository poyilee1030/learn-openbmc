. demo/lib.sh
q() { for p in $1; do printf '%s ' $p; curl -sk -m 60 -u root:0penBmc -o b.json -w '%{http_code} %{time_total}\n' "https://127.0.0.1:2443$p"; jq -c "$2" b.json; done; }
try() { # unit pages jq
  h "STOP $1"; q "$2" "$3"
  bmc "systemctl stop $1; sleep 2; systemctl is-active $1"
  echo "- stopped"; q "$2" "$3"; jq -c '.error // .["@Message.ExtendedInfo"] // empty' b.json
  bmc "journalctl -u bmcweb -n 5 --no-pager | tail -5; systemctl is-active $1; systemctl start $1; sleep 5; systemctl is-active $1"
  echo "- started"; q "$2" "$3"
}
bmc "systemctl list-units --no-pager --type=service | cut -c1-140; ls /usr/share/dbus-1/system-services/"
S=/redfish/v1/Systems/system C=/redfish/v1/Chassis/chassis M=/redfish/v1/Managers/bmc A=/redfish/v1/AccountService E=$M/EthernetInterfaces/eth0
SEL='{PowerState,Status,PowerRestorePolicy,LastResetTime,HostName,MinPasswordLength,MACAddress,err:.error.code}'
try xyz.openbmc_project.State.Host@0.service "$S $C" "$SEL"
try xyz.openbmc_project.State.Chassis@0.service "$S $C" "$SEL"
try xyz.openbmc_project.State.BMC.service "$M" "$SEL"
try xyz.openbmc_project.User.Manager.service "$A" "$SEL"
try xyz.openbmc_project.Settings.service "$S" "$SEL"
try xyz.openbmc_project.Network.service "$E $M/NetworkProtocol" "$SEL"
try xyz.openbmc_project.ObjectMapper.service "$S $C $M $A" "$SEL"
