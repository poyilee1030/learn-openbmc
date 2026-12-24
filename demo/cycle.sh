#!/bin/bash
# cycle.sh QEMU IMAGE MACHINE N : each round boots one flash three times: fresh, again, again after its host keys were deleted
mkdir -p ~/w/bin; cp ~/demo/demo/sshpass ~/w/bin; chmod +x ~/w/bin/sshpass ~/demo/demo/*.sh
grep -m1 'model name' /proc/cpuinfo
for i in $(seq $4); do
  cp $2 ~/w/flash.mtd
  for k in 1fresh 2again 3nokeys; do
  O=~/w/out/$i-$k; mkdir -p $O
  mv /tmp/tmp.* ~/w/ 2>/dev/null
  python3 ~/demo/demo/stamp.py $O/console & P=$!
  date +%s.%N > $O/start
  next=no; [ $k != 2again ] || next=keyless
  SSHLOG=$O/ssh PATH=~/w/bin:$PATH scripts/boot-bmc.sh -k -M $3 -q $1 ~/w/flash.mtd -- ~/demo/demo/cycle_in.sh $O $i $next > $O/boot 2>&1; tail -n 12 $O/boot
  kill $P; echo "== $i $k"; cat $O/facts
  done
done
cd ~/w/out; tar cJf - . | base64 -w 3000 | sed 's/^/@@T /'
