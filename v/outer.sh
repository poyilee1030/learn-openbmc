echo '@@BLOCK 0'
sudo apt install qemu-system-arm sshpass curl ipmitool
scripts/boot-bmc.sh -M ast2600-evb ~/openbmc-lab/build/learn-board.static.mtd -- bash $HOME/demo/v/inner1.sh
echo "@@EXIT $?"
