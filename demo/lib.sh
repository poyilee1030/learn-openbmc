bmc() { sshpass -p 0penBmc ssh -F /dev/null -p 2222 -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR -o PubkeyAuthentication=no root@127.0.0.1 "$@" < /dev/null; }
rf() { curl -sk -m 60 -u root:0penBmc "https://127.0.0.1:2443$1"; }
h() { echo; echo "##### $*"; }
# mon <busctl args>: start monitor on BMC in background, output to local file $OUT; stop with monstop
mon() { mkfifo /tmp/ctl.$$ 2>/dev/null; sshpass -p 0penBmc ssh -F /dev/null -p 2222 -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR -o PubkeyAuthentication=no root@127.0.0.1 "busctl monitor $* & M=\$!; cat > /dev/null; kill \$M" < /tmp/ctl.$$ > "$OUT" 2> "$OUT.err" & MP=$!; exec 9> /tmp/ctl.$$; for i in $(seq 50); do grep -q . "$OUT.err" && break; sleep .2; done; sleep .3; }
monstop() { sleep .5; exec 9>&-; wait $MP; }
