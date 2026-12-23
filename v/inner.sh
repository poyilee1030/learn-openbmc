echo '@@BLOCK 10'
bmc() {
  sshpass -p 0penBmc ssh -p 2222 -o StrictHostKeyChecking=no \
    -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR root@127.0.0.1 "$@"
}
bmc journalctl --no-pager -u xyz.openbmc_project.State.BMC.service
echo "@@EXIT $?"
echo '@@BLOCK 11'
exit
echo "@@EXIT $?"
