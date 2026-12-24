echo '@@BLOCK 1'
tools/boot-timeline
echo "@@EXIT $?"
echo '@@BLOCK 2'
cp $BMC_CONSOLE ~/openbmc-lab/boot.log
tools/boot-timeline ~/openbmc-lab/boot.log | tail -n 2
echo "@@EXIT $?"
echo '@@BLOCK 3'
grep -aE 'U-Boot (SPL )?20|Starting kernel|Run /init|systemd 2|login: ' $BMC_CONSOLE |
  cat -v | cut -c 1-100
echo "@@EXIT $?"
echo '@@BLOCK 4'
BMC="sshpass -p 0penBmc ssh -p 2222 -o StrictHostKeyChecking=no"
BMC="$BMC -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR root@127.0.0.1"
bmc() { $BMC "$@" < /dev/null; }
tick() {
  echo "你的電腦 $(date +%s.%N | cut -c 7-13)   BMC $(bmc cat /proc/uptime | cut -d' ' -f1)"
}
tick; sleep 60; tick
bmc dmesg | grep 'arch_timer: cp15'
echo "@@EXIT $?"
echo '@@BLOCK 5'
bmc 'cat /proc/mtd; grep -E " (/|/run/initramfs/r.) " /proc/mounts' | cut -c 1-100
echo "@@EXIT $?"
echo '@@BLOCK 6'
tools/bmc-analyze blame | head -n 8
echo "@@EXIT $?"
echo '@@BLOCK 7'
tools/bmc-analyze critical-chain
echo "@@EXIT $?"
echo '@@BLOCK 8'
for s in dropbearkey xyz.openbmc_project.User.Manager; do
  bmc systemctl show $s -p Id,CPUUsageNSec
done
echo "@@EXIT $?"
echo '@@BLOCK 9'
tools/bmc-analyze plot > ~/openbmc-lab/boot.svg
echo "@@EXIT $?"
