B="sshpass -p 0penBmc ssh -p 2222 -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR root@127.0.0.1"
bmc() { echo "--- $*"; $B "$*" < /dev/null 2>&1; echo "(exit $?)"; }
