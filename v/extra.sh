#!/bin/bash
# 頁面上「另外錄的」輸出，和沒有給讀者跑的檢查。由 boot-bmc.sh -- 執行
bmc() { sshpass -p 0penBmc ssh -p 2222 -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR root@127.0.0.1 "$@" < /dev/null; }
N=io.github.poyilee1030.BootCounter; O=/io/github/poyilee1030/boot_counter; D=/usr/share/dbus-1/system.d
show() { bmc systemctl show boot-counter -p ActiveState -p Result -p NRestarts | paste -sd' '; }
reload() { bmc busctl call org.freedesktop.DBus /org/freedesktop/DBus org.freedesktop.DBus ReloadConfig; bmc systemctl reset-failed boot-counter; bmc systemctl restart boot-counter; echo "restart: $?"; show; bmc busctl get-property $N $O $N Count; }
echo "@@BLOCK limit"
for i in 1 2 3; do bmc 'kill -9 $(systemctl show boot-counter -p MainPID --value)'; sleep 4; done
bmc journalctl --no-pager -u boot-counter; echo "@@EXIT"
echo "@@BLOCK both"; reload; echo "@@EXIT"; sleep 5
echo "@@BLOCK only-openbmc"; bmc mv $D/$N.conf /tmp; reload; echo "@@EXIT"; sleep 5
echo "@@BLOCK only-own"; bmc "mv /tmp/$N.conf $D; mv $D/org.openbmc.conf /tmp"; reload; echo "@@EXIT"; sleep 5
echo "@@BLOCK neither"; bmc mv $D/$N.conf /tmp; reload; bmc journalctl --no-pager -u boot-counter -n 8; echo "@@EXIT"
bmc "cat /tmp/$N.conf > /dev/null"
true
