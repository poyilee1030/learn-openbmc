. demo/lib.sh
W2='{"Direction":"greater than","Hysteresis":2,"Name":"second warning","Severity":0,"Value":85}'
tools/sensor-path 42
st() { bmc "systemctl show $H -p ActiveState,SubState,Result,NRestarts,ExecMainStatus; systemctl cat $H | grep -E 'Restart|Limit|Type'; journalctl -b --no-pager -o short-monotonic -u $H | tail -$1; ls -la /var/lib/systemd/coredump 2>&1 | tail -3; coredumpctl --no-pager 2>&1 | tail -3"; rf $S | tail -12; rf /redfish/v1/Chassis/QEMU_Board/Sensors | tail -9; }
printf '{"Exposes":[{"Address":"0x4d","Bus":8,"Name":"QEMU Temp","Thresholds":[%s],"Type":"TMP75"}],"Name":"QEMU Board","Probe":"TRUE","Type":"Board"}' "$W,$W2" | bmc "cat > $F; systemctl stop $E; rm -f $C1; systemctl reset-failed; systemctl start $E $H"
for i in 5 15 40; do sleep $i; echo "### twice after $i more seconds"; st 25; done
bmc "systemctl --failed --no-pager; obmcutil state"
SEV7='{"Direction":"greater than","Hysteresis":2,"Name":"severity 7","Severity":7,"Value":80}'
json "$SEV7,$C"; cd repo; meson setup build threshold >/dev/null; meson compile -C build threshold-replay | tail -1; echo "### severity 7"; tools/alarm-trace 85 95 70; echo "exit $?"
cd ..; json "$W,$C"; cd repo; echo "### spikes"
for w in 0.05 0.1 0.25 0.5 0.75 1; do n=0; for i in $(seq 15); do o=$(tools/alarm-trace 70 95:$w 70 | grep -o "D-Bus [0-9]* 個"); [ "$o" = "D-Bus 0 個" ] || n=$((n+1)); done; echo "@S hold $w seen $n of 15"; done
tools/alarm-trace 70 95:0.1 70; tools/alarm-trace 70 95:1 70
echo "### restart in the band"; tools/alarm-trace 85 79; bmc "systemctl reset-failed; systemctl restart $H"; sleep 5; cd ..; alarms
