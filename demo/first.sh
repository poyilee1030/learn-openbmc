#!/bin/bash
# first.sh QEMU IMAGE MACHINE ROUNDS : after the first boot, take back one thing at a time that only a first boot does, and time the next boot
grep -m1 'model name' /proc/cpuinfo
[ $3 = ast2600-evb ] && export SPL= || export SPL=--no-spl
C=/run/initramfs/rw/cow
declare -A DEL=( [again]=: [rotate]="rm -f $C/var/lib/systemd/timers/* $C/var/lib/logrotate.status" [update]="rm -f $C/etc/.updated $C/var/.updated $C/etc/machine-id $C/etc/udev/hwdb.bin" [state]="cd $C/var/lib && ls -A | grep -v '^systemd$\|^logrotate' | xargs rm -rf" [keys]="rm -f $C/etc/dropbear/*_host_key" [all]="rm -rf $C/*" )
STEPS="fresh again rotate update state keys all"
for i in $(seq $4); do
  cp $2 ~/w.mtd; chmod u+w ~/w.mtd; set -- "$@"
  L=($STEPS)
  for n in ${!L[@]}; do
    c=${L[n]}; next=${L[n+1]}; O=~/out/$i-$c; mkdir -p $O
    scripts/boot-bmc.sh -k -M $3 -q $1 ~/w.mtd -- ~/demo/demo/first_in.sh $O "${DEL[$next]-:}" > $O/boot 2>&1
    echo "== $i-$c"; grep "登入提示\|^multi-user\|^Ready" $O/timeline; cat $O/facts
  done
done
