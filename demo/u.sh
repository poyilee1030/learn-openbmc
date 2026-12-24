. demo/lib2.sh
H="cd $D/8-004d/hwmon/hwmon*"
b "while ! test -e $D/8-004d/hwmon; do sleep 1; done; cat $D/8-004d/name"; sleep 12
show() { b "$H && echo interval \$(cat update_interval) config \$(i2cget -f -y 8 0x4d 1)"; }
show
for v in 220 28 110 55 220; do echo "== write $v"; b "$H && echo $v > update_interval"; show; case $v in 28) s=0.5;; 55) s=0.25;; 110) s=0.125;; *) s=0.0625;; esac; tools/sensor-path --step $s 42.3; done
tools/sensor-path --step 0.0625 -10.3 127.99
echo "== restart the service"; b "systemctl reset-failed; systemctl restart xyz.openbmc_project.hwmontempsensor"; sleep 10; show; tools/sensor-path --step 0.0625 42.3
echo "== unbind/bind"; b "cd /sys/bus/i2c/drivers/lm75 && echo 8-004d > unbind; echo 8-004d > bind"; sleep 2; show
