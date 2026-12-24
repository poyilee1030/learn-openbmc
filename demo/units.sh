. demo/lib.sh
tools/boot-timeline | grep -E '^(kernel|initramfs|systemd|登入|multi|Ready)'
$B 'systemctl show "*" --all -p Id,InactiveExitTimestampMonotonic,ActiveEnterTimestampMonotonic,ExecMainPID; echo; cat /proc/stat | head -1; ls /lib/modules/*/ | wc -l; grep -c . /proc/modules; cat /proc/sys/kernel/modprobe' < /dev/null 2>&1 | awk -F= '/^Id=/{i=$2} /^InactiveExit/{a=$2} /^ActiveEnter/{b=$2} /^ExecMainPID/{p=$2} /^$/{if(a>0)printf "@U %s %.2f %.2f\n",i,a/1e6,b/1e6; a=0;b=0;i="";p=""} !/=/&&!/^$/{print "@X " $0}'
