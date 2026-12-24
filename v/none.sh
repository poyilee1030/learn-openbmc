# 為什麼有時候沒有存到 core：一直當，每次都等到重新啟動、dump 收好，看 systemd-coredump 說了什麼
BMC="sshpass -p 0penBmc ssh -p 2222 -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR root@127.0.0.1"
bmc() { $BMC "$*" < /dev/null; }
N=io.github.poyilee1030.BootCounter
bmc 'df -h / /run /tmp /var; cat /etc/systemd/coredump.conf /usr/lib/systemd/coredump.conf /usr/lib/systemd/coredump.conf.d/* 2>/dev/null | grep -v "^#"'
for round in $(seq 14); do
bmc "cd /var/lib/boot-counter && mkdir count.tmp && rm count && systemctl reset-failed boot-counter && systemctl restart boot-counter && rmdir count.tmp && busctl call $N /io/github/poyilee1030/boot_counter $N Reset"
for i in $(seq 30); do [ "$(bmc 'systemctl show -p NRestarts --value boot-counter')" = 1 ] && break; sleep 3; done
sleep 25
echo "== $round 等了 $i"; bmc 'coredumpctl list --no-pager | tail -n 1; ls -la /var/lib/systemd/coredump | tail -n +2; df / | tail -1; ls /var/lib/phosphor-debug-collector/dumps | wc -l'
bmc 'journalctl -b -o short-monotonic --no-pager SYSLOG_IDENTIFIER=systemd-coredump + _COMM=systemd-coredum | tail -n 45 | cut -c1-220 | grep -v "^ *#" | tail -12'
done
bmc 'journalctl -b -o short-monotonic --no-pager | grep -iE "coredump|dump-manager|dreport|corefile|No space" | grep -v ConditionVersion | cut -c1-260'
