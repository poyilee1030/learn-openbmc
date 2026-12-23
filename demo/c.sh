. demo/lib.sh
x "ls -l /var/lib/a* /var/lib/b*"; x "cat /var/lib/a"; x "cat /var/lib/b"; count; x cat /var/lib/boot-counter/count; x "dmesg | grep -i jffs2"
true
