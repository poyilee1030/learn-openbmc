#!/bin/bash
# 只在 step-3-demo 用：錄下真的回應。由 boot-bmc.sh -- 執行。參數是劇本名稱
set -u
B=https://127.0.0.1:2443
R() { curl -sk --max-time 30 -u root:0penBmc "$B$1"; }
I() { timeout 40 ipmitool -C 17 -I lanplus -H 127.0.0.1 -p 2623 -U root -P 0penBmc "$@"; }
bmc() { sshpass -p 0penBmc ssh -F /dev/null -p 2222 -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR -o PubkeyAuthentication=no -o ConnectTimeout=20 root@127.0.0.1 "$@" < /dev/null; }
show() { echo; echo "@@ $*"; local s=$EPOCHREALTIME; "$@"; local c=$?; echo; echo "@@ exit $c $(echo "$EPOCHREALTIME - $s" | bc) s"; }
sample() { # sample <秒>
    local end=$((SECONDS + $1)) last= now t0=$SECONDS
    while [ $SECONDS -lt $end ]; do
        now="sys=$(R /redfish/v1/Systems/system | jq -c '[.PowerState,.Status.State]') chassis=$(R /redfish/v1/Chassis/chassis | jq -c '[.PowerState,.Status.State]') ipmi=$(I power status 2>&1 | tail -1)"
        [ "$now" = "$last" ] || echo "t=$((SECONDS - t0)) $now"
        last=$now; sleep 0.5
    done
    echo "t=$((SECONDS - t0)) end"
}
journal() { bmc 'journalctl -b --no-pager -o short-monotonic | tail -n 120'; }
watch_dbus() { bmc 'timeout 400 busctl monitor --match "type=signal,interface=org.freedesktop.DBus.Properties,member=PropertiesChanged,path_namespace=/xyz/openbmc_project/state" --json=short' > dbus.log 2>&1 & W=$!; sleep 6; }

case $1 in
read)
    show curl -sk -i $B/redfish/v1
    show curl -sk -i $B/redfish
    for p in /redfish/v1/Systems /redfish/v1/Systems/system /redfish/v1/Chassis /redfish/v1/Chassis/chassis /redfish/v1/Managers /redfish/v1/Managers/bmc /redfish/v1/AccountService/Accounts /redfish/v1/Managers/bmc/EthernetInterfaces /redfish/v1/Systems/system/LogServices /redfish/v1/Chassis/chassis/Sensors /redfish/v1/Managers/bmc/ManagerDiagnosticData; do show R $p; done
    for m in $(R /redfish/v1/Chassis | jq -r '.Members[]."@odata.id"'); do show R "$m"; done
    show curl -sk -i $B/redfish/v1/Systems
    show curl -sk -i -u root:wrong $B/redfish/v1/Systems
    show curl -sk -i -u root:0penBmc $B/redfish/v1/Nope
    show curl -sk -i -u root:0penBmc $B/redfish/v1/Systems/nope
    show curl -s $B/redfish/v1
    show curl -s http://127.0.0.1:2080/redfish/v1
    for c in "power status" "chassis status" "mc info" "mc guid" "sdr list" "sel info" "sel list" "fru print" "user list 1" "lan print 1" "channel info 1" "chassis bootparam get 5" "sensor list" "session info active" "raw 0x00 0x01"; do show I $c; done
    show timeout 60 ipmitool -C 17 -I lanplus -H 127.0.0.1 -p 2623 -U root -P wrong power status
    show timeout 60 ipmitool -C 17 -I lanplus -H 127.0.0.1 -p 2623 -U nobody -P 0penBmc power status
    show timeout 60 ipmitool -C 3 -I lanplus -H 127.0.0.1 -p 2623 -U root -P 0penBmc power status
    show timeout 60 ipmitool -I lanplus -H 127.0.0.1 -p 2623 -U root -P 0penBmc power status
    show timeout 60 ipmitool -I lan -H 127.0.0.1 -p 2623 -U root -P 0penBmc power status
    show timeout 60 ipmitool -C 17 -I lanplus -H 127.0.0.1 -p 2999 -U root -P 0penBmc power status
    show timeout 60 ipmitool -C 17 -I lanplus -N 1 -R 1 -H 127.0.0.1 -p 2999 -U root -P 0penBmc power status
    show timeout 60 ipmitool -C 17 -I lanplus -H 127.0.0.1 -p 2623 -U root -P 0penBmc -N 3 -R 1 power status
    IPMI_PASSWORD=0penBmc show ipmitool -C 17 -I lanplus -H 127.0.0.1 -p 2623 -U root -E power status
    export IPMI_PASSWORD=0penBmc; show ipmitool -C 17 -I lanplus -H 127.0.0.1 -p 2623 -U root -E power status
    show ipmitool -V
    show bmc obmcutil state
    show bmc obmcutil power
    show bmc 'busctl tree --list xyz.openbmc_project.State.Chassis; busctl list | grep -i -E "power|chassis|host" | cut -c1-90; netstat -lntu; systemctl list-units --failed --no-pager'
    for i in 1 2 3 4 5 6; do show R /redfish/v1/Systems/system > /dev/null; done
    for i in 1 2 3 4 5; do s=$EPOCHREALTIME; R /redfish/v1/Systems/system >/dev/null; m=$EPOCHREALTIME; I power status >/dev/null; e=$EPOCHREALTIME; echo "redfish $(echo "$m-$s"|bc) ipmi $(echo "$e-$m"|bc)"; done
    show journal
    ;;
*)
    # 其他劇本：$2 是在 BMC 上執行的指令，或 redfish:On、ipmi:on
    shift
    sample 2
    watch_dbus
    for act in "$@"; do
        echo; echo "@@ ACTION $act"
        date +%s.%N
        case $act in
            redfish:*) show curl -sk -i -u root:0penBmc -H 'Content-Type: application/json' -X POST $B/redfish/v1/Systems/system/Actions/ComputerSystem.Reset -d "{\"ResetType\":\"${act#*:}\"}" ;;
            ipmi:*) show I power "${act#*:}" ;;
            *) show bmc "$act" ;;
        esac
        sample 150
        show bmc 'obmcutil state; obmcutil power; systemctl list-units --failed --no-pager; systemctl list-jobs --no-pager; busctl get-property xyz.openbmc_project.State.Host /xyz/openbmc_project/state/host0 xyz.openbmc_project.State.Host RequestedHostTransition; busctl get-property xyz.openbmc_project.State.Chassis /xyz/openbmc_project/state/chassis0 xyz.openbmc_project.State.Chassis RequestedPowerTransition'
    done
    kill $W 2>/dev/null
    echo "@@ DBUS"; cut -c1-900 dbus.log
    show R /redfish/v1/Systems/system
    show journal
    show I sel list
    ;;
esac
