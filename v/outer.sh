echo '@@BLOCK 0'
scripts/build-image.sh -L ~/openbmc-lab/build
echo "@@EXIT $?"
echo '@@BLOCK 1'
sudo apt install qemu-system-arm sshpass
cp ~/openbmc-lab/build/romulus-learn.static.mtd ~/openbmc-lab/flash.mtd
scripts/boot-bmc.sh -k ~/openbmc-lab/flash.mtd -- bash /home/runner/demo/v/inner1.sh
echo "@@EXIT $?"
echo '@@BLOCK 13'
scripts/boot-bmc.sh -k ~/openbmc-lab/flash.mtd -- bash /home/runner/demo/v/inner2.sh
echo "@@EXIT $?"
echo '@@BLOCK 15'
scripts/build-image.sh ~/openbmc-lab/build > /dev/null
sudo apt install ipmitool curl squashfs-tools
scripts/accept-step07.sh -c 5 qemu-system-arm \
  ~/openbmc-lab/build/romulus.static.mtd \
  ~/openbmc-lab/build/romulus-learn.static.mtd 2> /dev/null
echo "@@EXIT $?"
