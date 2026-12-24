import sys,re
exec(open('demo/diff.py').read().split("a=raw['learn']")[0])
K={n:m.unpacked(fits[n][0]['kernel-1']) for n in names}
for n in names: print(n,'Image',len(K[n][0]),'loader',len(K[n][1])); open(f'/tmp/{n}.Image','wb').write(K[n][0])
a=K['learn'][0]
for n in names[1:]:
    c=K[n][0]; L=min(len(a),len(c)); d=[i for i in range(L) if a[i]!=c[i]]
    print(n,'bytes that differ',len(d),'len',len(a),len(c))
    regs=[]
    for i in d:
        if regs and i-regs[-1][1]<64: regs[-1][1]=i
        else: regs.append([i,i])
    print(len(regs),'regions'); 
    for x,y in regs[:25]: print(hex(x),y-x+1,a[max(0,x-24):y+24][:120],'=>',c[max(0,x-24):y+24][:120])
import zlib
for n in names:
    b=K[n][0]; i=b.find(b'IKCFG_ST'); j=b.find(b'IKCFG_ED'); cfg=zlib.decompress(b[i+8:j],31).decode(); open(f'/tmp/{n}.config','w').write(cfg); print(n,'config',len(cfg), re.search(rb'Linux version [^\n]*',b).group()[:200])
