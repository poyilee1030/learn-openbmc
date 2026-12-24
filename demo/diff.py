import importlib.util,sys,subprocess
from importlib.machinery import SourceFileLoader
from pathlib import Path
m=importlib.util.module_from_spec(importlib.util.spec_from_loader('d',SourceFileLoader('d','tools/image-diff'))); m.__spec__.loader.exec_module(m)
names=['learn','no-lm75','tmp105']; fits={}; raw={}
for n in names:
    b=Path(f'images/evb-{n}.static.mtd').read_bytes(); raw[n]=b
    print(n,len(b),'FIT/hsqs at',[(hex(i),b[i:i+4]) for i in range(0,len(b),65536) if b[i:i+4] in (b'\xd0\x0d\xfe\xed',b'hsqs')])
    off=[i for i in range(0,len(b),65536) if b[i:i+4]==b'\xd0\x0d\xfe\xed'][0]
    parts,others=m.read_fit(b[off:]); fits[n]=(parts,others)
    for k,v in parts.items(): print('  ',k,len(v),__import__('hashlib').sha256(v).hexdigest()[:12]); Path(f'/tmp/{n}-{k.replace("/","_")}').write_bytes(v)
a=raw['learn']
for n in names[1:]:
    c=raw[n]; d=[i for i in range(0,len(a),65536) if a[i:i+65536]!=c[i:i+65536]]; print(n,'64K blocks that differ:',len(d),[hex(x) for x in d[:60]])
    for k in set(fits['learn'][1])|set(fits[n][1]):
        x,y=fits['learn'][1].get(k),fits[n][1].get(k)
        if x!=y: print('  ',k,str(x)[:90],'->',str(y)[:90])
