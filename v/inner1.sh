echo '@@BLOCK 1'
BMC="sshpass -p 0penBmc ssh -p 2222 -o StrictHostKeyChecking=no"
BMC="$BMC -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR root@127.0.0.1"
bmc() { $BMC "$*" < /dev/null; }
bmc 'grep -E "MACHINE|VERSION_ID" /etc/os-release; hostname'
bmc 'cat /proc/device-tree/model; echo; tr "\0" "\n" < /proc/device-tree/compatible'
echo "@@EXIT $?"
echo '@@BLOCK 3'
bmc 'ls /sys/class/net; ls /sys/bus/i2c/devices'
bmc 'for d in 7-0050 8-004d; do echo "$d $(basename $(readlink /sys/bus/i2c/devices/$d/driver))"; done'
tools/sensor-path 42.3
echo "@@EXIT $?"
echo '@@BLOCK 6'
S=xyz.openbmc_project.hwmontempsensor.service
bmc "systemctl cat $S | grep -E '^# /|^Exec'"
bmc "journalctl -b -o short-monotonic -u $S --no-pager | head -n 3 | cut -c 1-110"
bmc "systemctl show $S -p ExecStartPre | grep -o 'path=[^ ]*\|status=[0-9]*'"
bmc 'dmesg | grep learn_lm75'
echo "@@EXIT $?"
echo '@@BLOCK 7'
bmc 'obmcutil poweron'
sleep 60
bmc 'obmcutil state | head -n 3; systemctl show -p NRestarts xyz.openbmc_project.State.Host@0'
bmc 'systemctl cat phosphor-wait-power-off@0 | grep -E "^Exec|^Type"'
echo "@@EXIT $?"
