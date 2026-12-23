#!/usr/bin/env python3
"""scripts/accept-step08.sh 的測試：驗收會不會放過不該放過的東西。用假的 sensor-path 和 BMC，約十秒跑完。

在 repo 根目錄執行：python3 tests/test_accept_step08.py
"""
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# 假的 boot-bmc.sh：不開機，記下參數，直接執行 -- 後面的指令
BOOT = r"""#!/bin/bash
echo "$*" > "$FAKE_DIR/boot.args"
while [ "$1" != -- ]; do shift; done
shift
BMC_QMP=/fake/qmp "$@" || exit 1
"""

# 假的 sensor-path，照真的格式印。
#   FAKE_CODE   這個溫度要用別的結束碼，例如 25=1      FAKE_SEEN  這個溫度每一層都讀成別的，例如 42.3=42.5
#   FAKE_LATE   前幾次來看的時候，感測器還沒出現
#   FAKE_LOST   量時間的第一輪，Redfish 沒有等到
#   FAKE_SLOW   Redfish 要幾秒，依序用，最後一個一直用
PATH_TOOL = r"""#!/bin/bash
[ "$BMC_PASSWORD" = 0penBmc ] && [ "$BMC_QMP" = /fake/qmp ] || exit 2
echo "$*" >> "$FAKE_DIR/asked"
if [ $# -eq 0 ]; then
    n=$(($(cat "$FAKE_DIR/looks" 2> /dev/null || echo 0) + 1)); echo $n > "$FAKE_DIR/looks"
    [ $n -gt "${FAKE_LATE:-0}" ] || exit 2
    exit 0
fi
target=$1
seen=$(awk -v t="$target" 'BEGIN { s = int(t * 2); if (s > t * 2) s--; print s / 2 }')
# 前五次是量五個溫度，之後是量時間
n=$(($(cat "$FAKE_DIR/times" 2> /dev/null || echo 0)))
echo $((n + 1)) > "$FAKE_DIR/times"
n=$((n - 5))
read -ra slow <<< "${FAKE_SLOW:-0.6}"
echo "設成 $target 度，每一層都該是 $seen 度"
if [ $n -lt 0 ]; then
    [ "${FAKE_SEEN%=*}" != "$target" ] || seen=${FAKE_SEEN#*=}
    n=0
elif [ -n "$FAKE_LOST" ] && [ $n -eq 0 ]; then
    echo "Redfish  1 度  不同，該是 $seen 度"
    exit 1
else
    FAKE_CODE=
fi
echo "QEMU     $target 度"
echo "sysfs    $seen 度  0.05 秒"
echo "D-Bus    $seen 度  0.40 秒"
echo "Redfish  $seen 度  ${slow[$((n < ${#slow[@]} ? n : ${#slow[@]} - 1))]} 秒"
[ "${FAKE_CODE%=*}" != "$target" ] || exit "${FAKE_CODE#*=}"
"""

# 假的 sshpass。FAKE_FAILED 是失敗的服務，FAKE_JOBS 是還在等的，FAKE_BUSY 是前幾次問還沒排完，
#FAKE_ETC 是 /etc 裡的設定檔，
# FAKE_GONE 是 image 裡沒有那份設定檔，FAKE_DOWN 是問到這個字時 SSH 斷線
SSHPASS = r"""#!/bin/bash
[ -z "$FAKE_DOWN" ] || [[ ${!#} != *"$FAKE_DOWN"* ]] || exit 255
case ${!#} in
    *list-jobs*)
        n=$(($(cat "$FAKE_DIR/jobs" 2> /dev/null || echo 0) + 1)); echo $n > "$FAKE_DIR/jobs"
        [ -z "$FAKE_BUSY" ] || [ $n -gt "$FAKE_BUSY" ] || { echo "157 obmc-led-group-start@bmc_booted.service start running"; exit; }
        [ -z "$FAKE_JOBS" ] && echo "No jobs running." || echo "$FAKE_JOBS" ;;
    *--failed*) [ -z "$FAKE_FAILED" ] || echo "$FAKE_FAILED" ;;
    *"ls /etc/entity-manager"*) [ -z "$FAKE_ETC" ] || echo "$FAKE_ETC" ;;
    *"ls /usr/share/entity-manager"*) [ -n "$FAKE_GONE" ] || echo /usr/share/entity-manager/configurations/learn-openbmc/qemu-ast2600-evb.json ;;
esac
"""

# 假的 curl：Chassis → QEMU_Board → Sensors。FAKE_CHASSIS 換掉機殼的清單，FAKE_SENSORS 換掉感測器的
CURL = r"""#!/bin/bash
case ${!#} in
    */redfish/v1/Chassis) at=/redfish/v1/Chassis list=${FAKE_CHASSIS-/redfish/v1/Chassis/QEMU_Board} ;;
    */QEMU_Board/Sensors) at=/redfish/v1/Chassis/QEMU_Board/Sensors list=${FAKE_SENSORS-$at/temperature_QEMU_Temp} ;;
    *) exit 22 ;;
esac
printf '{\n  "@odata.id": "%s",\n  "Members": [\n' "$at"
for item in $list; do printf '    {\n      "@odata.id": "%s"\n    }\n' "$item"; done
printf '  ]\n}\n'
"""


class AcceptStep08(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir)
        for name, text in (("scripts/boot-bmc.sh", BOOT), ("tools/sensor-path", PATH_TOOL), ("bin/sshpass", SSHPASS),
                           ("bin/curl", CURL), ("bin/sleep", "#!/bin/sh\n")):
            path = self.dir / name
            path.parent.mkdir(exist_ok=True)
            path.write_text(text)
            path.chmod(0o755)
        shutil.copy(ROOT / "scripts/accept-step08.sh", self.dir / "scripts")

    def accept(self, *args, **env):
        for name in ("asked", "times", "jobs", "looks"):
            (self.dir / name).unlink(missing_ok=True)
        env = {**os.environ, "PATH": f"{self.dir / 'bin'}:{os.environ['PATH']}", "FAKE_DIR": str(self.dir), **env}
        done = subprocess.run([self.dir / "scripts/accept-step08.sh", *(args or ("-n", "4", "qemu", "image"))],
                              env=env, text=True, capture_output=True, timeout=30)
        self.out, self.err = done.stdout, done.stderr
        return done.returncode

    def rejected(self, *rows, **env):
        self.assertEqual(self.accept(**env), 1, self.out)
        failed = [line.split(" | ")[0].strip("| ") for line in self.out.splitlines() if line.endswith("| ❌ |")]
        self.assertEqual(failed, list(rows), self.out)

    def test_everything_fine(self):
        self.assertEqual(self.accept(), 0, self.out + self.err)
        self.assertNotIn("❌", self.out)
        self.assertEqual(self.out.count("✅"), 10, self.out)
        self.assertEqual((self.dir / "boot.args").read_text().split()[:6],
                         ["-M", "ast2600-evb", "-q", "qemu", "image", "--"])

    def test_measures_as_often_as_asked(self):
        self.assertEqual(self.accept("-n", "7", "qemu", "image"), 0, self.out)
        asked = [float(line) for line in (self.dir / "asked").read_text().split()]
        self.assertEqual(len(asked), 5 + 7)
        self.assertIn("7 次", self.out)

    def test_the_reading_changes_every_time(self):
        # 和上一次同一格的話，沒有東西可以等，那一次就沒有秒數。亂數偶爾才會碰到，所以多跑幾次
        self.assertEqual(self.accept("-n", "200", "qemu", "image"), 0, self.out)
        asked = [float(line) for line in (self.dir / "asked").read_text().split()]
        for before, after in zip(asked, asked[1:]):
            self.assertGreaterEqual(abs(before - after), 0.5)

    def test_password_in_the_shell_does_not_matter(self):
        self.assertEqual(self.accept(BMC_PASSWORD="another-bmc"), 0, self.out + self.err)

    def test_stuck_services(self):
        self.rejected("沒有卡住的服務", FAKE_FAILED="x.service loaded failed failed X")
        self.rejected("沒有卡住的服務", FAKE_JOBS="139 mapper-wait@-org-openbmc-control-power0.service start running")

    def test_services_after_ready_get_a_moment(self):
        # bmc_booted 的燈是到了 Ready 之後才去點的，剛好問到的時候還沒做完不算卡住
        self.assertEqual(self.accept(FAKE_BUSY="3"), 0, self.out)

    def test_config_must_come_from_the_image(self):
        # 自己在 BMC 上放過一份的話，看起來也會通過
        self.rejected("設定檔在 image 裡", FAKE_ETC="qemu.json")
        self.rejected("設定檔在 image 裡", FAKE_GONE="1")

    def test_bmc_that_does_not_answer(self):
        # 什麼都沒說，不能當成「沒有失敗的服務」和「/etc 裡沒有設定檔」
        self.rejected("沒有卡住的服務", "設定檔在 image 裡", FAKE_DOWN=" ")
        self.rejected("沒有卡住的服務", FAKE_DOWN="--failed")
        self.rejected("沒有卡住的服務", FAKE_DOWN="list-jobs")
        self.rejected("設定檔在 image 裡", FAKE_DOWN="ls /etc")

    def test_sensor_that_takes_a_while(self):
        self.assertEqual(self.accept(FAKE_LATE="5"), 0, self.out)
        self.assertEqual((self.dir / "looks").read_text().strip(), "6")
        self.rejected("感測器出現了", FAKE_LATE="999")

    def test_sensor_must_be_listed(self):
        self.rejected("從 Chassis 找得到", FAKE_CHASSIS="")
        self.rejected("從 Chassis 找得到", FAKE_SENSORS="")
        self.rejected("從 Chassis 找得到", FAKE_SENSORS="/redfish/v1/Chassis/QEMU_Board/Sensors/temperature_Other")

    def test_each_temperature_counts(self):
        for target, row in (("42", "設成 42 度"), ("25", "設成 25 度"), ("61.5", "設成 61.5 度"),
                            ("42.3", "設成 42.3 度"), ("-10.3", "設成 -10.3 度")):
            for code in "12":
                with self.subTest(target=target, code=code):
                    self.rejected(row, FAKE_CODE=f"{target}={code}")

    def test_rounding_the_other_way(self):
        # 工具說每一層都一樣也不夠，要是我們算出來的那一格
        self.rejected("設成 42.3 度", FAKE_SEEN="42.3=42.5")
        self.rejected("設成 -10.3 度", FAKE_SEEN="-10.3=-10")

    def test_slow_redfish(self):
        limit = float(re.search(r"^LIMIT=([\d.]+)", (ROOT / "scripts/accept-step08.sh").read_text(), re.M)[1])
        # 看中位數。真的量到過一次整台 BMC 停了一下，連 sysfs 都慢了 1.6 秒，那不是這條路慢
        self.assertEqual(self.accept(FAKE_SLOW=f"9 {limit}"), 0, self.out)
        self.assertIn("最慢 9 秒", self.out)
        self.rejected("幾秒後 Redfish 看得到", FAKE_SLOW=f"0.2 {limit + 0.01}")

    def test_a_change_that_never_arrived(self):
        # 只看有等到的那些的話，等不到的反而不會被算進「最慢」
        self.rejected("幾秒後 Redfish 看得到", FAKE_LOST="1")

    def test_median_and_slowest(self):
        self.assertEqual(self.accept("-n", "3", "qemu", "image", FAKE_SLOW="0.10 0.50 0.30"), 0, self.out)
        self.assertIn("| Redfish | 0.10 | 0.300 | 0.50 |", self.out)
        self.assertIn("| D-Bus | 0.40 | 0.400 | 0.40 |", self.out)

    def test_usage(self):
        for args in (["qemu"], ["-n", "0", "qemu", "image"], ["-n", "x", "qemu", "image"], ["-z"]):
            with self.subTest(args=args):
                self.assertEqual(self.accept(*args), 2)


if __name__ == "__main__":
    unittest.main()
