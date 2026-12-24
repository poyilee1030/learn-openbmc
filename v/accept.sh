echo '@@BLOCK 10'
B=~/openbmc-lab/build
scripts/accept-step14.sh qemu-system-arm $B/evb-learn.static.mtd $B/evb-learn-lm75.static.mtd 2> /dev/null
echo "@@EXIT $?"
