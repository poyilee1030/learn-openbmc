#!/bin/bash
# factor.sh QEMU IMAGE MACHINE ROUNDS : a first boot with and without cleanmarkers on the empty flash, with and without SSH host keys already there
grep -m1 'model name' /proc/cpuinfo
if [ $3 = ast2600-evb ]; then OFF=$((0x2a00000)); LEN=$((0x1600000)); export SPL=; else OFF=$((0x1c00000)); LEN=$((0x400000)); export SPL=--no-spl; fi
sudo apt-get install -y -qq mtd-utils dropbear-bin > /dev/null 2>&1; export PATH=$PATH:/usr/sbin
mkdir -p ~/w/root/cow/etc/dropbear ~/w/root/work
python3 - $2 <<'P'
import sys,struct
d=open(sys.argv[1],'rb').read()
i=d.find(b'\xd0\x0d\xfe\xed',0x80000); print('FIT at',hex(i)); 
j=d.find(struct.pack('<I',0x016f2818),i); print('zImage magic at',hex(j),'start/end',[hex(x) for x in struct.unpack('<2I',d[j+4:j+12])])
P
for i in $(seq $4); do
  for c in 00 10 01 11; do
    O=~/w/out/$i-$c; mkdir -p $O; cp $2 ~/w/flash.mtd; chmod u+w ~/w/flash.mtd
    # is the read-write part really blank?
    [ $i$c != 100 ] || python3 -c "d=open('$HOME/w/flash.mtd','rb').read()[$OFF:$OFF+$LEN]; print('rwfs', len(d), 'non-ff bytes', len(d)-d.count(255))"
    rm -f ~/w/root/cow/etc/dropbear/*
    if [ ${c:1} = 1 ]; then for t in "rsa" "ecdsa -s 384" "ed25519"; do dropbearkey -t $t -f ~/w/root/cow/etc/dropbear/dropbear_${t%% *}_host_key > /dev/null 2>&1; done; fi
    if [ $c != 00 ]; then
      pad=; [ ${c:0:1} = 1 ] && pad=--pad=$LEN
      if [ $c = 10 ]; then # only the markers, no files at all
        python3 -c "
f=open('$HOME/w/flash.mtd','r+b')
for o in range($OFF,$OFF+$LEN,65536): f.seek(o); f.write(bytes.fromhex('851903200c000000b1b01ee4'))"
      else
        sudo mkfs.jffs2 -r ~/w/root -l -e 65536 -U $pad -o ~/w/rw.jffs2 2>&1 | head -3; sudo chmod a+r ~/w/rw.jffs2
        [ $c$i != 111 ] || { ls -l ~/w/rw.jffs2; xxd -s 65536 -l 16 ~/w/rw.jffs2; }
        if [ $c = 11 ]; then python3 -c "
d=bytearray(open('$HOME/w/rw.jffs2','rb').read())
for o in range(0,$LEN,65536):
    if d[o:o+12]==b'\xff'*12: d[o:o+12]=bytes.fromhex('851903200c000000b1b01ee4')
open('$HOME/w/rw2','wb').write(d)"; else cp ~/w/rw.jffs2 ~/w/rw2; fi
        dd if=$HOME/w/rw2 of=$HOME/w/flash.mtd bs=64K seek=$((OFF/65536)) conv=notrunc status=none
      fi
    fi
    scripts/boot-bmc.sh -k -M $3 -q $1 ~/w/flash.mtd -- ~/demo/demo/fact_in.sh $O > $O/boot 2>&1; echo "== $i-$c"; grep -v "^QEMU\|SHA\|VERS" $O/boot; tail -n 7 $O/timeline; cat $O/facts | grep -v "^mtd\|kworker.*:.* 0 [0-9]$"
  done
done
