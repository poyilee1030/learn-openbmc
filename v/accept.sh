echo '@@BLOCK 16'
B=~/openbmc-lab/build
scripts/accept-step13.sh qemu-system-arm $B/evb-learn.static.mtd \
  $B/evb-no-lm75.static.mtd $B/evb-tmp105.static.mtd 2> /dev/null
echo "@@EXIT $?"
