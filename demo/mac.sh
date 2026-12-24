. demo/lib.sh
bmc 'cat /sys/class/net/eth0/address /sys/class/net/eth0/addr_assign_type; dmesg | grep -i "mac addr\|ftgmac"; journalctl -b --no-pager | grep -i "MAC" | head -n 5 | cut -c1-160'
