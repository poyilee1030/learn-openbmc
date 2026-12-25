# 單元測試：先紅再綠。bmcweb 今天的 master
set -x
git clone -q https://github.com/openbmc/bmcweb ~/bmcweb; cd ~/bmcweb; git log -1 --format='%H %cd'
git config user.name "Your Name"; git config user.email you@example.com
git apply $1/red.diff
T0=$SECONDS
meson setup build -Dtests=enabled --buildtype=debug -Db_lto=false -Db_sanitize=address,undefined > ~/setup.log 2>&1 || tail -30 ~/setup.log
grep -E 'Version:|Found|Downloading|subproject' ~/setup.log | tail -20
meson compile -C build system_test > ~/c.log 2>&1 || tail -30 ~/c.log; echo "compile $((SECONDS-T0))"
UBSAN_OPTIONS=halt_on_error=1 ./build/test/system_test 2>&1 | tail -40 || UBSAN_OPTIONS=halt_on_error=1 $(find build -name system_test -type f) | tail -40
git checkout -q .; git am $1/00*.patch
meson compile -C build system_test > ~/c.log 2>&1 || tail -30 ~/c.log
UBSAN_OPTIONS=halt_on_error=1 $(find build -name system_test -type f) --gtest_filter='*Stop*' 2>&1| tail -40
UBSAN_OPTIONS=halt_on_error=1 $(find build -name system_test -type f) 2>&1| tail -4
