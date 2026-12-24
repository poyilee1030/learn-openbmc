#!/bin/bash
bmc() { sshpass -p 0penBmc ssh -p 2222 -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR root@127.0.0.1 "$@" < /dev/null; }
N=io.github.poyilee1030.BootCounter; O=/io/github/poyilee1030/boot_counter
U=https://127.0.0.1:2443/redfish/v1
b() { echo "@@BLOCK $1"; }
b etag
for p in Chassis/chassis Systems/system Managers/bmc Managers/bmc/EthernetInterfaces/eth0; do
  T=$(curl -sk -i -u root:0penBmc $U/$p | tr -d '\r' | sed -n 's/^etag: //Ip')
  T2=$(curl -sk -i -u root:0penBmc $U/$p | tr -d '\r' | sed -n 's/^etag: //Ip')
  echo "$p $T $T2 $(curl -sk -o /dev/null -w '%{http_code}' -H "If-None-Match: $T2" -u root:0penBmc $U/$p)"
done
b cost
for k in 1 2 3; do
  bmc 'systemctl reset-failed boot-counter; systemctl start boot-counter'; sleep 3
  echo "有 $(for i in $(seq 20); do curl -sk -o /dev/null -w '%{time_total} ' -u root:0penBmc $U/Managers/bmc; done)"
  bmc systemctl stop boot-counter; sleep 3
  echo "沒有 $(for i in $(seq 20); do curl -sk -o /dev/null -w '%{time_total} ' -u root:0penBmc $U/Managers/bmc; done)"
done
bmc 'systemctl reset-failed boot-counter; systemctl start boot-counter'
b mask; bmc 'systemctl stop boot-counter; systemctl is-active boot-counter'; curl -sk -o /dev/null -w '%{http_code}\n' -u root:0penBmc $U/Managers/bmc; bmc 'systemctl start boot-counter'
b status; bmc "busctl status $N | grep -E '^(PID|Comm|CommandLine)='"
b conf; bmc 'grep -n allow /usr/share/dbus-1/system.d/org.openbmc.conf; ls /usr/share/dbus-1/system.d | wc -l; ps | grep -c -v root'
b users; bmc 'ps -o user,comm | sort | uniq -c | grep -v " root "'
b hostdown; bmc 'systemctl stop xyz.openbmc_project.ObjectMapper'; curl -sk -w '\n%{http_code}\n' -u root:0penBmc $U/Managers/bmc | tail -c 700
b end
true
