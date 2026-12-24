set -x
cd ~/bb/openbmc
. ./setup evb-ast2600
pwd
time devtool modify linux-aspeed 2>&1 | tail -8
ls workspace workspace/sources
cat workspace/appends/linux-aspeed*.bbappend
F=workspace/sources/linux-aspeed/arch/arm/boot/dts/aspeed/aspeed-ast2600-evb.dts
git -C workspace/sources/linux-aspeed log --oneline -3; git -C workspace/sources/linux-aspeed status | head; du -sh workspace/sources/linux-aspeed
grep -n -A4 'lm75@4d' $F
time devtool build linux-aspeed 2>&1 | tail -5
find tmp/deploy/images -name '*.dtb*' | xargs ls -la
find tmp/work -name 'aspeed-ast2600-evb.dtb' | xargs ls -la
sed -i '/lm75@4d {/,/};/d' $F
git -C workspace/sources/linux-aspeed diff
time devtool build linux-aspeed 2>&1 | tail -5
find tmp/work -name 'aspeed-ast2600-evb.dtb' | xargs ls -la
for f in $(find tmp/work tmp/deploy/images -name 'aspeed-ast2600-evb*.dtb'); do echo "== $f"; dtc -q -I dtb -O dts $f | grep -A12 'i2c@480'; done
devtool status
time devtool deploy-target -h | head -3
time devtool reset -r linux-aspeed 2>&1 | tail -5
ls -la workspace workspace/attic; devtool status; df -h /
