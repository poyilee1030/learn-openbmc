import sys,time,glob
f=None
while f is None:
    for p in glob.glob('/tmp/tmp.*/console.log'):
        f=open(p,'rb')
    time.sleep(0.002)
out=open(sys.argv[1],'wb',buffering=0); new=True
idle=time.time()
while True:
    b=f.read()
    if not b:
        time.sleep(0.003)
        if time.time()-idle>120: break
        continue
    idle=t=time.time()
    for l in b.splitlines(keepends=True):
        if new: out.write(b'%.3f\t'%t)
        out.write(l); new=l.endswith(b'\n')
