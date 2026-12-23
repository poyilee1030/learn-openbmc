. demo/lib.sh
sleep 45
cat > stop.py <<'P'
import subprocess,time,importlib.machinery,importlib.util
l=importlib.machinery.SourceFileLoader("sp","tools/sensor-path"); s=importlib.util.spec_from_loader("sp",l); m=importlib.util.module_from_spec(s); l.exec_module(m)
SSH="sshpass -p 0penBmc ssh -p 2222 -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR root@127.0.0.1".split()
r=m.Redfish(2443,"0penBmc")
def get(seconds):
    e=time.time()+seconds; out=[]
    while time.time()<e:
        t=time.time(); r.read(); out.append(time.time()-t); time.sleep(0.05)
    return out
ask={"systemd-hostnamed":"busctl get-property org.freedesktop.hostname1 /org/freedesktop/hostname1 org.freedesktop.hostname1 Hostname","systemd-timedated":"busctl get-property org.freedesktop.timedate1 /org/freedesktop/timedate1 org.freedesktop.timedate1 NTP","boot-counter":"systemctl reset-failed boot-counter; systemctl start boot-counter","plain":"systemd-run -q --unit=plain sleep 60","privnet":"systemd-run -q --unit=privnet -p PrivateNetwork=yes sleep 60","protect":"systemd-run -q --unit=protect -p ProtectSystem=strict -p PrivateTmp=yes sleep 60"}
for i in range(3):
    for name,command in ask.items():
        subprocess.run([*SSH,command],stdout=subprocess.DEVNULL); time.sleep(4)
        before=get(2)
        p=subprocess.Popen([*SSH,f"read -r u i < /proc/uptime; read -r a < /proc/stat; systemctl stop {name}; read -r v i < /proc/uptime; read -r b < /proc/stat; echo $u $v $a $b; for f in /proc/[0-9]*/stat; do read -r l < $f && echo \"$l\"; done 2>/dev/null | grep kworker | head -0"],stdout=subprocess.PIPE,text=True)
        after=get(8); f=p.communicate()[0].split()
        cpu=[int(f[13+k])-int(f[2+1+k]) for k in range(4)] if len(f)>17 else f
        print(f"@G {name:18} before max {max(before):.2f}  after max {max(after):.2f}  stop took {float(f[1])-float(f[0]):.2f}  user/nice/sys/idle {cpu}",flush=True)
P
python3 stop.py; bmc "systemctl cat systemd-hostnamed | grep -E 'Private|Protect|Restrict|Namespace'; systemctl cat boot-counter | grep -E 'Private|Protect'; journalctl -b --no-pager -o short-monotonic | grep -E 'hostnamed|timedated' | tail -30"
