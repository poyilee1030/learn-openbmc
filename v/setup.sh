echo '@@BLOCK 5'
mkdir -p ~/by-hand && cd ~/by-hand
git clone https://github.com/openbmc/openbmc && cd openbmc
git clone -b step-15 https://github.com/poyilee1030/learn-openbmc meta-learn-openbmc
git checkout "$(cat meta-learn-openbmc/image/openbmc.commit)"
. setup learn-board
grep learn conf/bblayers.conf
grep -E '^MACHINE|SIGNING_KEY =' conf/local.conf
echo "@@EXIT $?"
