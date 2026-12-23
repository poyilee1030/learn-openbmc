. demo/lib.sh
json "$W,$C"
cat > lat.py <<'P'
import sys,time,subprocess,os,importlib.machinery,importlib.util,threading,json
l=importlib.machinery.SourceFileLoader("sp","tools/sensor-path"); s=importlib.util.spec_from_loader("sp",l); m=importlib.util.module_from_spec(s); l.exec_module(m)
SSH="sshpass -p 0penBmc ssh -p 2222 -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR root@127.0.0.1".split()
P="/xyz/openbmc_project/sensors/temperature/QEMU_Temp"
got=[]
def mon():
    for line in subprocess.Popen([*SSH,f"busctl --json=short monitor --match \"type='signal',path='{P}'\""],stdout=subprocess.PIPE,text=True).stdout:
        d=json.loads(line); got.append((time.time(),d.get("timestamp-realtime"),d["member"],d["payload"]["data"]))
cpu=[]
def top():
    # every 0.5 s: BMC time, all processes' utime+stime
    c="while :; do echo \"T $(cat /proc/uptime) $(date +%s.%N)\"; for f in /proc/[0-9]*/stat; do read -r l < $f && echo \"$l\"; done 2>/dev/null; sleep 0.4; done"
    cur=None
    for line in subprocess.Popen([*SSH,c],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True).stdout:
        if line.startswith("T "): cur={}; cpu.append((time.time(),line.split()[1:],cur))
        elif cur is not None and ")" in line:
            a,b=line.rsplit(")",1); f=b.split(); cur[a]=int(f[11])+int(f[12])
if sys.argv[1]=="top": threading.Thread(target=top,daemon=True).start()
threading.Thread(target=mon,daemon=True).start(); time.sleep(8)
q=m.Qemu(os.environ["BMC_QMP"]); r=m.Redfish(2443,"0penBmc")
import random
slow=[]
for i in range(int(sys.argv[2])):
    v=random.randrange(20,70)+(i%2)*0.5; time.sleep(random.random()*0.7); n=len(got); t=time.time(); q.set(v)
    while not any(g[2]=="PropertiesChanged" and g[3][1].get("Value",{}).get("data")==v for g in got[n:]):
        time.sleep(0.005)
        if time.time()-t>20: print("timeout"); break
    a=time.time()-t; t2=time.time(); r.read(); b=time.time()-t2
    slow.append((a,b,t))
    if a>1: 
        print(f"@L slow {i} dbus {a:.2f} redfish-read {b:.2f} at {t:.2f}")
        w=[c for c in cpu if t-1<c[0]<t+a+0.5]
        for x,y in zip(w,w[1:]):
            d={k:y[2][k]-x[2].get(k,0) for k in y[2]}; print(f"@L   {y[0]-t:.2f} up {y[1]} "+", ".join(f"{k} {v}" for k,v in sorted(d.items(),key=lambda z:-z[1])[:6] if v))
A=sorted(s[0] for s in slow); B=sorted(s[1] for s in slow); print("@L", sys.argv, "dbus median",A[len(A)//2],"max",A[-5:],"redfish read median",B[len(B)//2],"max",B[-5:])
print("@L slow at", [round(s[2]-slow[0][2],1) for s in slow if s[0]>1])
P
date; python3 lat.py top 150; python3 lat.py none 150; bmc "journalctl -b --no-pager -o short-precise | tail -60; systemctl list-timers --no-pager; ps | head -80"
