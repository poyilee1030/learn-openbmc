# 在 BMC_QMP 的 shell 裡：換上 $1，開著和停掉 Settings 時各跑一次 Redfish Service Validator
bmc() { timeout 90 sshpass -p 0penBmc ssh -F /dev/null -p 2222 -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR -o PubkeyAuthentication=no root@127.0.0.1 "$@"; }
S=xyz.openbmc_project.Settings.service
bmc 'cat > /tmp/try-bmcweb && chmod 755 /tmp/try-bmcweb' < $1
bmc 'systemctl stop bmcweb.service bmcweb.socket; mount --bind /tmp/try-bmcweb /usr/bin/bmcweb; systemctl start bmcweb.socket'
sleep 5
v() { echo "@@VALID $1"; rf_service_validator -u root -p 0penBmc -r https://127.0.0.1:2443 --authtype Basic --payload Single /redfish/v1/Systems/system --logdir ~/out/$1 2>&1 | tail -45; }
curl -sk -u root:0penBmc -w '\n%{http_code}\n' https://127.0.0.1:2443/redfish/v1/Systems/system
v on; bmc systemctl stop $S
curl -sk -u root:0penBmc -w '\n%{http_code}\n' https://127.0.0.1:2443/redfish/v1/Systems/system
v off; bmc systemctl start $S
bmc 'journalctl -u bmcweb.service -o cat | grep -iE "error" | sort | uniq -c | tail -20'
