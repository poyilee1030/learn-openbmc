echo '@@BLOCK 2'
bmc() {
  sshpass -p 0penBmc ssh -n -p 2222 -o StrictHostKeyChecking=no \
    -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR root@127.0.0.1 "$@"
}
N=io.github.poyilee1030.BootCounter
O=/io/github/poyilee1030/boot_counter
bmc busctl get-property $N $O $N Count
bmc systemctl status boot-counter --no-pager
echo "@@EXIT $?"
echo '@@BLOCK 6'
show() { bmc systemctl show boot-counter -p MainPID -p NRestarts -p ActiveState; }
show
bmc 'kill -9 $(systemctl show boot-counter -p MainPID --value)'
sleep 3
show
bmc busctl get-property $N $O $N Count
echo "@@EXIT $?"
echo '@@BLOCK 7'
bmc 'nohup boot-counter /tmp/other > /tmp/log 2>&1 & sleep 2'
show
bmc busctl status $N | grep CommandLine
bmc busctl call $N $O $N Reset
bmc head -n 1 /tmp/other /var/lib/boot-counter/count
echo "@@EXIT $?"
echo '@@BLOCK 8'
bmc 'kill $(pgrep -f /tmp/other)'
sleep 5
show
bmc busctl get-property $N $O $N Count
echo "@@EXIT $?"
echo '@@BLOCK 9'
bmc cat /usr/share/dbus-1/system.d/org.openbmc.conf
echo "@@EXIT $?"
echo '@@BLOCK 10'
bmc cat /var/lib/boot-counter/count
for i in 1 2; do
  bmc reboot
  sleep 40
  until bmc obmcutil state 2> /dev/null | grep -q BMCState.Ready; do sleep 3; done
  bmc cat /var/lib/boot-counter/count
done
echo "@@EXIT $?"
echo '@@BLOCK 11'
bmc "mount | grep -E ' / |initramfs/r'"
bmc ls -l /run/initramfs/rw/cow/var/lib/boot-counter
echo "@@EXIT $?"
echo '@@BLOCK 12'
bmc busctl get-property $N $O $N Count
bmc busctl call $N $O $N Reset
pkill -9 -f '^qemu-system-arm'
exit
echo "@@EXIT $?"
