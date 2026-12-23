echo '@@BLOCK 14'
sshpass -p 0penBmc ssh -n -p 2222 -o StrictHostKeyChecking=no \
  -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR root@127.0.0.1 \
  'ls /var/lib/boot-counter; cat /var/lib/boot-counter/count'
exit
echo "@@EXIT $?"
