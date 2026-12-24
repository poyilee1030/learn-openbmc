echo '@@BLOCK 1'
BMC="sshpass -p 0penBmc ssh -p 2222 -o StrictHostKeyChecking=no"
BMC="$BMC -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR root@127.0.0.1"
bmc() { $BMC "$*" < /dev/null; }
N=io.github.poyilee1030.BootCounter
bmc "cd /var/lib/boot-counter && mkdir count.tmp && rm count &&
    systemctl reset-failed boot-counter && systemctl restart boot-counter && rmdir count.tmp &&
    busctl call $N /io/github/poyilee1030/boot_counter $N Reset"
sleep 25
bmc 'systemctl is-active boot-counter; systemctl --failed --no-legend | wc -l'
bmc 'systemctl show -p NRestarts boot-counter'
bmc "journalctl -b -o short-monotonic -u boot-counter --no-pager | cut -c 1-118 | tail -n 9"
echo "@@EXIT $?"
echo '@@BLOCK 2'
bmc 'coredumpctl list --no-pager'
bmc 'ls /var/lib/systemd/coredump | wc -l'
sleep 20
bmc 'ls -l /var/lib/phosphor-debug-collector/dumps/*/'
echo "@@EXIT $?"
echo '@@BLOCK 3'
mkdir -p ~/openbmc-lab/crash
bmc 'cat $(ls -t /var/lib/phosphor-debug-collector/dumps/*/obmcdump_* | head -n 1)' > ~/openbmc-lab/crash/dump.tar.xz
tar -C ~/openbmc-lab/crash --strip-components=1 -xf ~/openbmc-lab/crash/dump.tar.xz
ls ~/openbmc-lab/crash | wc -l
ls ~/openbmc-lab/crash | grep -E 'core|boot|journal|summary'
echo "@@EXIT $?"
echo '@@BLOCK 4'
tools/crash-trace -d ~/openbmc-lab/build/learn-board-crash.debug.tar.zst
echo "@@EXIT $?"
echo '@@BLOCK 5'
D=~/openbmc-lab/build/learn-board-crash.debug
cd ~/openbmc-lab/crash
bmc 'cat /usr/bin/boot-counter' > from-bmc
for f in from-bmc $D/usr/bin/boot-counter $D/usr/lib/debug/usr/bin/boot-counter.debug; do
    [ -e "$f" ] || continue
    readelf -n "$f" | grep -o 'Build ID.*'
    echo "    $(stat -c %s "$f") bytes，除錯資訊 $(readelf -SW "$f" | grep -c '\.debug_') 段"
done
echo "@@EXIT $?"
echo '@@BLOCK 6'
zstd -q -d -f core.boot-counter.*.zst -o core
gdb-multiarch -q -batch -iex 'set debuginfod enabled off' -iex "set sysroot $D" \
    -iex "set debug-file-directory $D/usr/lib/debug" \
    -iex "set substitute-path /usr/src/debug $D/usr/src/debug" \
    $D/usr/bin/boot-counter core -ex 'bt 6' 2> /dev/null | grep '^#' | cut -c 1-150
cd - > /dev/null
echo "@@EXIT $?"
