J=meta-learn/recipes-phosphor/configuration/entity-manager/qemu-ast2600-evb.json; sshpass -p 0penBmc ssh -p 2222 -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR root@127.0.0.1 "cat > /usr/share/entity-manager/configurations/learn-openbmc/qemu-ast2600-evb.json; systemctl stop xyz.openbmc_project.EntityManager; rm -f /var/configuration/system.json; systemctl start xyz.openbmc_project.EntityManager xyz.openbmc_project.hwmontempsensor" < $J; sleep 15
echo '@@BLOCK 4'
BMC="sshpass -p 0penBmc ssh -p 2222 -o StrictHostKeyChecking=no"
BMC="$BMC -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR root@127.0.0.1"
bmc() { $BMC "$@" < /dev/null; }
S=/redfish/v1/Chassis/QEMU_Board/Sensors/temperature_QEMU_Temp
look() {
  bmc busctl tree --list xyz.openbmc_project.FruDevice | grep 'FruDevice/[A-Z]'
  curl -sk -u root:0penBmc -o /dev/null \
    -w 'Redfish 的感測器：%{http_code}\n' "https://127.0.0.1:2443$S"
}
look
bmc 'cat /sys/bus/i2c/devices/8-004d/hwmon/hwmon*/temp1_input'
echo "@@EXIT $?"
echo '@@BLOCK 5'
burn() {
  bmc busctl call xyz.openbmc_project.FruDevice \
    /xyz/openbmc_project/FruDevice xyz.openbmc_project.FruDeviceManager \
    WriteFru qyay 7 80 $(stat -c %s $1) $(od -An -v -tu1 $1)
  sleep 10
}
burn ~/openbmc-lab/board.bin
look
bmc busctl introspect xyz.openbmc_project.FruDevice \
  /xyz/openbmc_project/FruDevice/QEMU_Learn_Board | grep property
echo "@@EXIT $?"
echo '@@BLOCK 6'
E=/sys/bus/i2c/devices/7-0050
bmc "cat $E/name; ls -l $E/eeprom; readlink $E/driver"
bmc "dd if=$E/eeprom bs=256 count=1" 2> /dev/null | cmp - ~/openbmc-lab/board.bin && echo 和寫進去的相同
bmc "cat $E/eeprom | wc -c"
echo "@@EXIT $?"
echo '@@BLOCK 7'
tools/fru -o /tmp/other.bin BOARD_PRODUCT_NAME='Other Board'
burn /tmp/other.bin
look
burn ~/openbmc-lab/board.bin
look
bmc busctl get-property xyz.openbmc_project.EntityManager \
  /xyz/openbmc_project/inventory/system/board/QEMU_Board \
  xyz.openbmc_project.Association.Definitions Associations
echo "@@EXIT $?"
echo '@@BLOCK 8'
FILE=/usr/share/entity-manager/configurations/learn-openbmc/qemu-ast2600-evb.json
bmc "cp $FILE /tmp/original.json"
configure() {
  bmc "sed '$1' /tmp/original.json > $FILE
    grep Probe $FILE
    systemctl stop xyz.openbmc_project.EntityManager
    rm -f /var/configuration/system.json
    systemctl reset-failed
    systemctl start xyz.openbmc_project.EntityManager xyz.openbmc_project.hwmontempsensor"
  sleep 20
}
tools/fru -o /tmp/board2.bin BOARD_PRODUCT_NAME='QEMU Learn Board 2'
burn /tmp/board2.bin
look
configure 's/Board\$/Board/'
look
configure ''
look
echo "@@EXIT $?"
echo '@@BLOCK 9'
raw() {
  $BMC "cat > /sys/bus/i2c/devices/7-0050/eeprom" < $1
  bmc busctl call xyz.openbmc_project.FruDevice \
    /xyz/openbmc_project/FruDevice xyz.openbmc_project.FruDeviceManager ReScan
  sleep 10
}
broken() {
  cp ~/openbmc-lab/board.bin /tmp/bad.bin
  printf "\\x$2" | dd of=/tmp/bad.bin bs=1 seek=$1 conv=notrunc 2> /dev/null
  echo "== 第 $1 個 byte 改成 0x$2"
  tools/fru /tmp/bad.bin > /dev/null
  raw /tmp/bad.bin
  look
}
broken 7 00
broken 9 00
broken 71 00
bmc 'journalctl -b -o cat -u xyz.openbmc_project.FruDevice | grep -A 2 Checksum | tail -n 3'
echo "@@EXIT $?"
echo '@@BLOCK 10'
burn ~/openbmc-lab/board.bin
bmc reboot
sleep 30
until bmc obmcutil state 2> /dev/null | grep -q BMCState.Ready; do sleep 5; done
sleep 10
look
bmc 'journalctl -b -o short-monotonic -u xyz.openbmc_project.FruDevice \
  -u xyz.openbmc_project.EntityManager -u xyz.openbmc_project.hwmontempsensor' \
  | grep -E 'Started|Added|probed_by'
echo "@@EXIT $?"
