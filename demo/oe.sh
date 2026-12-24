echo '@@BLOCK 8'
cd ~/openbmc-lab/build/openbmc
. ./setup evb-ast2600
devtool modify learn-lm75
F=workspace/sources/learn-lm75/learn-lm75.c
sed -i 's/^\treturn PTR_ERR_OR_ZERO(hwmon);/\tdev_info(dev, "hello\\n");\n&/' $F
git -C workspace/sources/learn-lm75 diff | grep '^[-+]'
date +"@T %s"; devtool build learn-lm75 2>&1 | grep 'Tasks Summary'; date +"@T %s"
cp workspace/sources/learn-lm75/learn-lm75.ko /tmp/
devtool reset -r learn-lm75
echo "@@EXIT $?"
