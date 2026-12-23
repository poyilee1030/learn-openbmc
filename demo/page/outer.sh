echo '@@BLOCK 0'
sudo apt install qemu-system-arm sshpass ipmitool curl jq
echo "@@EXIT $?"
echo '@@BLOCK 1'
scripts/boot-bmc.sh ~/openbmc-lab/obmc-phosphor-image-romulus.static.mtd -- bash demo/page/inner.sh
echo "@@EXIT $?"
echo '@@BLOCK 16'
scripts/accept-step04.sh qemu-system-arm \
  ~/openbmc-lab/obmc-phosphor-image-romulus.static.mtd
echo "@@EXIT $?"
