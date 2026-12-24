set -x
uname -r; ls /usr/src; ls /usr/src/*/scripts/checkpatch.pl
time make -C learn-lm75 W=1
/sbin/modinfo learn-lm75/learn-lm75.ko
perl /usr/src/linux-headers-*/scripts/checkpatch.pl --no-tree -f learn-lm75/*.[ch] learn-lm75/Makefile | tail -30
sudo apt-get install -y -qq linux-modules-extra-$(uname -r) i2c-tools > /dev/null 2>&1
sudo modprobe i2c-stub chip_addr=0x4d,0x4e && sudo modprobe i2c-dev
sudo insmod learn-lm75/learn-lm75.ko; lsmod | grep learn
BUS=$(grep -l "SMBus stub" /sys/bus/i2c/devices/i2c-*/name | sed 's/.*i2c-\([0-9]*\).*/\1/'); echo bus $BUS
sudo i2cset -y $BUS 0x4d 0 0x80f5 w; sudo i2cset -y $BUS 0x4d 1 0x01 b
echo learn-lm75 0x4d | sudo tee /sys/bus/i2c/devices/i2c-$BUS/new_device
cd /sys/bus/i2c/devices/$BUS-004d/hwmon/hwmon*; ls; cat name temp1_input
sudo i2cget -y -f $BUS 0x4d 1
echo 80250 | sudo tee temp1_max; cat temp1_max; sudo i2cget -y -f $BUS 0x4d 3 w
echo 5 | sudo tee temp1_input
cd /; sudo rmmod learn_lm75; ls /sys/bus/i2c/devices/$BUS-004d/; sudo dmesg | tail -8
