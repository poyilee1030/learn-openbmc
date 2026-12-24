#!/bin/bash
# explore.sh QEMU IMAGE MACHINE N
mkdir -p ~/w/bin; cp ~/demo/demo/sshpass ~/w/bin; chmod +x ~/w/bin/sshpass ~/demo/demo/*.sh
grep -m1 'model name' /proc/cpuinfo; strings $1 | grep -c logtimestamp
for i in $(seq $4); do
  O=~/w/out/$i; mkdir -p $O; export TMPDIR=/tmp
  mv /tmp/tmp.* ~/w/ 2>/dev/null
  python3 ~/demo/demo/stamp.py $O/console & P=$!
  date +%s.%N > $O/start
  SSHLOG=$O/ssh PATH=~/w/bin:$PATH scripts/boot-bmc.sh -M $3 -q $1 $2 -- ~/demo/demo/inside.sh $O $i | tee $O/boot
  kill $P
done
head -40 ~/w/out/1/misc; cat ~/w/out/1/analyze
cd ~/w/out; tar cJf - . | base64 -w 3000 | sed 's/^/@@T /'
