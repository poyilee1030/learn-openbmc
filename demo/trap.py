"""把 evb-learn-lm75 的 device tree 裡的型號改成 poyilee1030,lm75，其他不動。trap.py in.mtd out.mtd"""
import hashlib, subprocess, sys
from pathlib import Path
d = bytearray(open(sys.argv[1], 'rb').read()); O = 0x100000
assert d[O:O+4] == b'\xd0\x0d\xfe\xed', d[O:O+16].hex()
n = int.from_bytes(d[O+4:O+8], 'big'); Path('fit.itb').write_bytes(d[O:O+n])
run = lambda *a: subprocess.run(a, check=True, capture_output=True, text=True).stdout.strip()
print(run('dumpimage', '-l', 'fit.itb'))
for f in run('fdtget', '-l', 'fit.itb', '/images').split():
    if not f.startswith('fdt'): continue
    p = f'/images/{f}'; raw = bytes(int(x, 16) for x in run('fdtget', '-t', 'bx', 'fit.itb', p, 'data').split())
    print(p, len(raw), run('fdtget', '-p', 'fit.itb', p), run('fdtget', '-l', 'fit.itb', p))
    if b'poyilee1030,learn-lm75\0' not in raw: continue
    Path('t.dtb').write_bytes(raw); node = '/ahb/apb/bus@1e78a000/i2c@480/lm75@4d'
    print(run('fdtget', 't.dtb', node, 'compatible')); run('fdtput', '-t', 's', 't.dtb', node, 'compatible', 'poyilee1030,lm75')
    new = Path('t.dtb').read_bytes(); new = new[:4] + len(raw).to_bytes(4, 'big') + new[8:] + bytes(len(raw) - len(new)); assert len(new) == len(raw), (len(new), len(raw))
    # 同樣長度，直接換掉那一段和它的雜湊值
    fit = Path('fit.itb').read_bytes(); assert fit.count(raw) == 1; fit = fit.replace(raw, new)
    for h in (x for x in run('fdtget', '-l', 'fit.itb', p).split() if x.startswith('hash')):
        algo = run('fdtget', 'fit.itb', f'{p}/{h}', 'algo'); a, b = (hashlib.new(algo, x).digest() for x in (raw, new))
        print(h, algo, fit.count(a)); assert fit.count(a) >= 1; fit = fit.replace(a, b)
    Path('fit.itb').write_bytes(fit); d[O:O+n] = fit
open(sys.argv[2], 'wb').write(d)
