shellcheck scripts/accept-step14.sh scripts/build-image.sh && echo SHELLCHECK OK
python3 tests/test_learn_lm75.py; python3 tests/test_accept_step14.py 2>&1 | tail -5
sudo apt-get install -y -qq i2c-tools linux-modules-extra-$(uname -r) > /dev/null 2>&1; which i2cset
make -C learn-lm75 > /dev/null 2>&1; sudo modprobe i2c-stub chip_addr=0x4d; sudo modprobe i2c-dev; sudo insmod learn-lm75/learn-lm75.ko
B=0; sudo i2cset -y $B 0x4d 0 0x80f5 w; sudo i2cset -y $B 0x4d 1 0x61 b
echo learn-lm75 0x4d | sudo tee /sys/bus/i2c/devices/i2c-$B/new_device; cat /sys/bus/i2c/devices/$B-004d/hwmon/hwmon*/temp1_input; sudo i2cget -y -f $B 0x4d 1
