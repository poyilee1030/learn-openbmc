echo '@@BLOCK 0'
sudo apt install qemu-system-arm sshpass
scripts/boot-bmc.sh -M ast2600-evb ~/openbmc-lab/build/evb-learn.static.mtd -- bash $HOME/demo/v/inner1.sh
echo "@@EXIT $?"
echo '@@BLOCK 10'
cp ~/openbmc-lab/build/evb-learn.static.mtd ~/openbmc-lab/flash.mtd
for i in 1 2 3; do
  scripts/boot-bmc.sh -k -M ast2600-evb ~/openbmc-lab/flash.mtd -- bash -c '
    tools/boot-timeline | grep "^Ready"
    tools/bmc-analyze blame | grep dropbearkey' | grep '^Ready  \|dropbearkey'
done
echo "@@EXIT $?"
