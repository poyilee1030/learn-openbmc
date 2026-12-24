# 改一行驅動，重編要多久；.ko 裡面有什麼
set -x
mkdir -p ~/out
cd ~/bb/openbmc
. ./setup evb-ast2600 > /dev/null
B=$PWD
find tmp/deploy/images -maxdepth 2 -name '*itImage*' -o -maxdepth 2 -name 'zImage*' | xargs ls -laL
ls tmp/deploy/ipk/*/ | grep -E 'learn|kernel-' 
tar tvf $(ls tmp/deploy/images/evb-ast2600/*.tar* | head -1) 2>/dev/null | head -3
time devtool modify learn-lm75 2>&1 | tail -5
S=$(ls -d workspace/sources/learn-lm75); ls $S; cat workspace/appends/learn-lm75*
time devtool build learn-lm75 2>&1 | tail -5
sed -i 's|return PTR_ERR_OR_ZERO(hwmon);|dev_info(dev, "hello from my driver\\n");\n\t&|' $(find $S -name learn-lm75.c)
time devtool build learn-lm75 2>&1 | tail -5
K=$(find tmp/work -name learn-lm75.ko -path '*image*' | head -1); find tmp/work $S -name 'learn-lm75.ko' | xargs ls -la
cp $K ~/out/edited.ko; /sbin/modinfo $K; size $K
devtool reset -r learn-lm75 2>&1 | tail -2
time bitbake learn-lm75 2>&1 | tail -4
C=$(find tmp/work-shared -name .config | head -1); cp $C ~/out/kernel.config; grep -n "MODUL\|KALLSYMS" $C; grep -c "=m$" $C; grep "=m$" $C
