. demo/lib.sh
bmc sync; sleep 2; n=$(tools/flash-replay $WRITE_LOG)
bmc busctl call $N $O $N Reset; m=$(tools/flash-replay $WRITE_LOG)
echo "$n $m" > range
# shell, without fsync: does the data reach the flash without waiting?
bmc 'echo hello-without-sync > /var/lib/x'; echo "write without sync: $(tools/flash-replay $WRITE_LOG)"
bmc 'cat /proc/mtd; cat /proc/mounts | head -20'
pkill -KILL -f "log.filename=$WRITE_LOG"; true
