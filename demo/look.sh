. demo/lib.sh
export BMC_PASSWORD=0penBmc
sleep 40
bmc 'cat /etc/os-release; hostname; cat /proc/device-tree/model; echo; cat /etc/fw_env.config; ls /dev | grep -vE "tty|ram|loop" | xargs'
bmc 'for d in /sys/bus/i2c/devices/*; do echo "$d $(cat $d/name) $(cat $d/modalias 2>/dev/null)"; done; ls /sys/class/net; cat /proc/mtd'
bmc 'systemctl list-units --no-pager --no-legend --type=service --all; systemctl list-jobs --no-pager'
bmc 'dmesg'
bmc 'busctl tree --list xyz.openbmc_project.EntityManager; busctl list --no-pager | grep -v "^:"'
tools/redfish-trace -v
for p in Systems Systems/system Chassis Chassis/chassis Chassis/QEMU_Board Managers/bmc; do echo "== $p"; curl -sk -u root:0penBmc https://127.0.0.1:2443/redfish/v1/$p; done
tools/bmc-status -v
tools/bmc-analyze critical-chain; tools/bmc-analyze blame | head -40
