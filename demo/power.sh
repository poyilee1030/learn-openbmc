set -u
bmc() { sshpass -p 0penBmc ssh -F /dev/null -p 2222 -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR -o PubkeyAuthentication=no root@127.0.0.1 "$@"; }
if [ "$1" = unit ]; then
bmc 'cat > /etc/systemd/system/phosphor-wait-power-off@.service; systemctl daemon-reload' <<'U'
[Unit]
Description=Wait for Power%i to turn off
Before=obmc-power-off@%i.target
Wants=obmc-power-stop@%i.target
Before=obmc-power-stop@%i.target
Wants=obmc-power-stop-pre@%i.target
After=obmc-power-stop-pre@%i.target
Conflicts=obmc-chassis-poweron@%i.target

[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=/bin/rm -f /run/openbmc/host@%i-request /run/openbmc/mpreboot@%i
U
fi
scripts/accept-step03.sh -x -s 40 -m 300 < /dev/null; echo "accept: $?"
bmc 'journalctl -b --no-pager -o short-monotonic | grep -iE "host-state|chassis-state|power|quiesce|reboot" | tail -70 | cut -c1-230; systemctl list-units --failed --no-pager; systemctl show xyz.openbmc_project.State.Host@0 -p NRestarts; obmcutil state' < /dev/null
