J=meta-learn/recipes-phosphor/configuration/entity-manager/qemu-ast2600-evb.json; sshpass -p 0penBmc ssh -p 2222 -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR root@127.0.0.1 "cat > /usr/share/entity-manager/configurations/learn-openbmc/qemu-ast2600-evb.json; systemctl stop xyz.openbmc_project.EntityManager; rm -f /var/configuration/system.json; systemctl start xyz.openbmc_project.EntityManager xyz.openbmc_project.hwmontempsensor" < $J; sleep 15
# extra checks for the Step 10 page; run inside boot-bmc.sh -e none
eval "$(sed -n '/^BMC="sshpass/,/^}/p' ~/demo/v/inner1.sh)"; eval "$(sed -n '/^burn() {/,/^}/p' ~/demo/v/inner1.sh)"; eval "$(sed -n '/^configure() {/,/^}/p' ~/demo/v/inner1.sh)"; eval "$(sed -n '/^raw() {/,/^}/p' ~/demo/v/inner1.sh)"
FILE=/usr/share/entity-manager/configurations/learn-openbmc/qemu-ast2600-evb.json; bmc "cp $FILE /tmp/original.json"
tools/fru -o ~/openbmc-lab/board.bin; tools/fru -o /tmp/p.bin PRODUCT_PRODUCT_NAME=Other; tools/fru -o /tmp/b2.bin BOARD_PRODUCT_NAME='QEMU Learn Board 2'; tools/fru -o /tmp/b3.bin BOARD_PRODUCT_NAME='QEMU Learn Board 3'; tools/fru -o /tmp/o.bin BOARD_PRODUCT_NAME='Other Board'
tools/fru -o /tmp/nb.bin BOARD_PRODUCT_NAME=
echo "@@K product renamed"; burn /tmp/p.bin; look
echo "@@K no board name"; burn /tmp/nb.bin; look
echo "@@K regex ( 2)?"; configure 's/Board\$/Board( 2)?$/'; for f in ~/openbmc-lab/board.bin /tmp/b2.bin /tmp/b3.bin; do burn $f; look; done
echo "@@K OR"; configure "s/\"Probe\": \"\\(.*\\)\",/\"Probe\": [\"\\1\", \"OR\", \"xyz.openbmc_project.FruDevice({'\\''BOARD_PRODUCT_NAME'\\'': '\\''^QEMU Learn Board 2$'\\''})\"],/"; for f in ~/openbmc-lab/board.bin /tmp/b2.bin /tmp/b3.bin; do burn $f; look; done
configure ''; burn /tmp/o.bin
H="busctl tree --list xyz.openbmc_project.HwmonTempSensor"
w() { t=$EPOCHREALTIME; $1 $2 0 > /dev/null 2>&1 & until [ "$(bmc "$H" | grep -c temperature/QEMU)" = $3 ] || [ $SECONDS -gt 1500 ]; do :; done; echo "@@T $3 $(python3 -c "print(round($EPOCHREALTIME-$t,2))")"; wait; }
for i in $(seq 12); do w burn ~/openbmc-lab/board.bin 1; w burn /tmp/o.bin 0; done
echo "@@K one letter in the EEPROM"; python3 demo/mk.py /tmp/one.bin "QEMU Learn Board" oneletter; tools/fru /tmp/one.bin; raw /tmp/one.bin; look; bmc 'journalctl -b -o cat -u xyz.openbmc_project.FruDevice | tail -4'
echo "@@K language 1, checksum fixed"; python3 - <<'P'
import os; d = bytearray(open(os.path.expanduser('~/openbmc-lab/board.bin'), 'rb').read()); d[10] = 1
end = 8 + d[9] * 8; d[end - 1] = 0; d[end - 1] = -sum(d[8:end]) % 256; open('/tmp/lang.bin', 'wb').write(d)
P
tools/fru /tmp/lang.bin | head -3; burn /tmp/o.bin; bmc "busctl call xyz.openbmc_project.FruDevice /xyz/openbmc_project/FruDevice xyz.openbmc_project.FruDeviceManager WriteFru qyay 7 80 256 $(od -An -v -tu1 /tmp/lang.bin | tr -s ' \n' ' ')"; echo "WriteFru $?"; raw /tmp/lang.bin; look; bmc 'journalctl -b -o cat -u xyz.openbmc_project.FruDevice | tail -4'
