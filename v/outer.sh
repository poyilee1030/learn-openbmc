echo '@@BLOCK 0'
echo skip
echo "@@EXIT $?"
echo '@@BLOCK 1'
sudo apt install qemu-system-arm sshpass curl netcat-openbsd
scripts/boot-bmc.sh -M ast2600-evb \
  ~/openbmc-lab/build/evb-learn.static.mtd -- bash /home/runner/demo/v/inner1.sh
echo "@@EXIT $?"
echo '@@BLOCK 10'
scripts/accept-step08.sh qemu-system-arm \
  ~/openbmc-lab/build/evb-learn.static.mtd 2> /dev/null
echo "@@EXIT $?"
