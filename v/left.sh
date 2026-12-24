# phosphor-host-state-manager 當掉幾次，stack 的殘留每次都一樣嗎
BMC="sshpass -p 0penBmc ssh -p 2222 -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR root@127.0.0.1"
bmc() { $BMC "$*" < /dev/null; }
bmc 'rm /usr/lib/systemd/system/phosphor-wait-power-off@.service; systemctl daemon-reload'
for i in 1 2 3 4 5; do
bmc 'systemctl reset-failed xyz.openbmc_project.State.Host@0; obmcutil poweron'; sleep 45
echo "== $i $(bmc 'systemctl show -p NRestarts,ActiveState --value xyz.openbmc_project.State.Host@0; coredumpctl list --no-legend --no-pager | wc -l' | xargs)"
tools/crash-trace -d ~/openbmc-lab/build/learn-board.debug.tar.zst | sed -n '/^core/p;/^stack/,$p'
done
