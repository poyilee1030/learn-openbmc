. demo/lib.sh
W0='{"Direction":"greater than","Name":"upper non critical","Severity":0,"Value":80}'
C0='{"Direction":"greater than","Name":"upper critical","Severity":1,"Value":90}'
W2='{"Direction":"greater than","Hysteresis":2,"Name":"second warning","Severity":0,"Value":85}'
NOVAL='{"Direction":"greater than","Hysteresis":2,"Name":"no value","Severity":0}'
SEV7='{"Direction":"greater than","Hysteresis":2,"Name":"severity 7","Severity":7,"Value":80}'
DIR='{"Direction":"above","Hysteresis":2,"Name":"direction","Severity":0,"Value":80}'
NEG='{"Direction":"greater than","Hysteresis":-2,"Name":"negative","Severity":0,"Value":80}'
TXT='{"Direction":"greater than","Hysteresis":2,"Name":"text","Severity":0,"Value":"hot"}'
tools/sensor-path 42
echo "### no hysteresis"; json "$W0,$C0"; curve 80 78 77.5 77 90 88 87.5 87 70
echo "### two warnings"; json "$W,$W2"; mon 25 & sleep 4; curve 81 86 81 70; wait
echo "### no value first"; json "$NOVAL,$C"; bmc "busctl introspect --no-pager $D $P | grep Threshold"; curve 95 70; bmc "journalctl -b --no-pager -u $H -u $E | tail -5"
echo "### no value last"; json "$C,$NOVAL"; bmc "busctl introspect --no-pager $D $P | grep Threshold"; curve 95 70
echo "### severity 7"; json "$SEV7,$C"; bmc "busctl introspect --no-pager $D $P | grep Threshold"; curve 85 95 70
echo "### direction"; json "$DIR,$C"; bmc "busctl introspect --no-pager $D $P | grep Threshold"; curve 85 95 70
echo "### negative"; json "$NEG,$C"; mon 14 & sleep 4; curve 81 70; wait
echo "### text"; json "$C,$TXT"; bmc "busctl introspect --no-pager $D $P | grep Threshold; journalctl -b --no-pager -u $H -u $E | tail -12; systemctl is-active $H"; curve 95 70
echo "### spikes"; json "$W,$C"
cat > spike.py <<'P'
import sys,time,subprocess,os,importlib.machinery,importlib.util
l=importlib.machinery.SourceFileLoader("sp","tools/sensor-path"); s=importlib.util.spec_from_loader("sp",l); m=importlib.util.module_from_spec(s); l.exec_module(m)
q=m.Qemu(os.environ["BMC_QMP"])
for w in (0.05,0.1,0.25,0.5,0.75):
    for i in range(20):
        q.set(70); time.sleep(1.13+i*0.05); print("spike",w,time.time(),flush=True); q.set(95); time.sleep(w); q.set(70)
    time.sleep(2)
P
mon 170 > spike.log & sleep 4; python3 spike.py; wait; echo; python3 - <<'P'
import json
for l in open("spike.log"):
    d=json.loads(l)
    print("@S", d.get("timestamp-realtime"), d["member"], json.dumps(d["payload"]["data"])[:150])
P
