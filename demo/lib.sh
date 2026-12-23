bmc() { sshpass -p 0penBmc ssh -F /dev/null -p 2222 -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR -o PubkeyAuthentication=no -o ConnectTimeout=10 root@127.0.0.1 "$@" < /dev/null; }
N=io.github.poyilee1030.BootCounter; O=/io/github/poyilee1030/boot_counter
count() { bmc busctl get-property $N $O $N Count; }
wait_ready() { local i; for i in $(seq 100); do bmc obmcutil state 2>/dev/null | grep -q 'BMCState.Ready' && return; sleep 1; done; echo "NOT READY"; }
x() { echo "\$ $*"; bmc "$@"; echo "[$?]"; }
