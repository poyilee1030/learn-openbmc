import struct,sys,lzma,subprocess,re,difflib
def secs(b):
    assert b[:4]==b'\x7fELF'
    if b[4]==1: off,=struct.unpack_from('<I',b,32); es,n,si=struct.unpack_from('<HHH',b,46); f='<IIIIII'
    H=[struct.unpack_from('<IIIIII',b,off+i*es) for i in range(n)]
    st=H[si]; name=lambda o:b[st[4]+o:b.index(b'\0',st[4]+o)].decode()
    return [(name(h[0]),h[1],h[3],h[4],h[5]) for h in H]
for f in ['usr/bin/bmcweb','usr/lib/libstdc++.so.6.0.36','usr/bin/ipmid','usr/bin/phosphor-inventory','usr/libexec/phosphor-logging/phosphor-log-manager']:
    a=open('x/f/'+f,'rb').read(); b=open('x/o/'+f,'rb').read(); A,B=secs(a),secs(b)
    print('==',f, 'same layout' if A==B else 'LAYOUT DIFFERS')
    for s,t in zip(A,B):
        if s[1]==8: continue
        x,y=a[s[3]:s[3]+s[4]],b[t[3]:t[3]+t[4]]
        if x!=y:
            d=[i for i in range(min(len(x),len(y))) if x[i]!=y[i]]
            print('  ',s[0],len(x),len(y),len(d),'bytes; sorted content same:',sorted(x)==sorted(y))
            if len(d)<60:
                i=d[0]&~15; print('     ',x[i:i+64]); print('     ',y[i:i+64])
def fit(k):
    b=open(k,'rb').read()
    i=b.index(b'\xfd7zXZ\0')
    while True:
        try: return lzma.LZMADecompressor().decompress(b[i:])
        except lzma.LZMAError: i=b.index(b'\xfd7zXZ\0',i+1)
a,b=fit('k1'),fit('k2'); print('vmlinux',len(a),len(b)); open('v1','wb').write(a); open('v2','wb').write(b)
S=lambda b:[m.decode('latin1') for m in re.findall(rb'[\x20-\x7e]{8,}',b)]
x,y=S(a),S(b); print(len(x),len(y)); print([s for s in x if s.startswith('Linux version')],[s for s in y if s.startswith('Linux version')])
xs,ys=set(x),set(y); print('only official',sorted(xs-ys)[:40]); print('only own',sorted(ys-xs)[:40])
n=min(len(a),len(b)); d=[i for i in range(0,n) if a[i]!=b[i]]; print(len(d),'bytes differ, first',d[:20])
