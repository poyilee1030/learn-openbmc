echo '@@BLOCK 0'
sudo apt install qemu-system-arm sshpass ipmitool curl jq
echo "@@EXIT $?"
echo '@@BLOCK 1'
scripts/boot-bmc.sh ~/openbmc-lab/obmc-phosphor-image-romulus.static.mtd -- bash /repo/demo/page/inner.sh
echo "@@EXIT $?"
echo '@@BLOCK 14'
scripts/accept-step03.sh qemu-system-arm \
  ~/openbmc-lab/obmc-phosphor-image-romulus.static.mtd
echo "@@EXIT $?"
