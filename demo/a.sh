#!/bin/bash
# 在 boot-bmc.sh 的 shell 裡：core 檔案去了哪裡
bmc() { timeout 100 sshpass -p 0penBmc ssh -F /dev/null -p 2222 -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR -o PubkeyAuthentication=no root@127.0.0.1 "$@" < /dev/null; }
set -x
sleep 60
bmc 'cat /proc/sys/kernel/core_pattern; ls /etc/systemd/coredump.conf* /usr/lib/systemd/coredump.conf*; cat /etc/systemd/coredump.conf /usr/lib/systemd/coredump.conf | grep -v "^#"; df -h; ulimit -c; command -v coredumpctl gdb gdbserver curl scp tar xz zstd'
watch_it() { # watch_it <秒>
  bmc "for i in \$(seq 1 $1); do echo \"== \$(date +%T) \$(ls -l /var/lib/systemd/coredump | awk 'NR>1{print \$5,\$9}' | xargs) | \$(ls -lR /var/lib/phosphor-debug-collector/dumps 2>/dev/null | grep obmcdump | awk '{print \$5,\$9}' | xargs) | \$(ls /tmp | grep -i obmcdump | xargs)\"; sleep 1; done"
}
bmc 'date; systemctl show boot-counter -p NRestarts -p MainPID'
bmc 'kill -SEGV $(systemctl show boot-counter -p MainPID --value)'
watch_it 40
bmc 'coredumpctl list --no-pager; coredumpctl info --no-pager | cat; systemctl status --no-pager boot-counter | cat; systemctl show boot-counter -p NRestarts -p Result -p ExecMainStatus'
bmc 'journalctl -b --no-pager -o short-precise | grep -i -E "core|dump|boot-counter" | tail -n 60'
bmc 'busctl tree --no-pager xyz.openbmc_project.Dump.Manager; for p in $(busctl tree --list xyz.openbmc_project.Dump.Manager | grep entry/); do busctl introspect --no-pager xyz.openbmc_project.Dump.Manager $p; done'
mkdir -p ~/got; F=$(bmc 'ls -t /var/lib/phosphor-debug-collector/dumps/*/obmcdump* | head -n 1'); bmc "cat $F" > ~/got/dump.tar.xz; ls -l ~/got; file ~/got/*; (cd ~/got; tar -xvf dump.tar.xz; find . -name 'core*' -exec ls -l {} \;; cat */summary.log */dreport.log | head -60)
C=$(find ~/got -name 'core*' | head -1); file "$C"; zstd -d "$C" -o ~/got/core; ls -l ~/got/core; file ~/got/core
curl -sk -u root:0penBmc https://127.0.0.1:2443/redfish/v1/Managers/bmc/LogServices | jq -c .
curl -sk -o /dev/null -w '%{http_code}\n' -u root:0penBmc https://127.0.0.1:2443/redfish/v1/Managers/bmc/LogServices/Dump
echo '--- start limit'
bmc 'for i in 1 2; do kill -SEGV $(systemctl show boot-counter -p MainPID --value); sleep 4; systemctl show boot-counter -p ActiveState -p Result -p NRestarts | xargs; done; systemctl start boot-counter; echo "start: $?"; systemctl reset-failed boot-counter; systemctl start boot-counter; echo "start: $?"; systemctl show boot-counter -p NRestarts'
sleep 40
echo '--- real crash'
bmc 'rm /usr/lib/systemd/system/phosphor-wait-power-off@.service; systemctl daemon-reload; systemctl cat phosphor-wait-power-off@0.service'
bmc 'obmcutil poweron'
watch_it 45
bmc 'journalctl -b --no-pager -o short-precise | grep -i -E "core|dump|host-state|NoSuchUnit" | tail -n 60'
bmc 'coredumpctl list --no-pager; coredumpctl info --no-pager | cat; ls -lR /var/lib/phosphor-debug-collector/; systemctl show xyz.openbmc_project.State.Host@0 -p NRestarts'
F=$(bmc 'ls -t /var/lib/phosphor-debug-collector/dumps/*/obmcdump* | head -n 1'); mkdir -p ~/got2; bmc "cat $F" > ~/got2/dump.tar.xz; (cd ~/got2; tar -xf dump.tar.xz; find . -type f -exec ls -l {} \;)
