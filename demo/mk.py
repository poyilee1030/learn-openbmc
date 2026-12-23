import sys
# mk.py OUT NAME [fault] : quick FRU, board+product area, padded to 256
def f(s): b=s.encode(); return bytes([0xc0|len(b)])+b
def area(head,fields):
    b=bytes([1,0])+head+b"".join(map(f,fields))+b"\xc1"
    n=(len(b)+1+7)//8; b=bytes([1,n])+b[2:]+bytes(n*8-1-len(b)); return b+bytes([-sum(b)&255])
def make(name,fault=""):
    m=(30*365+300)*1440
    board=area(bytes([25])+m.to_bytes(3,"little"),["learn-openbmc",name,"B0001","PN1",""])
    prod=area(bytes([25]),["learn-openbmc",name,"PN1",("1" if fault=="oneletter" else "v1"),"S0001","",""])
    if fault=="areasum": prod=prod[:-1]+bytes([prod[-1]^1])
    if fault=="len0": prod=bytes([1,0])+prod[2:]
    if fault=="lenbig": prod=bytes([1,40])+prod[2:]
    if fault=="fieldlong": prod=prod[:3]+b"\xff"+prod[4:]; prod=prod[:-1]+bytes([-sum(prod[:-1])&255])
    h=bytes([1,0,0,1,1+len(board)//8,0,0]); h+=bytes([-sum(h)&255])
    if fault=="hdrsum": h=h[:-1]+bytes([h[-1]^1])
    return h+board+prod
d=make(sys.argv[2],*sys.argv[3:4])
if sys.argv[1]!="-": d=d.ljust(256,b"\0")
sys.stdout.buffer.write(d) if sys.argv[1]=="-" else open(sys.argv[1],"wb").write(d)
