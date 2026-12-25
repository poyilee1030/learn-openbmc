echo '@@BLOCK 0'
API=https://api.github.com/repos/poyilee1030/learn-openbmc
curl -s "$API/actions/runs/51709884561/jobs" | python3 -c '
import json, sys
from datetime import datetime
for job in json.load(sys.stdin)["jobs"]:
    start, end = (datetime.fromisoformat(job[k][:-1]) for k in ("started_at", "completed_at"))
    print(f"{job["name"]:12} {job["conclusion"]:8} {(end - start).seconds:4} 秒")'
echo "@@EXIT $?"
echo '@@BLOCK 1'
sudo apt install git g++ meson pkg-config libgtest-dev python3-yaml gdb gdb-multiarch \
    zstd sshpass squashfs-tools
scripts/run-tests.sh -n 3 tests/test_fru.py tests/test_meta_learn.py tests/test_workflows.py 2> /dev/null
echo "@@EXIT $?"
echo '@@BLOCK 2'
sudo apt install g++-arm-linux-gnueabihf git g++ meson pkg-config libsystemd-dev nlohmann-json3-dev \
    python3-yaml python3-mako python3-inflection python3-jsonschema
scripts/cross-build.sh 2> /dev/null
file build-bmc/boot-counter | cut -d, -f1-3
arm-linux-gnueabihf-readelf -d build-bmc/boot-counter | grep NEEDED
echo "@@EXIT $?"
echo '@@BLOCK 3'
sudo apt install qemu-system-arm sshpass ipmitool curl
export BMC_MACHINE=ast2600-evb
scripts/verify-boot.sh qemu-system-arm ~/openbmc-lab/build/learn-board.static.mtd build-bmc/boot-counter 2> /dev/null
echo "@@EXIT $?"
echo '@@BLOCK 4'
sed 's/"-s", "6"/"-s", "2"/; s/sleep 0\.1/sleep 0.5/' tests/test_accept_step03.py > tests/test_before.py
T=AcceptStep03.test_timeline_on_a_slow_machine
for f in test_before.py test_before.py test_before.py test_accept_step03.py; do
    echo "$f $(python3 tests/$f $T 2>&1 | tail -n 1)"
done
rm tests/test_before.py
echo "@@EXIT $?"
echo '@@BLOCK 6'
scripts/accept-step17.sh 17 7e79606
echo "@@EXIT $?"
