#!/usr/bin/env python3
"""scripts/accept-step07.sh 的測試：驗收會不會放過不該放過的東西。BMC 是假的，約半分鐘跑完。

在 repo 根目錄執行：python3 tests/test_accept_step07.py
"""
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NAME = "io.github.poyilee1030.BootCounter"
ADDED = ("/etc/systemd/system/multi-user.target.wants/boot-counter.service,/usr/bin/boot-counter,"
         "/usr/lib/systemd/system-preset/98-boot-counter.preset,"
         f"/usr/lib/systemd/system/boot-counter.service,/usr/share/dbus-1/system.d/{NAME}.conf,"
         "/usr/share/www/redfish/v1/JsonSchemas/poyilee1030_github_io_BootCounter.v1_0_0.json,"
         "/usr/share/www/redfish/v1/schema/poyilee1030_github_io_BootCounter_v1.xml")

# 假的 boot-bmc.sh。image 的內容是「種類 次數 machine-id」，learn 的每次開機都把次數加一，和真的服務一樣。
#   FAKE_NOT_READY  這個 image 開不起來    FAKE_FLAKY  這個 image 第二次開不起來    FAKE_ENV  port 被佔住
# $FAKE_DIR/<種類>.times 一行一次開機：登入提示 Ready
BOOT = r"""#!/bin/bash
keep=
while [ $# -gt 0 ]; do
    case $1 in -k) keep=1; shift ;; -q) qemu=$2; shift 2 ;; *) break ;; esac
done
image=$1
shift 2
[ -z "$FAKE_ENV" ] || exit 2
export BMC=$FAKE_DIR/bmc FAKE_FLASH=$image
if [ -z "$keep" ]; then cp "$image" "$FAKE_DIR/copy"; FAKE_FLASH=$FAKE_DIR/copy; fi
read -r kind _ < "$FAKE_FLASH"
echo "$kind $(basename "$image")${keep:+ kept}" >> "$FAKE_DIR/boots"
echo "$BMC_MACHINE" >> "$FAKE_DIR/machines" # 真的那一支沒有 -M 時會看它
[ "$kind" != "$FAKE_NOT_READY" ] || { echo "等了 300 秒還沒到 Ready" >&2; exit 1; }
n=$(grep -c "^$kind $(basename "$image")" "$FAKE_DIR/boots")
[ "$(basename "$image")$n" != "${FAKE_FLAKY}2" ] || { echo "等了 300 秒還沒到 Ready" >&2; exit 1; }
read -r login ready < <(sed -n "${n}p" "$FAKE_DIR/$kind.times" 2> /dev/null)
echo "login: ${login:-70.0} 秒"
[ -n "${FAKE_NO_TIMES:-}" ] || echo "Ready: ${ready:-85.0} 秒"
# 說寫好了，其實還在記憶體裡：斷電之後再開機，還是舊的
[ -z "$FAKE_LOST" ] || [ -z "$keep" ] || sed -i "1s/^learn 0 /learn 3 /" "$FAKE_FLASH"
rm -rf "$BMC"; mkdir "$BMC"
"$FAKE_DIR/power-on"
"$qemu" -M romulus-bmc -drive "file=$FAKE_FLASH,format=raw,if=mtd" -display none &
echo $! > "$BMC/qemu"
"$@"
code=$?
kill $! 2> /dev/null
wait $! 2> /dev/null
# 看它是怎麼結束的，不要看它還在不在：機器忙的時候，被 kill -KILL 的還會再留一下
[ $? -eq 143 ] && echo "$kind $(basename "$image")" >> "$FAKE_DIR/clean-shutdowns"
[ $code -eq 0 ] || exit 1
"""

# 一次開機：新的開機編號，服務啟動，次數加一
POWER_ON = r"""#!/bin/bash
echo $RANDOM$RANDOM > "$BMC/boot_id"
[ -z "$FAKE_SAME_ID" ] || echo same > "$BMC/boot_id"
echo 200 > "$BMC/pid"
echo 0 > "$BMC/restarts"
read -r kind count id < "$FAKE_FLASH"
[ "$kind" = learn ] || exit 0
echo "learn $((count + ${FAKE_STEP:-1})) ${id:-$RANDOM$RANDOM}" > "$FAKE_FLASH"
"""

# 假的 sshpass：BMC 會怎麼回答
SSHPASS = r"""#!/bin/bash
kill -0 "$(cat "$BMC/qemu")" 2> /dev/null || exit 255 # 斷電了
read -r kind count id < "$FAKE_FLASH"
case "$*" in
    *boot_id*) cat "$BMC/boot_id" ;;
    *obmcutil*state*) echo "CurrentBMCState     : xyz.openbmc_project.State.BMC.BMCState.Ready" ;;
    *get-property*Count*) [ "$kind" = learn ] && [ ! -e "$BMC/dead" ] || exit 1; echo "t $count" ;;
    *call*Reset*)
        [ -z "$FAKE_RESET_FAILS" ] || exit 1
        [ -z "$FAKE_RESET_LIES" ] || exit 0
        touch "$BMC/written"
        echo "learn 0 $id" > "$FAKE_FLASH" ;;
    *machine-id*) echo "$id" ;;
    *ls*boot-counter*) echo count; [ -z "$FAKE_CORRUPT" ] || echo count.corrupt ;;
    *reboot*) "$FAKE_DIR/power-on"; exit 255 ;; # 連線會斷掉
    *"kill -9 $(cat "$BMC/pid")"*)
        if [ -n "$FAKE_STAYS_DEAD" ]; then touch "$BMC/dead"; echo 0 > "$BMC/pid"; exit 0; fi
        [ -z "$FAKE_KILL_COUNTS" ] || echo "learn $((count + 1)) $id" > "$FAKE_FLASH"
        echo 300 > "$BMC/next" ;;
    *show*MainPID*)
        # systemd 晚一點才發現它死了，砍掉後第一次問，還是舊的
        if [ -e "$BMC/asked" ]; then
            mv "$BMC/next" "$BMC/pid"; rm "$BMC/asked"; echo 1 > "$BMC/restarts"
        elif [ -e "$BMC/next" ]; then
            touch "$BMC/asked"
        fi
        cat "$BMC/pid" ;;
    *show*NRestarts*) cat "$BMC/restarts" ;;
    *show*ActiveState*) if [ -e "$BMC/dead" ]; then echo failed; else echo active; fi ;;
    *show*ActiveEnter*) [ -n "$FAKE_NO_TIME" ] || echo 61000000 ;;
    *show*ExecMainStart*) echo 60500000 ;;
    *) echo "沒想到會有這個指令：$*" >&2; exit 1 ;;
esac
"""

# 假的 QEMU，一直跑到有人把它關掉。這裡的 sleep 是假的，所以用 tail 等
QEMU = r"""#!/bin/bash
echo "$*" >> "$FAKE_DIR/qemu.args"
exec tail -f /dev/null
"""

# 假的 flash-replay：Reset 途中寫了 3 筆，第 2 筆寫完才算換好。FAKE_CUT 是斷在各個位置之後的次數
REPLAY = r"""#!/bin/bash
if [ $# -eq 1 ]; then
    if [ -e "$BMC/written" ]; then echo 13; else echo 10; fi
    exit 0
fi
echo "$3" >> "$FAKE_DIR/points"
counts=(${FAKE_CUT:-3 3 0 0})
# 同一塊 flash，machine-id 相同。FAKE_WIPED 是斷在這個位置之後，可寫區整個重來
read -r _ _ id < "$(dirname "$1")/flash.mtd"
[ "$3" != "$FAKE_WIPED" ] || id=new
echo "learn ${counts[$(($3 - 10))]} $id" > "$4"
"""

DIFF = r"""#!/bin/bash
files=${FAKE_ADDED-$FAKE_EXPECTED}
[ "$files" != broken ] || { echo "不是 image" >&2; exit 2; }
echo "已知  不同：/usr/lib/os-release  內容（時間）"
[ -z "$files" ] || tr , '\n' <<< "$files" | sed 's/^/只在後者  /'
for file in ${FAKE_CHANGED-/usr/bin/bmcweb}; do echo "不同  $file  內容，大小都是 9 byte"; done
echo "檔案系統：總共 2662 個，2657 個相同"
exit 1
"""

ACCEPT = r"""#!/bin/bash
echo "$(basename "$0") $2" >> "$FAKE_DIR/accepts"
echo "$BMC_MACHINE" >> "$FAKE_DIR/machines"
echo "| 前一步的表 | x | ✅ |"
[ "$(basename "$0")" != "$FAKE_BROKEN_STEP" ] || exit "${FAKE_CODE:-1}"
"""


class AcceptStep07(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir)
        repo = self.dir / "repo"
        for name, text in (("repo/scripts/boot-bmc.sh", BOOT), ("repo/tools/image-diff", DIFF),
                           ("repo/tools/flash-replay", REPLAY), ("repo/bin/sshpass", SSHPASS),
                           ("repo/bin/qemu", QEMU), ("repo/bin/sleep", "#!/bin/bash\n"),
                           ("repo/bin/ipmitool", ""), ("repo/bin/curl", ""),
                           ("repo/scripts/accept-step03.sh", ACCEPT), ("repo/scripts/accept-step04.sh", ACCEPT),
                           ("power-on", POWER_ON)):
            path = self.dir / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
            path.chmod(0o755)
        shutil.copy(ROOT / "scripts/accept-step07.sh", repo / "scripts")
        self.script = repo / "scripts/accept-step07.sh"
        self.plain, self.learn = self.dir / "plain.mtd", self.dir / "learn.mtd"
        self.make_image(self.plain, "plain", 21_000_000)
        self.make_image(self.learn, "learn", 21_030_000)
        self.env = dict(os.environ, FAKE_DIR=str(self.dir), FAKE_EXPECTED=ADDED,
                        PATH=f"{repo}/bin:{os.environ['PATH']}")

    @staticmethod
    def make_image(path, kind, used):
        # 第一行給假的 BMC 看。squashfs 從 4864 KiB 開始，第 40 個 byte 起的 8 個是它用了多大
        data = bytearray(4864 * 1024 + 96)
        text = f"{kind} 0\n".encode()
        data[:len(text)] = text
        data[4864 * 1024:4864 * 1024 + 4] = b"hsqs"
        data[4864 * 1024 + 40:4864 * 1024 + 48] = used.to_bytes(8, "little")
        path.write_bytes(data)

    def run_script(self, *options, images=None, **env):
        done = subprocess.run([self.script, *options, "qemu", *(images or (self.plain, self.learn))],
                              env=dict(self.env, **env), capture_output=True, text=True, timeout=100)
        self.out, self.err = done.stdout, done.stderr
        return done.returncode

    def failed(self):
        return [line.split("|")[1].strip() for line in self.out.splitlines() if "❌" in line]

    def lines(self, name):
        path = self.dir / name
        return path.read_text().splitlines() if path.exists() else []

    def assert_only(self, *rows):
        self.assertEqual(self.failed(), list(rows), self.out + self.err)

    def test_all_good(self):
        self.assertEqual(self.run_script(), 0, self.out + self.err)
        self.assert_only()
        self.assertIn("1、2、3", self.out)

    def test_other_board(self):
        # Step 15。自己的 machine 一定有開機計數器，沒有「沒有它的 image」可以比，其他的都要做
        self.assertEqual(self.run_script("-M", "ast2600-evb", images=(self.learn,)), 0, self.out + self.err)
        self.assert_only()
        rows = [line.split("|")[1].strip() for line in self.out.splitlines() if line.endswith("| ✅ |")]
        self.assertEqual(rows, ["每次都開得起來", "它自己花的時間", "第一次開機", "重開機兩次", "kill -9 之後", "Reset 之後馬上斷電",
                                "在 Reset 的每一筆寫入之間斷電", "Step 3 的驗收", "Step 4 的驗收"])
        self.assertEqual(set(self.lines("machines")), {"ast2600-evb"})
        self.assertEqual([line for line in self.lines("boots") if line.startswith("plain")], [])

    def test_other_board_that_does_not_boot(self):
        self.assertEqual(self.run_script("-M", "ast2600-evb", "-n", "2", images=(self.learn,), FAKE_FLAKY="learn.mtd"), 1)
        self.assertIn("每次都開得起來", self.failed())

    def test_other_board_takes_one_image(self):
        for options, images in ((("-M", "ast2600-evb"), None), ((), (self.learn,)), (("-M", ""), (self.learn,))):
            self.assertEqual(self.run_script(*options, images=images), 2)

    def test_romulus_is_the_default(self):
        self.assertEqual(self.run_script("-n", "1", BMC_MACHINE="something"), 0, self.out + self.err)
        self.assertEqual(set(self.lines("machines")), {"romulus-bmc"})

    def test_original_images_are_not_touched(self):
        before = self.plain.read_bytes(), self.learn.read_bytes()
        self.run_script("-n", "1")
        self.assertEqual((self.plain.read_bytes(), self.learn.read_bytes()), before)

    def test_boots_take_turns(self):
        self.assertEqual(self.run_script("-n", "2"), 0, self.out + self.err)
        self.assertEqual(self.lines("boots")[:4], ["plain plain.mtd", "learn learn.mtd"] * 2)

    def test_reboot_does_not_count(self):
        # 用同一個開機編號，服務不會加一。這裡是「重開機之後編號沒換」，所以要說連開機都沒發生
        self.assertEqual(self.run_script("-n", "1", FAKE_SAME_ID="1"), 1)
        self.assertIn("重開機兩次", self.failed())

    def test_counts_twice_per_boot(self):
        self.assertEqual(self.run_script("-n", "1", FAKE_STEP="2"), 1)
        self.assertIn("重開機兩次", self.failed())

    def test_not_restarted(self):
        self.assertEqual(self.run_script("-n", "1", FAKE_STAYS_DEAD="1"), 1)
        self.assertIn("kill -9 之後", self.failed())

    def test_restart_counts(self):
        self.assertEqual(self.run_script("-n", "1", FAKE_KILL_COUNTS="1"), 1)
        self.assertIn("kill -9 之後", self.failed())

    def test_reset_fails(self):
        self.assertEqual(self.run_script("-n", "1", FAKE_RESET_FAILS="1"), 1)
        self.assertIn("Reset 之後馬上斷電", self.failed())

    def test_reset_was_not_on_the_flash_yet(self):
        # 說成功了，斷電之後卻是舊的次數
        self.assertEqual(self.run_script("-n", "1", FAKE_LOST="1"), 1)
        self.assert_only("Reset 之後馬上斷電")

    def test_reset_writes_nothing(self):
        self.assertEqual(self.run_script("-n", "1", FAKE_RESET_LIES="1"), 1)
        self.assertIn("Reset 之後馬上斷電", self.failed())

    def test_same_flash_after_the_power_cut(self):
        # 全新的 flash，次數也是 1。要確認開的是斷電的那一塊，不是又從頭來過
        self.assertEqual(self.run_script("-n", "1"), 0, self.out + self.err)
        self.assertEqual(self.lines("boots").count("learn flash.mtd kept"), 2)

    def test_power_is_really_cut(self):
        # 正常關機的話，BMC 有機會把記憶體裡的寫完，就什麼都沒測到
        strange = self.dir / "qemu-8.2+dfsg (1)"
        strange.mkdir()
        shutil.copy(self.dir / "repo/bin/qemu", strange / "qemu")
        done = subprocess.run([self.script, "-n", "1", strange / "qemu", self.plain, self.learn], env=self.env,
                              capture_output=True, text=True, timeout=100)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        # 只有再開機的那一次是正常關的
        self.assertEqual(self.lines("clean-shutdowns").count("learn flash.mtd"), 1)

    def test_power_cut_that_missed(self):
        # 說要斷電，卻沒有砍到
        text = self.script.read_text()
        self.script.write_text(text.replace("kill -KILL", "false"))
        self.assertNotEqual(self.script.read_text(), text)
        self.assertEqual(self.run_script("-n", "1"), 1)
        self.assertIn("Reset 之後馬上斷電", self.failed())

    def test_every_write_is_logged(self):
        self.assertEqual(self.run_script("-n", "1"), 0, self.out + self.err)
        logged = [line for line in self.lines("qemu.args") if "blklogwrites" in line]
        self.assertEqual(len(logged), 1)
        self.assertRegex(logged[0], r"-drive if=mtd,driver=blklogwrites,\S*file\.filename=\S+/flash\.mtd,\S+ -display none$")

    def test_new_flash_after_the_power_cut(self):
        text = self.script.read_text()
        self.script.write_text(text.replace('boot again -k -q "$QEMU" "$FLASH"', 'boot again -q "$QEMU" "$LEARN"'))
        self.assertNotEqual(self.script.read_text(), text)
        self.assertEqual(self.run_script("-n", "1"), 1)
        self.assertIn("Reset 之後馬上斷電", self.failed())

    def test_damaged_file_also_starts_from_one(self):
        # 內容損壞時服務從 1 開始數，看起來和歸零成功一樣，但會留下 count.corrupt
        self.assertEqual(self.run_script("-n", "1", FAKE_CORRUPT="1"), 1)
        self.assertIn("Reset 之後馬上斷電", self.failed())
        self.assertIn("在 Reset 的每一筆寫入之間斷電", self.failed())

    def test_every_write_is_a_place_to_cut(self):
        self.assertEqual(self.run_script("-n", "1"), 0, self.out + self.err)
        self.assertEqual(self.lines("points"), ["10", "11", "12", "13"])

    def test_fewer_places_to_cut(self):
        # 不管選幾個，頭尾都要有：開始時還是舊的，說成功之後一定是新的
        for places, points in (("2", ["10", "13"]), ("3", ["10", "11", "13"]), ("99", ["10", "11", "12", "13"])):
            for name in ("boots", "points"):
                (self.dir / name).unlink(missing_ok=True)
            self.assertEqual(self.run_script("-n", "1", "-c", places), 0, self.out + self.err)
            self.assertEqual(self.lines("points"), points)

    def test_half_a_file_after_a_cut(self):
        # 換成新的之後，不會再變回舊的
        self.assertEqual(self.run_script("-n", "1", FAKE_CUT="3 0 3 0"), 1)
        self.assert_only("在 Reset 的每一筆寫入之間斷電")

    def test_wiped_flash_after_a_cut(self):
        # 可寫區壞到整個重來，次數也是 1，也沒有 count.corrupt
        self.assertEqual(self.run_script("-n", "1", FAKE_WIPED="12"), 1)
        self.assert_only("在 Reset 的每一筆寫入之間斷電")

    def test_no_time_of_its_own(self):
        self.assertEqual(self.run_script("-n", "1", FAKE_NO_TIME="1"), 1)
        self.assert_only("它自己花的時間")

    def test_wrong_count_after_a_cut(self):
        for counts in ("3 3 7 0", "3 3 3 3", "0 0 0 0"):
            (self.dir / "boots").unlink(missing_ok=True)
            self.assertEqual(self.run_script("-n", "1", FAKE_CUT=counts), 1, counts)
            self.assert_only("在 Reset 的每一筆寫入之間斷電")

    def test_extra_file(self):
        self.assertEqual(self.run_script("-n", "1", FAKE_ADDED=ADDED + ",/usr/bin/boot-counter-test"), 1)
        self.assert_only("多了哪些檔案")
        self.assertIn("boot-counter-test", self.out)

    def test_missing_file(self):
        self.assertEqual(self.run_script("-n", "1", FAKE_ADDED=ADDED.replace("/usr/bin/boot-counter,", "")), 1)
        self.assert_only("多了哪些檔案")

    def test_changed_file(self):
        # layer 只改 bmcweb（Step 11 起），不該改到別人的檔案。bmcweb 沒有變的話，是 patch 沒有套上去
        for changed in ("/usr/bin/bmcweb /usr/bin/obmcutil", "/usr/bin/obmcutil", ""):
            (self.dir / "boots").unlink(missing_ok=True)
            self.assertEqual(self.run_script("-n", "1", FAKE_CHANGED=changed), 1)
            self.assert_only("多了哪些檔案")

    def test_too_big(self):
        self.make_image(self.learn, "learn", 22_000_000)
        self.assertEqual(self.run_script("-n", "1"), 1)
        self.assert_only("image 大了多少")

    def test_smaller(self):
        self.make_image(self.learn, "learn", 20_000_000)
        self.assertEqual(self.run_script("-n", "1"), 1)
        self.assert_only("image 大了多少")

    def times(self, image, *lines):
        (self.dir / f"{image}.times").write_text("\n".join(lines) + "\n")

    def boot_time(self, code, *learn, options=()):
        (self.dir / "boots").unlink(missing_ok=True)
        self.times("learn", *learn)
        self.assertEqual(self.run_script(*options), code, str(learn) + self.out)
        self.assert_only(*["開機時間"] * code)

    def test_boot_time(self):
        # 中位數是 70.5 和 86.0，容差是 2.5 和 15
        self.times("plain", "70.0 85.0", "71.0 90.0", "70.5 86.0")
        self.boot_time(0, "73.0 101.0", "73.0 101.0", "70.0 86.0")
        self.boot_time(1, "73.1 86.0", "73.1 86.0", "70.0 86.0")
        self.boot_time(1, "70.0 101.1", "70.0 101.1", "70.0 86.0")
        self.boot_time(0, "68.0 71.0", "68.0 71.0", "70.0 86.0")
        self.boot_time(1, "67.9 86.0", "67.9 86.0", "70.0 86.0")
        self.boot_time(1, "70.0 70.9", "70.0 70.9", "70.0 86.0")

    def test_one_slow_boot_is_not_the_service(self):
        self.times("plain", "70.0 85.0", "71.0 90.0", "70.5 86.0")
        self.boot_time(0, "70.0 86.0", "79.0 125.0", "70.0 86.0")
        # 沒有藏起來：每一次都印，由快到慢
        self.assertIn("有它 70.0 70.0 79.0", self.out)
        self.assertIn("有它 86.0 86.0 125.0", self.out)

    def test_boot_time_not_measured(self):
        # 兩邊都是空的，空的等於空的，不能算符合
        self.assertEqual(self.run_script("-n", "1", FAKE_NO_TIMES="1"), 1)
        self.assertIn("開機時間", self.failed())

    def test_boot_time_of_two_runs(self):
        # 兩次的中位數是平均
        self.times("plain", "70.0 85.0", "70.0 87.0")
        self.boot_time(0, "70.0 91.0", "70.0 111.0", options=("-n", "2"))
        self.boot_time(1, "70.0 91.0", "70.0 111.4", options=("-n", "2"))

    def test_new_image_never_gets_ready(self):
        self.assertEqual(self.run_script("-n", "1", FAKE_NOT_READY="learn"), 1)
        for row in ("開機時間", "第一次開機", "重開機兩次", "kill -9 之後", "Reset 之後馬上斷電"):
            self.assertIn(row, self.failed())

    def test_ready_only_sometimes(self):
        for image in ("plain", "learn"):
            (self.dir / "boots").unlink(missing_ok=True)
            self.assertEqual(self.run_script(FAKE_FLAKY=f"{image}.mtd"), 1)
            self.assertIn("開機時間", self.failed())

    def test_one_of_the_cuts_never_gets_ready(self):
        self.assertEqual(self.run_script("-n", "1", FAKE_FLAKY="cut.mtd"), 1)
        self.assert_only("在 Reset 的每一筆寫入之間斷電")

    def test_old_image_never_gets_ready(self):
        self.assertEqual(self.run_script("-n", "1", FAKE_NOT_READY="plain"), 1)
        self.assertIn("開機時間", self.failed())

    def test_first_boot_is_one(self):
        self.assertEqual(self.run_script("-n", "1", FAKE_STEP="2"), 1)
        self.assertIn("第一次開機", self.failed())

    def test_earlier_step_fails(self):
        for step, name in (("accept-step03.sh", "Step 3 的驗收"), ("accept-step04.sh", "Step 4 的驗收")):
            (self.dir / "boots").unlink(missing_ok=True)
            self.assertEqual(self.run_script("-n", "1", FAKE_BROKEN_STEP=step), 1)
            self.assert_only(name)
        self.assertEqual(self.lines("accepts")[0], f"accept-step03.sh {self.learn}")

    def test_earlier_step_cannot_run(self):
        # 少了工具不是「不符合」
        self.assertEqual(self.run_script("-n", "1", FAKE_BROKEN_STEP="accept-step04.sh", FAKE_CODE="2"), 2)

    def test_missing_tool_is_said_at_once(self):
        # 只剩下一定要有的指令。少了 ipmitool，不能等開了五十分鐘的機才說
        few = self.dir / "few"
        few.mkdir()
        for tool in ("bash", "dirname", "sed", "cat"):
            (few / tool).symlink_to(shutil.which(tool))
        for name in ("sshpass", "ipmitool", "curl"):
            for tool in {"sshpass", "ipmitool", "curl"} - {name}:
                (few / tool).unlink(missing_ok=True)
                (few / tool).symlink_to(self.dir / "repo/bin" / tool)
            (few / name).unlink(missing_ok=True)
            self.assertEqual(self.run_script(PATH=str(few)), 2, self.err)
            self.assertIn(name, self.err)
        self.assertFalse(self.lines("boots"))

    def test_diff_cannot_run(self):
        self.assertEqual(self.run_script(FAKE_ADDED="broken"), 2)
        self.assertFalse(self.lines("boots"))

    def test_environment_problem_stops_at_once(self):
        self.assertEqual(self.run_script(FAKE_ENV="1"), 2)
        self.assertFalse(self.lines("accepts"))

    def test_same_image_twice(self):
        self.assertEqual(self.run_script(images=(self.learn, self.learn)), 2)

    def test_usage(self):
        for args in ([], ["qemu", self.plain], ["-n", "0", "qemu", self.plain, self.learn],
                     ["-c", "1", "qemu", self.plain, self.learn], ["-c", "x", "qemu", self.plain, self.learn],
                     ["-y", "qemu", self.plain, self.learn], ["qemu", self.dir / "none", self.learn]):
            done = subprocess.run([self.script, *args], env=self.env, capture_output=True, text=True)
            self.assertEqual(done.returncode, 2, args)
            self.assertNotEqual(done.stderr, "")


if __name__ == "__main__":
    unittest.main()
