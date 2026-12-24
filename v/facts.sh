# 在 boot-bmc.sh 的 shell 裡執行：量 core 搬走的時間、少一個 gdb 設定會怎樣、debug tar 的內容
BMC="sshpass -p 0penBmc ssh -p 2222 -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR root@127.0.0.1"
bmc() { $BMC "$*" < /dev/null; }
N=io.github.poyilee1030.BootCounter
Z=~/openbmc-lab/build/learn-board-crash.debug.tar.zst; D=${Z%.tar.zst}
for round in 1 2 3; do
echo "== 第 $round 次"
bmc 'cat > /tmp/watch.sh' 2>/dev/null; $BMC 'cat > /tmp/watch.sh' <<'S'
up() { cut -d' ' -f1 /proc/uptime; }
C=/var/lib/systemd/coredump; P=/var/lib/phosphor-debug-collector/dumps
n=$(ls $P | wc -l); a=; b=; c=; old=$(systemctl show -p NRestarts --value boot-counter); s=$(up); d=
i=0
while [ $i -lt 600 ]; do i=$((i+1))
[ -z "$d" ] && [ "$(systemctl show -p NRestarts --value boot-counter)" != "$old" ] && d=$(up)
[ -z "$a" ] && ls $C | grep -q '^core' && a=$(up)
[ -n "$a" ] && [ -z "$b" ] && ! ls $C | grep -q '^core' && b=$(up)
[ -n "$a" ] && [ "$(ls $P/*/obmcdump_* 2>/dev/null | wc -l)" -gt "$n" ] && { c=$(up); break; }
sleep 0.2; done
echo "開始 $s 重新啟動 $d core 出現 $a core 不見 $b dump 出現 $c"; ls -l $P/*/
S
bmc "cd /var/lib/boot-counter && mkdir count.tmp && rm count && systemctl reset-failed boot-counter && systemctl restart boot-counter && rmdir count.tmp && busctl call $N /io/github/poyilee1030/boot_counter $N Reset"
bmc 'sh /tmp/watch.sh'
bmc 'ls -l /var/lib/systemd/coredump; journalctl -b -o short-monotonic --no-pager | tail -25 | cut -c1-200'
sleep 20
done
cp ~/openbmc-lab/build/learn-board-crash.debug.tar.zst /tmp/ 2>/dev/null; time tools/crash-trace -d $Z; time tools/crash-trace -d $Z
du -sh $D $Z; gdb-multiarch --version | head -1
C=$(ls -t ~/openbmc-lab/build/obmcdump_* | head -1); mkdir /tmp/c; tar -C /tmp/c --strip-components=1 -xf $C; cd /tmp/c; ls -l; zstd -q -d core.*.zst -o core; ls -l core
g() { gdb-multiarch -nx -q -batch -iex 'set debuginfod enabled off' "$@" $D/usr/bin/boot-counter core -ex bt -ex 'frame function main' -ex list 2>&1 | cut -c1-190; }
S=(-iex "set sysroot $D"); F=(-iex "set debug-file-directory $D/usr/lib/debug"); P=(-iex "set substitute-path /usr/src/debug $D/usr/src/debug")
echo "=== 全部"; g "${S[@]}" "${F[@]}" "${P[@]}"
echo "=== 沒有 sysroot"; g "${F[@]}" "${P[@]}"
echo "=== 沒有 debug-file-directory"; g "${S[@]}" "${P[@]}"
echo "=== 沒有 substitute-path"; g "${S[@]}" "${F[@]}"
echo "=== 一般的 gdb"; gdb -nx -q -batch $D/usr/bin/boot-counter core -ex bt 2>&1 | head -20
echo "=== 看物件"; gdb-multiarch -nx -q -batch -iex 'set debuginfod enabled off' "${S[@]}" "${F[@]}" "${P[@]}" $D/usr/bin/boot-counter core -ex 'info registers' -ex 'x/6i $pc-8' -ex 'bt full' 2>&1 | cut -c1-200 | head -120
ls $D/usr/src/debug | wc -l; find $D -name 'boot-counter*' | head; find $D/usr/src/debug/boot-counter | head -40
