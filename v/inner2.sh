echo '@@BLOCK 11'
BMC="sshpass -p 0penBmc ssh -p 2222 -o StrictHostKeyChecking=no"
BMC="$BMC -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR root@127.0.0.1"
bmc() { $BMC "$*" < /dev/null; }
bmc 'systemctl show -p Restart,RestartUSec,StartLimitBurst,StartLimitIntervalUSec boot-counter'
bmc 'systemctl reset-failed boot-counter; systemctl restart boot-counter
    for i in 1 2; do kill -9 $(systemctl show -p MainPID --value boot-counter); sleep 4; done
    systemctl show -p ActiveState,Result,NRestarts boot-counter
    systemctl start boot-counter
    systemctl reset-failed boot-counter; systemctl start boot-counter; systemctl is-active boot-counter'
echo "@@EXIT $?"
echo '@@BLOCK 12'
bmc 'rm /usr/lib/systemd/system/phosphor-wait-power-off@.service; systemctl daemon-reload; obmcutil poweron'
sleep 40
tools/crash-trace -d ~/openbmc-lab/build/learn-board.debug.tar.zst
bmc 'journalctl -b -o cat --no-pager -u xyz.openbmc_project.State.Host@0 | grep -E "Failed to exec|terminate"'
echo "@@EXIT $?"
