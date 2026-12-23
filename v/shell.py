import lzma,glob,struct,importlib.machinery,importlib.util
l=importlib.machinery.SourceFileLoader('d','v/image-diff'); d=importlib.util.module_from_spec(importlib.util.spec_from_loader('d',l)); l.exec_module(d)
from pathlib import Path
r=[]
for f in (glob.glob('official/*.mtd')[0],'own/romulus.static.mtd'):
    z=d.read_fit(d.read_flash(Path(f))['kernel'])[0]['kernel-1']
    at=z.find(d.XZ)
    while True:
        try: s=lzma.LZMADecompressor(); v=s.decompress(z[at:]); break
        except lzma.LZMAError: at=z.find(d.XZ,at+1)
    t=s.unused_data; n=len(z)-at-len(t); r.append((z[:at],t,n)); print('@V',f,'zImage',len(z),'before',at,'xz',n,'tail',len(t),'ends',hex(at+n), t[:12].hex())
(a,ta,_),(b,tb,_)=r
print('@V before differs at',[(hex(i),a[i],b[i]) for i in range(min(len(a),len(b))) if a[i]!=b[i]])
def words(t,pad): return struct.unpack(f'<{(len(t)-pad)//4}I',t[pad:pad+(len(t)-pad)//4*4])
for t in (ta,tb): print('@V tail tail', t[-160:].hex())
import difflib
