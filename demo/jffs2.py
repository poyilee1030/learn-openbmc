"""jffs2.py LOG IMAGE FROM TO: which JFFS2 node each write of FROM..TO finished"""
import struct,sys,subprocess
log,img,a,b=sys.argv[1],sys.argv[2],int(sys.argv[3]),int(sys.argv[4])
st=[]
for k in range(a,b+1):
    subprocess.run(['tools/flash-replay',log,img,str(k),'/tmp/k'],check=True); st.append(open('/tmp/k','rb').read())
last=st[-1]; first=st[0]
ch=[i for i in range(0,len(last),4) if last[i:i+4]!=first[i:i+4]]
lo,hi=min(ch),max(ch)+4
print('changed',hex(lo),hex(hi),hi-lo,'bytes')
for k in range(1,len(st)):
    c=[i for i in range(lo&~3,hi,1) if st[k][i]!=st[k-1][i]]
    print('write',k,'changes',len(c),'bytes', hex(c[0]) if c else '', hex(c[-1]) if c else '')
o=lo
while o<hi:
    m,t,l,_=struct.unpack_from('<HHII',last,o)
    if m!=0x1985: o+=4; continue
    done=next(k for k in range(len(st)) if st[k][o:o+l]==last[o:o+l])
    if t==0xe001:
        pino,ver,ino,mt,ns,ty=struct.unpack_from('<IIIIBB',last,o+12); d=f'dirent dir={pino} ver={ver} ino={ino} name={last[o+40:o+40+ns].decode()}'
    elif t==0xe002:
        ino,ver,mode,uid,gid,isz,at,mt,ct,off,cs,ds,co=struct.unpack_from('<IIIHHIIIIIIIB',last,o+12); d=f'inode ino={ino} ver={ver} isize={isz} off={off} dsize={ds} csize={cs} compr={co} data={last[o+68:o+68+cs][:60]!r}'
    else: d=hex(t)
    print(hex(o),'len',l,'complete after write',done,d); o+=(l+3)&~3
