echo '@@BLOCK 2'
BMC="sshpass -p 0penBmc ssh -p 2222 -o StrictHostKeyChecking=no"
BMC="$BMC -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR root@127.0.0.1"
bmc() { $BMC "$@" < /dev/null; }
N=io.github.poyilee1030.BootCounter
O=/io/github/poyilee1030/boot_counter
U=https://127.0.0.1:2443/redfish/v1
redfish() { curl -sk -u root:0penBmc "$U/$1"; }
look() {
  redfish Managers/bmc | grep -A 3 '"poyilee1030' || echo 'Redfish 上沒有這一塊'
  bmc busctl get-property $N $O $N Count
}
look
echo "@@EXIT $?"
echo '@@BLOCK 3'
bmc reboot
sleep 30
until bmc obmcutil state 2> /dev/null | grep -q BMCState.Ready; do sleep 5; done
look
echo "@@EXIT $?"
echo '@@BLOCK 4'
tools/redfish-trace /redfish/v1/Managers/bmc | cut -c 1-118 | sed -n '1p;/BootCounter/p;/LastReboot/p'
echo "@@EXIT $?"
echo '@@BLOCK 5'
S=poyilee1030_github_io_BootCounter
redfish JsonSchemas/$S | grep '"Uri"'
redfish JsonSchemas/$S/$S.v1_0_0.json | sed -n '/"BootCount"/,/}/p'
redfish '$metadata' | grep "Namespace=\"$S"
echo "@@EXIT $?"
echo '@@BLOCK 9'
code() { curl -sk -u root:0penBmc -o /tmp/page -w "$1 回 %{http_code}，%{time_total} 秒\n" $U/$1; }
bmc systemctl stop boot-counter
look
code Managers/bmc
bmc systemctl start boot-counter
look
echo "@@EXIT $?"
echo '@@BLOCK 10'
bmc busctl call $N $O $N Reset
look
echo "@@EXIT $?"
echo '@@BLOCK 11'
bmc 'kill -STOP $(systemctl show boot-counter -p MainPID --value)'
code Managers/bmc &
sleep 1
curl -sk -u root:0penBmc -o /dev/null -w "Systems/system 回 %{http_code}，%{time_total} 秒\n" $U/Systems/system
wait
grep -c BootCount /tmp/page
bmc 'kill -CONT $(systemctl show boot-counter -p MainPID --value)'
look
echo "@@EXIT $?"
echo '@@BLOCK 12'
bmc 'echo "998 x" > /tmp/other; systemd-run -q --unit=thief boot-counter /tmp/other'
sleep 2
look
bmc systemctl is-active boot-counter
bmc systemctl stop thief
sleep 5
look
echo "@@EXIT $?"
