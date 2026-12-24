#!/bin/bash
# 單元測試、突變、生命週期的試驗
D=~/bw; S=$D/bmcweb
time scripts/test-bmcweb.sh $D; echo "@@code $?"
cd $S; du -sh .
t() { meson compile -C build boot_counter_test > /tmp/c 2>&1 || { tail -5 /tmp/c; echo "@@ $1: 編不過"; return; }
  UBSAN_OPTIONS=halt_on_error=1 build/test/boot_counter_test > /tmp/o 2>&1; echo "@@ $1: $? $(grep -c '^\[  FAILED  \] BootCounter' /tmp/o) $(grep '^\[  FAILED  \] BootCounter.*(' /tmp/o | sort -u | paste -sd' ')"; }
F=redfish-core/lib/boot_counter.hpp; cp $F /tmp/good
m() { cp /tmp/good $F; python3 - "$2" "$3" <<'P'
import sys
p='redfish-core/lib/boot_counter.hpp'; s=open(p).read(); a,b=sys.argv[1:]
a=a.encode().decode('unicode_escape'); b=b.encode().decode('unicode_escape')
assert s.count(a)==1,(a,s.count(a)); open(p,'w').write(s.replace(a,b))
P
t "$1"; }
t good
m "empty body (red)" '    if (ec)\n' '    (void)bootCount; if (ec || true)\n'
m "500 on error" '        return;\n' '        asyncResp->res.result(500); return;\n'
m "default 0" '    if (ec)\n    {\n' '    if (ec)\n    {\n        asyncResp->res.jsonValue["BootCount"] = 0;\n'
m "type left behind" '    if (ec)\n    {\n' '    if (ec)\n    {\n        asyncResp->res.jsonValue["@odata.type"] = "x";\n'
m "32 bit" '["BootCount"] = bootCount' '["BootCount"] = static_cast<uint32_t>(bootCount)'
m "0 left out" '    if (ec)\n' '    if (ec || bootCount == 0)\n'
m "wrong type name" 'v1_0_0.BootCounter' 'v1_0_0.Counter'
cp /tmp/good $F
cp ~/work/*/*/demo/life_test.cpp test/redfish-core/lib/openbmc_managers_test.cpp
meson compile -C build openbmc_managers_test 2>&1 | tail -30
for f in Life.Value Life.Reference Lost.*; do echo "@@LIFE $f"; build/test/openbmc_managers_test --gtest_filter="$f" 2>&1 | head -40; done
