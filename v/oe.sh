echo '@@BLOCK 3'
REPO=$PWD
cd ~/openbmc-lab/build/openbmc
. setup romulus
bitbake-layers create-layer /tmp/meta-try
find /tmp/meta-try -type f
bitbake-layers show-layers
echo "@@EXIT $?"
echo '@@BLOCK 4'
oe-pkgdata-util list-pkg-files -l boot-counter
oe-pkgdata-util read-value RDEPENDS boot-counter
echo "@@EXIT $?"
echo '@@BLOCK 5'
devtool status 2>&1 | tail -n 1
echo "@@EXIT $?"
