#!/bin/bash
. demo/lib.sh
x systemctl status boot-counter --no-pager
x systemctl show boot-counter -p Type -p BusName -p MainPID -p NRestarts -p StateDirectory -p ActiveState -p ExecMainStartTimestampMonotonic -p ActiveEnterTimestampMonotonic -p RestartUSec -p StartLimitBurst -p StartLimitIntervalUSec -p MemoryCurrent
x busctl introspect $N $O $N
x cat /var/lib/boot-counter/count
x cat /proc/sys/kernel/random/boot_id
x "mount | grep -E 'overlay|cow|jffs2|squashfs'"
x df -h /
x ls -la /run/initramfs/rw/cow/var/lib/ /run/initramfs/rw/cow/var/lib/boot-counter
x cat /run/initramfs/whitelist
x ls /usr/share/dbus-1/system.d
x cat /usr/share/dbus-1/system.d/org.openbmc.conf
x "ps | grep -E 'dbus|boot-counter'"
x "journalctl --no-pager -u boot-counter"
x "ls -l /etc/systemd/system/multi-user.target.wants/boot-counter.service"
x busctl call xyz.openbmc_project.ObjectMapper /xyz/openbmc_project/object_mapper xyz.openbmc_project.ObjectMapper GetObject sas $O 0
echo "== reboot twice"
for i in 1 2; do
  id=$(bmc cat /proc/sys/kernel/random/boot_id); t=$SECONDS
  bmc reboot; echo "reboot [$?]"
  while true; do n=$(bmc cat /proc/sys/kernel/random/boot_id 2>/dev/null); [ -n "$n" ] && [ "$n" != "$id" ] && break; sleep 1; done
  echo "ssh back after $((SECONDS-t))"; echo "count at once: $(count 2>&1)"; wait_ready; echo "ready after $((SECONDS-t))"; count; bmc cat /var/lib/boot-counter/count; bmc date
done
echo "== kill -9"
show() { bmc systemctl show boot-counter -p MainPID -p NRestarts -p ActiveState -p SubState -p Result | paste -sd' '; }
show
for i in 1 2 3 4; do bmc 'kill -9 $(systemctl show boot-counter -p MainPID --value)'; echo "killed [$?]"; show; sleep 3; show; count; done
x "journalctl --no-pager -u boot-counter -n 30"
x systemctl start boot-counter; show
x systemctl reset-failed boot-counter; x systemctl start boot-counter; show; count
echo "== takeover"; sleep 31
bmc "nohup /usr/bin/boot-counter /tmp/other > /tmp/log 2>&1 & sleep 2; echo started"
show; bmc busctl status $N | grep -E 'PID|CommandLine|Unit'; count
bmc 'ps | grep boot-counter'
bmc busctl call $N $O $N Reset; bmc cat /tmp/other /var/lib/boot-counter/count
bmc 'kill $(pidof boot-counter | tr " " "\n" | while read p; do grep -q other /proc/$p/cmdline && echo $p; done)'; sleep 3
show; bmc busctl status $N 2>&1 | head -3; count; sleep 3; show
x "journalctl --no-pager -u boot-counter -n 12"
echo "== policy"
sleep 31; bmc systemctl reset-failed boot-counter; bmc systemctl restart boot-counter; show
D=/usr/share/dbus-1/system.d
bmc "mv $D/org.openbmc.conf /tmp/; busctl call org.freedesktop.DBus /org/freedesktop/DBus org.freedesktop.DBus ReloadConfig"; echo "only ours"
bmc systemctl reset-failed boot-counter; bmc systemctl restart boot-counter; echo "[$?]"; show; count
bmc "mv $D/$N.conf /tmp/; busctl call org.freedesktop.DBus /org/freedesktop/DBus org.freedesktop.DBus ReloadConfig"; echo "neither"
bmc systemctl reset-failed boot-counter; time bmc systemctl restart boot-counter; echo "[$?]"; show; count
x "journalctl --no-pager -u boot-counter -n 12"
true
