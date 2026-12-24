#!/bin/bash
# first.sh QEMU IMAGE MACHINE ROUNDS : after the first boot, take back one thing at a time that only a first boot does, and time the next boot
grep -m1 'model name' /proc/cpuinfo
[ $3 = ast2600-evb ] && export SPL= || export SPL=--no-spl
C=/run/initramfs/rw/cow
S="rm -rf $C/var/lib/systemd"; E="cd $C/etc && ls -A | grep -v '^dropbear$' | xargs rm -rf"
declare -A DEL=( [again]=: [clock]="rm -rf $C/var/lib/systemd/timesync/clock $C/var/lib/systemd/timers/*" [varsys]="$S" [etc]="$E" [both]="$S; $E" [keys]="rm -f $C/etc/dropbear/*_host_key" [all]="rm -rf $C/*" )
STEPS="fresh again clock varsys etc both keys all"
for i in $(seq $4); do
  cp $2 ~/w.mtd; chmod u+w ~/w.mtd; set -- "$@"
  L=($STEPS)
  for n in ${!L[@]}; do
    c=${L[n]}; next=${L[n+1]}; O=~/out/$i-$c; mkdir -p $O
    scripts/boot-bmc.sh -k -M $3 -q $1 ~/w.mtd -- ~/demo/demo/first2_in.sh $O "${DEL[$next]-:}" > $O/boot 2>&1
    echo "== $i-$c"; grep "登入提示\|^multi-user\|^Ready" $O/timeline; cat $O/facts
  done
done
