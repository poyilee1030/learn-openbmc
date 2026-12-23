# evb-ast2600 第一次開機放好設定，第二次用 boot-bmc.sh 開，看會不會到 Ready
Q=$(realpath $1); cp "$2" run.mtd
bmc() { sshpass -p 0penBmc ssh -p 2222 -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR -o ConnectTimeout=20 root@127.0.0.1 "$@"; }
$Q --version | head -1; grep -m1 'model name' /proc/cpuinfo
$Q -M ast2600-evb -display none -monitor none -serial file:console.log -drive file=run.mtd,format=raw,if=mtd -net nic -net user,hostfwd=:127.0.0.1:2222-:22 &
P=$!; until grep -aq "login:" console.log 2>/dev/null || [ $SECONDS -gt 200 ]; do sleep 1; done
until bmc true; do sleep 1; done
bmc 'mkdir -p /etc/phosphor-led-manager /etc/entity-manager/configurations; echo "{\"leds\": [{\"group\": \"bmc_booted\", \"members\": []}, {\"group\": \"power_on\", \"members\": []}]}" > /etc/phosphor-led-manager/led-group-config.json'
bmc 'cat > /etc/entity-manager/configurations/qemu.json' <<'J'
{"Exposes":[{"Address":"0x4d","Bus":8,"Name":"QEMU Temp","Type":"TMP75"}],"Name":"QEMU Board","Probe":"TRUE","Type":"Board"}
J
bmc 'ln -s /dev/null "/etc/systemd/system/mapper-wait@-org-openbmc-control-power0.service"; ls -la /etc/systemd/system/mapper*; sync'; sleep 5; kill $P; wait $P
cat > inside.sh <<'I'
bmc() { sshpass -p 0penBmc ssh -p 2222 -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR -o ConnectTimeout=20 root@127.0.0.1 "$@"; }
time tools/sensor-path
bmc 'systemctl list-jobs --no-pager; systemctl --failed --no-pager; systemctl status phosphor-reset-chassis-running@0.service obmc-led-group-start@bmc_booted.service "mapper-wait@-org-openbmc-control-power0.service" --no-pager; obmcutil state'
tools/sensor-path 42 25 61.5 42.3 -10.3
echo "== timing"
for i in $(seq 40); do v=$((RANDOM % 100)); sleep 0.$((RANDOM % 900 + 100)); tools/sensor-path $v $((v + 5)) | sed -n 's/^\(sysfs\|D-Bus\|Redfish\) .* \([0-9.]*\) 秒/\1 \2/p' | paste -sd' '; done
echo "== fast, one process"; tools/sensor-path $(for i in $(seq 40); do echo $((RANDOM % 100)); done) | sed -n 's/^\(sysfs\|D-Bus\|Redfish\) .* \([0-9.]*\) 秒/\1 \2/p' | paste -sd' ' | fold -w 200
bmc 'obmcutil poweron; sleep 30; obmcutil state; systemctl --failed --no-pager'
I
time scripts/boot-bmc.sh -k -M ast2600-evb -q "$Q" run.mtd -- bash inside.sh
