#!/bin/bash
# 在開著的 BMC 上試。由 boot-bmc.sh -- 執行
bmc() { sshpass -p 0penBmc ssh -p 2222 -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR root@127.0.0.1 "$@" < /dev/null; }
N=io.github.poyilee1030.BootCounter; O=/io/github/poyilee1030/boot_counter
U=https://127.0.0.1:2443/redfish/v1
page() { curl -sk -m 90 -u root:0penBmc -w '\n%{http_code} %{time_total}s\n' $U/Managers/bmc | python3 -c '
import json,sys
*b,last=sys.stdin.read().rstrip().split("\n"); print(last)
p=json.loads("\n".join(b)); print(json.dumps(p.get("Oem",{}).get("poyilee1030_github_io","沒有這一塊"))); print("鍵:",len(p),"error" in p, p.get("Status"))'; }
b() { echo "@@BLOCK $1"; }
b oem; curl -sk -u root:0penBmc $U/Managers/bmc | python3 -c 'import json,sys; o=json.load(sys.stdin)["Oem"]; o["OpenBmc"].pop("Fan",0); print(json.dumps(o,indent=2))'; bmc busctl get-property $N $O $N Count
b raw; curl -sk -i -u root:0penBmc $U/Managers/bmc
b trace; tools/redfish-trace /redfish/v1/Managers/bmc
b times; for i in 1 2 3 4 5 6 7 8 9 10; do curl -sk -o /dev/null -w '%{time_total} ' -u root:0penBmc $U/Managers/bmc; done; echo
b stop; bmc systemctl stop boot-counter; page
b times-stopped; for i in 1 2 3 4 5 6 7 8 9 10; do curl -sk -o /dev/null -w '%{time_total} ' -u root:0penBmc $U/Managers/bmc; done; echo; bmc systemctl start boot-counter
b etag; T=$(curl -sk -i -u root:0penBmc $U/Managers/bmc | tr -d '\r' | sed -n 's/^etag: //Ip'); echo "$T"
curl -sk -o /dev/null -w '%{http_code}\n' -H "If-None-Match: $T" -u root:0penBmc $U/Managers/bmc
bmc busctl call $N $O $N Reset; curl -sk -o /dev/null -w '%{http_code}\n' -H "If-None-Match: $T" -u root:0penBmc $U/Managers/bmc; page
b hang; bmc 'kill -STOP $(systemctl show boot-counter -p MainPID --value)'; (sleep 2; curl -sk -m 60 -o /dev/null -w '別的頁面 %{http_code} %{time_total}s\n' -u root:0penBmc $U/Systems/system) & page; wait; bmc 'kill -CONT $(systemctl show boot-counter -p MainPID --value)'; page
b journal; bmc journalctl --no-pager -u bmcweb | tail -20
b steal; bmc 'cat /var/lib/boot-counter/count; echo "998 x" > /tmp/other; systemd-run -q --unit=thief /usr/bin/boot-counter /tmp/other; sleep 2; systemctl is-active boot-counter; cat /tmp/other'; page; bmc 'systemctl stop thief; sleep 5'; page
b schema; curl -sk -u root:0penBmc $U/JsonSchemas/poyilee1030_github_io_BootCounter; curl -sk -u root:0penBmc "$U/\$metadata" | grep -A3 poyilee
b anon; curl -sk -w '%{http_code}\n' $U/Managers/bmc | tail -3
b patch; curl -sk -X PATCH -w '\n%{http_code}\n' -u root:0penBmc -H 'Content-Type: application/json' -d '{"Oem":{"poyilee1030_github_io":{"BootCount":9}}}' $U/Managers/bmc
b query; curl -sk -g -u root:0penBmc "$U/Managers/bmc?\$select=Oem/poyilee1030_github_io/BootCount"
b sizes; bmc ls -l /usr/bin/bmcweb /usr/share/www/redfish/v1/JsonSchemas/poyilee1030_github_io_BootCounter.v1_0_0.json; bmc 'grep VmRSS /proc/$(pidof bmcweb)/status'
b mapper; bmc busctl call xyz.openbmc_project.ObjectMapper /xyz/openbmc_project/object_mapper xyz.openbmc_project.ObjectMapper GetObject sas $O 0
b end
true
