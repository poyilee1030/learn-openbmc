BMC="sshpass -p 0penBmc ssh -p 2222 -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR root@127.0.0.1"
bmc() { $BMC "$*" < /dev/null; }
bmc 'rm /usr/lib/systemd/system/phosphor-wait-power-off@.service; systemctl daemon-reload; obmcutil poweron'
sleep 15; tools/crash-trace -d ~/openbmc-lab/build/learn-board.debug.tar.zst; echo "結束碼 $?"
bmc 'journalctl -b -o short-monotonic --no-pager | grep -B12 -A3 "terminate called" | cut -c1-330'
bmc "journalctl -b -o short-monotonic -u xyz.openbmc_project.State.Host@0 --no-pager | tail -20 | cut -c1-330"
D=~/openbmc-lab/build/learn-board.debug; mkdir /tmp/c; for f in ~/openbmc-lab/build/obmcdump_*; do tar -C /tmp/c --strip-components=1 -xf $f; done; cd /tmp/c; ls -l core*; zstd -q -d core.*.zst -o core
cat > /tmp/x.gdb <<'G'
set print pretty on
bt
frame 5
p *ue_header_in
p *(((__cxxabiv1::__cxa_exception*)(ue_header_in+1))-1)
p (((__cxxabiv1::__cxa_exception*)(ue_header_in+1))-1)->exceptionType->__name
p (((__cxxabiv1::__cxa_dependent_exception*)(ue_header_in+1))-1)->primaryException
frame 10
p *this
info symbol this->_M_invoker
info symbol (void*)((long)this->_M_invoker & ~1)
frame 11
info locals
p *m
info frame
info proc mappings
python
import gdb
exe=gdb.objfiles()[0]
sp=int(gdb.parse_and_eval('$sp')); 
f=gdb.newest_frame(); low=int(f.read_register('sp'))
end=low+0x6000
inf=gdb.selected_inferior()
import struct
a=low-0x3000
while a<end:
    try: v=struct.unpack('<I',bytes(inf.read_memory(a,4)))[0]
    except gdb.error: a+=4; continue
    b=gdb.block_for_pc(v-4) if v>4 else None
    if b is not None and gdb.solib_name(v) is None:
        while b.function is None and b.superblock is not None: b=b.superblock
        s=gdb.find_pc_line(v-4)
        if b.function: print(hex(a), hex(v), '(low)' if a<low else '', str(b.function)[:120], s.symtab.filename if s.symtab else '', s.line)
    a+=4
end
G
gdb-multiarch -nx -q -batch -iex 'set debuginfod enabled off' -iex "set sysroot $D" -iex "set substitute-path /usr/src/debug $D/usr/src/debug" $D/usr/libexec/phosphor-state-manager/phosphor-host-state-manager core -x /tmp/x.gdb 2>/dev/null | cut -c1-400
grep -n 'noexcept\|matchCallback' -B3 -A12 $D/usr/src/debug/sdbusplus/git/src/bus/match.cpp | head -60
