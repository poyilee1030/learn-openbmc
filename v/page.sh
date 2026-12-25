echo '@@BLOCK 0'
U=~/openbmc-lab/upstream/bmcweb
git clone -q https://github.com/openbmc/bmcweb $U
git -C $U switch -q --detach f4630db00d
grep -n -B 2 -A 5 '!= EBADR ||' $U/redfish-core/lib/systems.hpp
git -C $U log --format='%h %as %s' -S'if (ec.value() != EBADR ||' -- redfish-core/lib/systems.hpp
echo "@@EXIT $?"
echo '@@BLOCK 1'
upstream/gerrit-mirror open bmcweb redfish-core/lib/systems.hpp \
    'getStopBootOnFault|QuiesceOnHwError|\) != EBADR \|\|'
echo "@@EXIT $?"
echo '@@BLOCK 2'
upstream/gerrit-mirror comments bmcweb 80098
echo "@@EXIT $?"
echo '@@BLOCK 3'
sudo apt install git g++ meson cmake pkg-config libssl-dev libpam0g-dev libsystemd-dev zlib1g-dev \
    python3-yaml python3-mako python3-inflection python3-jsonschema
git -C $U switch -q -c try-fix
git -C $U -c user.name="Your Name" -c user.email=you@example.com am "$PWD"/upstream/bmcweb/*.patch
meson setup $U/build $U -Dtests=enabled --buildtype=debug -Db_lto=false > /dev/null
meson compile -C $U/build system_test > /dev/null
$U/build/test/system_test --gtest_brief=1
$U/build/test/system_test --gtest_filter='*StopBootOnFault*' 2>&1 | grep OK
echo "@@EXIT $?"
echo '@@BLOCK 4'
B=~/openbmc-lab/build
scripts/build-bmcweb.sh $B $U ~/openbmc-lab/bmcweb-after
git -C $U switch -q --detach f4630db00d
scripts/build-bmcweb.sh $B $U ~/openbmc-lab/bmcweb-before
sudo apt install qemu-system-arm sshpass curl
scripts/compare-bmcweb.sh qemu-system-arm $B/romulus.static.mtd \
    ~/openbmc-lab/bmcweb-before ~/openbmc-lab/bmcweb-after
echo "@@EXIT $?"
echo '@@BLOCK 5'
scripts/accept-step18.sh -q ~/openbmc-lab/step18
echo "@@EXIT $?"
echo '@@BLOCK 7'
cd ~/openbmc-lab/upstream/bmcweb
curl -o .git/hooks/commit-msg https://gerrit.openbmc.org/tools/hooks/commit-msg
chmod +x .git/hooks/commit-msg
git config user.name "Sam Samuelsson"
git config user.email "sam@example.com"
git fetch origin
git switch -c stop-boot-on-fault origin/master
git am ~/learn-openbmc/upstream/bmcweb/*.patch
git rebase --exec 'git commit --amend --no-edit --reset-author -s' origin/master
git log origin/master..
echo "@@EXIT $?"
echo '@@BLOCK 8'
git format-patch -o ~/openbmc-lab/signed origin/master
cd ~/learn-openbmc
scripts/accept-step18.sh -q -p ~/openbmc-lab/signed ~/openbmc-lab/step18
echo "@@EXIT $?"
