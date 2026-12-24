# gap.sh: inside boot-bmc.sh -e none. FRU name on D-Bus -> sensor on D-Bus, 20 rounds, first one right after Ready
B="sshpass -p 0penBmc ssh -p 2222 -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR root@127.0.0.1"
tools/fru -o /tmp/r.bin; tools/fru -o /tmp/o.bin BOARD_PRODUCT_NAME='Other Board'
w() { $B "busctl call xyz.openbmc_project.FruDevice /xyz/openbmc_project/FruDevice xyz.openbmc_project.FruDeviceManager WriteFru qyay 7 80 256 $(od -An -v -tu1 $1 | tr -s ' \n' ' ')"; }
# the loop runs on the BMC, so ssh is not part of the time
until_there() { $B "s=\$(cut -d' ' -f1 /proc/uptime); while ! busctl tree --list $1 | grep -q $2; do :; done; echo \$s \$(cut -d' ' -f1 /proc/uptime)"; }
for i in $(seq 20); do w /tmp/r.bin; a=$(until_there xyz.openbmc_project.FruDevice FruDevice/QEMU_Learn_Board); b=$(until_there xyz.openbmc_project.HwmonTempSensor QEMU_Temp)
python3 -c "import sys; a=sys.argv[1].split(); b=sys.argv[2].split(); print('@@G %.2f %.2f' % (float(a[1])-float(a[0]), float(b[1])-float(a[1])))" "$a" "$b"
w /tmp/o.bin; $B "while busctl tree --list xyz.openbmc_project.HwmonTempSensor | grep -q QEMU_Temp; do :; done; until busctl tree --list xyz.openbmc_project.FruDevice | grep -q Other_Board; do :; done"; done
