. demo/lib.sh
cat > lat2.py <<'P'
import sys,time,subprocess,os,importlib.machinery,importlib.util,threading,json,random
l=importlib.machinery.SourceFileLoader("sp","tools/sensor-path"); s=importlib.util.spec_from_loader("sp",l); m=importlib.util.module_from_spec(s); l.exec_module(m)
SSH="sshpass -p 0penBmc ssh -p 2222 -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR root@127.0.0.1".split()
P="/xyz/openbmc_project/sensors/temperature/QEMU_Temp"
got=[]; talk=[]
def run(cmd,f):
    for line in subprocess.Popen([*SSH,cmd],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True).stdout: f(time.time(),line)
def sig(t,line):
    d=json.loads(line); got.append((t,d["member"],d["payload"]["data"]))
def web(t,line):
    d=json.loads(line); talk.append((t,d.get("timestamp-realtime",0)/1e6,d["type"],d.get("cookie"),d.get("reply_cookie"),d.get("sender"),d.get("destination"),d.get("path"),d.get("interface"),d.get("member")))
stat=[]
def st(t,line): stat.append((t,line.split()))
threading.Thread(target=run,args=(f"busctl --json=short monitor --match \"type='signal',path='{P}'\"",sig),daemon=True).start()
threading.Thread(target=run,args=("busctl --json=short monitor xyz.openbmc_project.bmcweb",web),daemon=True).start()
# overall CPU: user nice system idle ... every 0.25 s, cheap
threading.Thread(target=run,args=("while read -r u i < /proc/uptime; do read -r a b < /proc/stat; echo $u $b; sleep 0.25; done",st),daemon=True).start()
q=m.Qemu(os.environ["BMC_QMP"]); r=m.Redfish(2443,"0penBmc")
i=0
while not got: q.set(20+i%2); i+=1; time.sleep(1)
t0=time.time(); print("@M start", stat[-1][1][:1] if stat else "", len(talk)); res=[]
while time.time()-t0<170:
    i+=1; v=random.randrange(20,70)+(i%2)*0.5; time.sleep(random.random()*0.4); n=len(got); t=time.time(); q.set(v)
    while not any(g[1]=="PropertiesChanged" and g[2][1].get("Value",{}).get("data")==v for g in got[n:]) and time.time()-t<20: time.sleep(0.004)
    a=time.time()-t; t2=time.time(); r.read(); b=time.time()-t2; res.append((t,a,t2,b))
time.sleep(1)
names={}
for line in subprocess.run([*SSH,"busctl list --no-pager --no-legend; echo; ps"],stdout=subprocess.PIPE,text=True).stdout.splitlines():
    f=line.split()
    if len(f)>4 and f[0][0]!=":" and f[4][0:1]==":": names.setdefault(f[4],f[0])
for t,a,t2,b in res:
    if a>0.9 or b>0.6:
        up=[float(s[1][0]) for s in stat if s[0]<t][-1:]
        print(f"@M slow at +{t-t0:.1f} uptime {up} dbus {a:.2f} redfish {b:.2f}")
        w=[s for s in stat if t-0.6<s[0]<t2+b+0.3]
        print("@M   cpu", " ".join(f"{y[0]-t:.1f}:{'/'.join(str(int(q)-int(p)) for p,q in zip(x[1][1:5],y[1][1:5]))}" for x,y in zip(w,w[1:]))[:600])
        c=[x for x in talk if t2-0.05<x[0]<t2+b+0.2]
        for x in c:
            if x[2]=="method_call":
                e=[y for y in talk if y[4]==x[3] and y[6]==x[5]]
                print(f"@M   {x[0]-t2:.2f} {x[6]} {names.get(x[6],'')} {x[9]} {x[7]} took {(e[0][1]-x[1]) if e else -1:.3f}")
for lo,hi in ((0,30),(30,60),(60,100),(100,170)):
    z=[x for x in res if lo<=x[0]-t0<hi]
    if z: print(f"@M {lo}-{hi}s n={len(z)} dbus median {sorted(x[1] for x in z)[len(z)//2]:.2f} max {max(x[1] for x in z):.2f} redfish median {sorted(x[3] for x in z)[len(z)//2]:.2f} max {max(x[3] for x in z):.2f}")
P
python3 lat2.py; bmc "journalctl -b --no-pager -o short-monotonic | grep -v dropbear | tail -90"
