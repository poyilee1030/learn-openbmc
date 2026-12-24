echo '@@BLOCK 0'
sudo apt install qemu-system-arm sshpass gdb-multiarch zstd
scripts/boot-bmc.sh -M ast2600-evb ~/openbmc-lab/build/learn-board-crash.static.mtd -- bash $HOME/demo/v/inner1.sh
echo "@@EXIT $?"
echo '@@BLOCK 8'
sudo apt install git g++ meson pkg-config libsystemd-dev libgtest-dev \
    nlohmann-json3-dev python3-yaml python3-mako python3-inflection python3-jsonschema
REPO=$PWD
cp -r boot-counter ~/openbmc-lab/with-the-bug && cd ~/openbmc-lab/with-the-bug
patch -s -p1 < "$REPO/image/learn-board-crash.patch"
meson setup build -Db_sanitize=address,undefined > /dev/null 2>&1
meson compile -C build boot-counter-test > /dev/null
build/boot-counter-test --gtest_filter='*ResetWhileWaitingToRetry' 2>&1 |
    grep -E 'ERROR|READ|freed by|allocated by|src/counter.cpp|counter_test.cpp:2' | cut -c 1-140
cd "$REPO"
echo "@@EXIT $?"
echo '@@BLOCK 9'
meson setup build-counter boot-counter > /dev/null 2>&1
meson compile -C build-counter boot-counter-test > /dev/null
cd ~/openbmc-lab/with-the-bug
meson setup plain > /dev/null 2>&1 && meson compile -C plain boot-counter-test > /dev/null
cd - > /dev/null
for t in ~/openbmc-lab/with-the-bug/plain build-counter; do
    $t/boot-counter-test --gtest_brief=1 2> /dev/null; echo "結束碼 $?"
done
echo "@@EXIT $?"
echo '@@BLOCK 10'
scripts/boot-bmc.sh -M ast2600-evb ~/openbmc-lab/build/learn-board.static.mtd -- bash $HOME/demo/v/inner2.sh
echo "@@EXIT $?"
