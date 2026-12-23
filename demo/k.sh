. demo/lib.sh
SEV7='{"Direction":"greater than","Hysteresis":2,"Name":"severity 7","Severity":7,"Value":80}'
DIR='{"Direction":"above","Hysteresis":2,"Name":"direction","Severity":0,"Value":80}'
SHUT='{"Direction":"greater than","Hysteresis":2,"Name":"shutdown","Severity":4,"Value":80}'
echo "### spikes at random moments"
cat > spike.py <<'P'
import importlib.machinery,importlib.util,os,random,time
l=importlib.machinery.SourceFileLoader("at","tools/alarm-trace"); s=importlib.util.spec_from_loader("at",l); m=importlib.util.module_from_spec(s); l.exec_module(m)
e=m.Events("0penBmc"); q=m.sensor_path.Qemu(os.environ["BMC_QMP"])
while not e.values: q.set(60); time.sleep(1); q.set(70); time.sleep(1)
for w in (0.1,0.25,0.5,0.75,1):
    seen=0
    for i in range(20):
        q.set(70); time.sleep(1.5+random.random()/2); n=len(e.heard); q.set(95); time.sleep(w); q.set(70); time.sleep(1.2); seen+=len(e.heard)>n
    print(f"@K hold {w} seen {seen} of 20",flush=True)
P
python3 spike.py
for c in "$SEV7,$C" "$DIR,$C" "$SHUT"; do json "$c"; echo "### $c"; tools/alarm-trace 85 70; bmc "journalctl -b --no-pager -u $H --since -60s | grep -v 'SpecialMode\|systemd' | tail -4"; tools/sensor-path 85 > /dev/null; bmc "busctl introspect --no-pager $D $P | grep Alarm"; rf $S | grep Health; done
