. demo/lib.sh
$B 'busctl --json=short monitor --match="type='"'error'"'" & sleep 150; kill $!' < /dev/null > /tmp/errors 2>&1 & M=$!
poll() { # 秒
  local end=$((SECONDS + $1)) n=0
  while [ $SECONDS -lt $end ]; do
    out=$(curl -sk -m 40 -u root:0penBmc -w '\n%{http_code}' https://127.0.0.1:2443/redfish/v1/Systems/system); n=$((n+1))
    [ "${out##*$'\n'}" = 200 ] || { echo "@@ $(date -u +%T.%N) $n"; echo "$out" | tail -60; }
    sleep 0.2
  done; echo "polled $n"
}
poll 30
bmc obmcutil poweron
poll 60
bmc 'journalctl -b --no-pager -o short-precise | grep -iE "host-state|State.Host" | tail -30; systemctl show xyz.openbmc_project.State.Host@0 -p NRestarts'
wait $M
echo "errors:"; sed 's/^/@E /' /tmp/errors | cut -c1-500 | tail -80
