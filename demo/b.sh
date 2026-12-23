#!/bin/bash
. demo/lib.sh
bmc sync; sleep 2
ls -l $WRITE_LOG; python3 demo/entries.py $WRITE_LOG 999999
n=$(python3 demo/entries.py $WRITE_LOG 999999 | sed -n 's/^entries \([0-9]*\).*/\1/p')
sleep 5; m=$(python3 demo/entries.py $WRITE_LOG 999999 | sed -n 's/^entries \([0-9]*\).*/\1/p'); echo "idle 5s: $n -> $m"
bmc busctl call $N $O $N Reset; echo "reset [$?]"
python3 demo/entries.py $WRITE_LOG $m
sleep 8; echo later; python3 demo/entries.py $WRITE_LOG $m
echo "== no fsync"
bmc 'echo old > /var/lib/a; echo old > /var/lib/b; sync'
bmc 'cd /var/lib; echo "a very new content" > a.tmp; mv a.tmp a; echo "a very new content" > b.tmp; sync b.tmp; mv b.tmp b; cat a b'
pkill -KILL -f "log.filename=$WRITE_LOG"; echo "power cut [$?]"
true
