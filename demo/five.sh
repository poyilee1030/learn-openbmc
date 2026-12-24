. demo/lib.sh
export BMC_PASSWORD=0penBmc
poll() { # 秒
  local end=$((SECONDS + $1)) n=0
  while [ $SECONDS -lt $end ]; do
    out=$(tools/redfish-trace /redfish/v1/Systems/system); n=$((n+1))
    if ! grep -q '回 200' <<< "$out"; then echo "@@ $(date +%T.%N) $n"; grep -E '回 [0-9]+，|失敗|沒有回答' <<< "$out"; curl -sk -u root:0penBmc https://127.0.0.1:2443/redfish/v1/Systems/system -o /dev/null -w '%{http_code}\n'; fi
  done; echo "polled $n"
}
poll 50
bmc obmcutil poweron
poll 60
bmc 'journalctl -b --no-pager -u bmcweb | tail -30; systemctl --failed --no-pager; journalctl -b --no-pager | grep -iE "power-start|chassis|Quiesce" | tail -40; obmcutil state'
