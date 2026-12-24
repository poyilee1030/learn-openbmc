echo '@@BLOCK 2'
cd ~/openbmc-lab/build/openbmc
. ./oe-init-build-env build/learn-board > /dev/null
for v in MACHINE KERNEL_DEVICETREE MACHINEOVERRIDES FLASH_SIZE; do
    echo "$v = $(bitbake-getvar --value $v 2> /dev/null | tail -n 1)"
done
bitbake-layers show-appends phosphor-state-manager 2> /dev/null | grep learn
echo "@@EXIT $?"
