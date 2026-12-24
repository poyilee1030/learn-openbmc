echo '@@BLOCK 11'
scripts/accept-step12.sh qemu-system-arm \
  ~/openbmc-lab/build/evb-learn.static.mtd 2> /dev/null
echo "@@EXIT $?"
