echo '@@BLOCK 1'
BMC="sshpass -p 0penBmc ssh -p 2222 -o StrictHostKeyChecking=no"
BMC="$BMC -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR root@127.0.0.1"
bmc() { $BMC "cd /sys/bus/i2c/devices; $*" < /dev/null; }
bmc 'ls -d 8-*; cat 8-004d/name; for l in driver of_node; do readlink -f 8-004d/$l; done'
bmc 'cd 8-004d/of_node; for f in *; do echo "$f: $(hexdump -ve "1/1 \"%02x \"" $f)"; done; strings compatible'
echo "@@EXIT $?"
echo '@@BLOCK 2'
bmc i2cdetect -y 8 | sed -n '1p;6p'
bmc 'ls 7-002e; cat 7-002e/name; dmesg | grep -c 7-002e'
bmc i2cdetect -y 7 | sed -n '1p;4p'
echo "@@EXIT $?"
