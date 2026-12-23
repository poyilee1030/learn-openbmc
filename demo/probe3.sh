#!/bin/bash
# 只在 step-3-demo 用：錄概念對照表要用的回應，再 poweron，停下來之後把四頁完整錄下來
set -u
B=https://127.0.0.1:2443
R() { curl -sk --max-time 30 -u root:0penBmc "$B$1"; }
I() { timeout 40 ipmitool -C 17 -I lanplus -H 127.0.0.1 -p 2623 -U root -P 0penBmc "$@"; }
bmc() { sshpass -p 0penBmc ssh -F /dev/null -p 2222 -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR -o PubkeyAuthentication=no -o ConnectTimeout=20 root@127.0.0.1 "$@" < /dev/null; }
dump() { for p in /redfish/v1 /redfish/v1/Systems /redfish/v1/Systems/system /redfish/v1/Chassis/chassis; do echo "@@PAGE $1 $p"; R $p | jq -c .; done; echo "@@IPMI $1"; I power status; echo "@@STATE $1"; bmc obmcutil state; }
show() { echo; echo "@@ $*"; "$@" 2>&1; echo "@@ exit $?"; }
dump off
for p in Systems/system/ResetActionInfo Chassis/chassis/ResetActionInfo AccountService/Accounts/root Managers/bmc/EthernetInterfaces/eth0 Systems/system/LogServices/EventLog/Entries Managers/bmc/NetworkProtocol; do echo "@@ $p"; R /redfish/v1/$p | jq -c . | cut -c1-2500; done
echo "@@ Manager"; R /redfish/v1/Managers/bmc | jq -c '{FirmwareVersion,DateTime,UUID}'
show ipmitool -v -C 17 -I lanplus -H 127.0.0.1 -p 2623 -U root -P wrong power status
show ipmitool -v -C 17 -I lanplus -H 127.0.0.1 -p 2623 -U nobody -P 0penBmc power status
show I sel elist; show I mc info; show I chassis identify 1; show I sensor get occ0
echo "@@ session"; curl -sk -i -X POST -H 'Content-Type: application/json' -d '{"UserName":"root","Password":"0penBmc"}' $B/redfish/v1/SessionService/Sessions
for i in 1 2 3; do curl -sk -o /dev/null -w 'basic %{time_total}\n' -u root:0penBmc $B/redfish/v1/Systems/system; done
T=$(curl -sk -D - -o /dev/null -X POST -H 'Content-Type: application/json' -d '{"UserName":"root","Password":"0penBmc"}' $B/redfish/v1/SessionService/Sessions | tr -d '\r' | sed -n 's/^x-auth-token: //Ip')
for i in 1 2 3; do curl -sk -o /dev/null -w 'token %{time_total}\n' -H "X-Auth-Token: $T" $B/redfish/v1/Systems/system; done
show bmc obmcutil poweron
q=0; last=; while [ $q -lt 40 ]; do sleep 1; n=$(R /redfish/v1/Systems/system | jq -c '[.PowerState,.Status.State]')$(R /redfish/v1/Chassis/chassis | jq -c .PowerState); [ "$n" = "$last" ] && q=$((q+1)) || { q=0; last=$n; echo "$SECONDS $n"; }; done
dump end
show bmc "journalctl -b --no-pager -o short-monotonic | grep -E 'avsbus-disable|Dependency failed|OnFailure|start-limit|BOOTCOUNT|boot count|Host0 State|Power State' | cut -c1-190"
show bmc 'systemctl show -p StartLimitBurst -p StartLimitIntervalUSec avsbus-enable@0.service'
show bmc 'i2cdetect -y 4; which i2cdetect i2cset'
show bmc 'obmcutil chassisoff; sleep 15; obmcutil state'
show bmc 'systemctl reset-failed; obmcutil chassison; sleep 15; obmcutil state'
