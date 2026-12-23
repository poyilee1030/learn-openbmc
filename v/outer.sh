echo '@@BLOCK 0'
unshare --user --map-root-user true; echo "結束碼 $?"
echo "@@EXIT $?"
echo '@@BLOCK 1'
sed "s|@OPENBMC@|$HOME/openbmc-lab/build/openbmc|" image/bitbake.apparmor \
  | sudo tee /etc/apparmor.d/openbmc-bitbake > /dev/null
sudo apparmor_parser -r /etc/apparmor.d/openbmc-bitbake
echo "@@EXIT $?"
echo '@@BLOCK 3'
sudo apt install git gcc g++ make file wget gawk diffstat bzip2 \
  cpio chrpath zstd lz4
echo "@@EXIT $?"
echo '@@BLOCK 4'
scripts/build-image.sh ~/openbmc-lab/build
echo "@@EXIT $?"
echo '@@BLOCK 5'
REPO=$PWD
cd ~/openbmc-lab/build/openbmc
. setup romulus
bitbake-layers show-appends phosphor-state-manager
bitbake-getvar -r phosphor-state-manager EXTRA_OEMESON
echo "@@EXIT $?"
echo '@@BLOCK 6'
sudo apt install squashfs-tools
"$REPO/tools/image-diff" ~/openbmc-lab/official.static.mtd \
  ~/openbmc-lab/build/romulus.static.mtd
echo "@@EXIT $?"
echo '@@BLOCK 7'
devtool modify phosphor-state-manager
git -C workspace/sources/phosphor-state-manager apply "$REPO/image/hello.patch"
git -C workspace/sources/phosphor-state-manager diff
echo "@@EXIT $?"
echo '@@BLOCK 8'
time bitbake obmc-phosphor-image
echo "@@EXIT $?"
echo '@@BLOCK 9'
"$REPO/scripts/boot-bmc.sh" \
  tmp/deploy/images/romulus/obmc-phosphor-image-romulus.static.mtd -- bash /home/runner/demo/v/inner.sh
echo "@@EXIT $?"
echo '@@BLOCK 12'
grep EXTERNALSRC workspace/appends/phosphor-state-manager_git.bbappend
echo "@@EXIT $?"
echo '@@BLOCK 13'
devtool reset phosphor-state-manager
echo "@@EXIT $?"
echo '@@BLOCK 14'
cd "$REPO"
scripts/build-image.sh -H ~/openbmc-lab/build > /dev/null
sudo apt install qemu-system-arm sshpass ipmitool curl
scripts/accept-step06.sh qemu-system-arm ~/openbmc-lab/official.static.mtd \
  ~/openbmc-lab/build/romulus.static.mtd \
  ~/openbmc-lab/build/romulus-hello.static.mtd 2> /dev/null
echo "@@EXIT $?"
echo '@@BLOCK 2'
sudo apparmor_parser -R /etc/apparmor.d/openbmc-bitbake
sudo rm /etc/apparmor.d/openbmc-bitbake
echo "@@EXIT $?"
