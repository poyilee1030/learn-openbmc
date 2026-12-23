bmc() { sshpass -p 0penBmc ssh -F /dev/null -p 2222 -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR -o PubkeyAuthentication=no root@127.0.0.1 "$@" < /dev/null; }
rf() { curl -sk -m 60 -u root:0penBmc "https://127.0.0.1:2443$1"; }
h() { echo; echo "##### $*"; }
