echo '@@BLOCK 0'
mkdir -p ~/openbmc-lab
tools/fru -o ~/openbmc-lab/board.bin
od -A d -t x1z -v ~/openbmc-lab/board.bin | head -n 9
tools/fru ~/openbmc-lab/board.bin
echo "@@EXIT $?"
echo '@@BLOCK 1'
tools/fru -o /tmp/version1.bin PRODUCT_VERSION=1
echo "@@EXIT $?"
echo '@@BLOCK 3'
sudo apt install qemu-system-arm sshpass curl
scripts/boot-bmc.sh -M ast2600-evb -e none \
  ~/openbmc-lab/build/evb-learn.static.mtd -- bash $HOME/demo/v/inner1.sh
echo "@@EXIT $?"
echo '@@BLOCK 11'
scripts/boot-bmc.sh -M ast2600-evb \
  ~/openbmc-lab/build/evb-learn.static.mtd -- tools/sensor-path 42
echo "@@EXIT $?"
echo '@@BLOCK 12'
scripts/accept-step10.sh qemu-system-arm \
  ~/openbmc-lab/build/evb-learn.static.mtd 2> /dev/null
echo "@@EXIT $?"
