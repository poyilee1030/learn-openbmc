echo '@@BLOCK 0'
sudo apt install qemu-system-arm sshpass curl
scripts/boot-bmc.sh -M ast2600-evb ~/openbmc-lab/build/evb-learn.static.mtd -- bash $HOME/demo/v/inner1.sh
echo "@@EXIT $?"
echo '@@BLOCK 6'
scripts/boot-bmc.sh -M ast2600-evb -e none ~/openbmc-lab/build/evb-no-lm75.static.mtd -- bash $HOME/demo/v/inner2.sh
echo "@@EXIT $?"
echo '@@BLOCK 10'
scripts/boot-bmc.sh -M ast2600-evb ~/openbmc-lab/build/evb-no-lm75.static.mtd -- bash $HOME/demo/v/inner3.sh
echo "@@EXIT $?"
echo '@@BLOCK 13'
scripts/boot-bmc.sh -M ast2600-evb ~/openbmc-lab/build/evb-tmp105.static.mtd -- bash $HOME/demo/v/inner4.sh
echo "@@EXIT $?"
