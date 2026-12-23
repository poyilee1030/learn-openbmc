echo '@@BLOCK 2'
curl -sk https://127.0.0.1:2443/redfish/v1 | jq '{RedfishVersion, Systems, Chassis, Managers}'
echo "@@EXIT $?"
echo '@@BLOCK 3'
curl -sk -w '狀態碼 %{http_code}\n' https://127.0.0.1:2443/redfish/v1/Systems
curl -sk -u root:0penBmc https://127.0.0.1:2443/redfish/v1/Systems | jq .Members
echo "@@EXIT $?"
echo '@@BLOCK 4'
curl -sk -u root:0penBmc https://127.0.0.1:2443/redfish/v1/Systems/system |
  jq '{PowerState, Status, Chassis: .Links.Chassis}'
echo "@@EXIT $?"
echo '@@BLOCK 5'
ipmitool -I lanplus -C 17 -H 127.0.0.1 -p 2623 -U root -P 0penBmc power status
ipmitool -I lanplus -C 17 -H 127.0.0.1 -p 2623 -U root -P 0penBmc raw 0x00 0x01
echo "@@EXIT $?"
echo '@@BLOCK 6'
time ipmitool -I lanplus -C 17 -H 127.0.0.1 -p 2623 -U root -P wrong power status
time ipmitool -I lanplus -C 17 -H 127.0.0.1 -p 2999 -U root -P 0penBmc power status
echo "@@EXIT $?"
echo '@@BLOCK 7'
tools/bmc-status -v; echo "結束碼 $?"
echo "@@EXIT $?"
echo '@@BLOCK 8'
BMC_PASSWORD=wrong tools/bmc-status; echo "結束碼 $?"
echo "@@EXIT $?"
echo '@@BLOCK 9'
bmc() {
  sshpass -p 0penBmc ssh -p 2222 -o StrictHostKeyChecking=no \
    -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR root@127.0.0.1 "$@"
}
bmc obmcutil state
echo "@@EXIT $?"
echo '@@BLOCK 10'
bmc obmcutil poweron
for i in {1..40}; do
  tools/bmc-status | awk '/^(Redfish|IPMI)/ {printf "%-13s", $3} END {print ""}'
  sleep 1
done | uniq
echo "@@EXIT $?"
echo '@@BLOCK 11'
tools/bmc-status; echo "結束碼 $?"
bmc obmcutil state
echo "@@EXIT $?"
echo '@@BLOCK 12'
bmc "journalctl -b -o short-monotonic | grep -m 3 avsbus-disable.sh"
bmc "journalctl -b -o short-monotonic | grep -m 2 'Dependency failed'"
bmc i2cdetect -y 4
echo "@@EXIT $?"
echo '@@BLOCK 13'
exit
