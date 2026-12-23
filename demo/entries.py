import struct,sys
d=open(sys.argv[1],'rb').read()
magic,ver,n,ss=struct.unpack_from('<QQQI',d)
print('super',hex(magic),ver,n,ss,len(d))
o=ss;i=0
while o+ss<=len(d):
    s,c,f,l=struct.unpack_from('<QQQQ',d,o)
    if c==0 and f==0: break
    if i>=int(sys.argv[2]): print(i,'at',hex(s*ss),'sectors',c,'flags',f, o)
    o+=ss*(1+(0 if f&4 else c)); i+=1
print('entries',i,'end',o)
