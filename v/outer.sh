echo '@@BLOCK 1'
sudo apt install qemu-system-arm sshpass curl g++ meson libgtest-dev
[ -d build ] || meson setup build threshold
meson compile -C build threshold-replay
scripts/boot-bmc.sh -M ast2600-evb \
  ~/openbmc-lab/build/evb-learn.static.mtd -- bash $HOME/demo/v/inner1.sh
echo "@@EXIT $?"
echo '@@BLOCK 14'
scripts/accept-step09.sh qemu-system-arm \
  ~/openbmc-lab/build/evb-learn.static.mtd 2> /dev/null
echo "@@EXIT $?"
