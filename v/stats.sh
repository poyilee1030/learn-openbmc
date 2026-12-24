# 同一個 bug 連續 10 次：哪種 signal、停在哪裡、callback 在不在
BMC="sshpass -p 0penBmc ssh -p 2222 -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR root@127.0.0.1"
bmc() { $BMC "$*" < /dev/null; }
N=io.github.poyilee1030.BootCounter; Z=~/openbmc-lab/build/learn-board-crash.debug.tar.zst
for round in $(seq 10); do
bmc "cd /var/lib/boot-counter && mkdir count.tmp && rm count && systemctl reset-failed boot-counter && systemctl restart boot-counter && rmdir count.tmp && busctl call $N /io/github/poyilee1030/boot_counter $N Reset"
sleep 25
echo "== $round $(bmc 'systemctl show -p NRestarts --value boot-counter')"
tools/crash-trace -d $Z; echo "結束碼 $?"
done
bmc 'coredumpctl list --no-pager; ls -l /var/lib/phosphor-debug-collector/dumps/* /var/lib/systemd/coredump'
