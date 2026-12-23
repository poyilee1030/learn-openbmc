#!/usr/bin/env python3
"""scripts/accept-step06.sh 的測試：驗收會不會放過不該放過的東西。BMC 和前幾步的驗收都是假的，約十秒跑完。

在 repo 根目錄執行：python3 tests/test_accept_step06.py
"""
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# 假的 boot-bmc.sh，輸出格式和真的一樣。$FAKE_DIR/<image>.times 一行一次開機：登入提示 Ready
#   FAKE_NOT_READY  這個 image 開不起來      FAKE_ENV  結束碼 2，像 port 被佔住
#   FAKE_FLAKY      這個 image 第二次開不起來  FAKE_STUCK  這個 image 的 QEMU 最後關不掉
BOOT = r"""#!/bin/bash
[ "$1" = -q ] && shift 2
image=$(basename "$1" .mtd)
shift
[ -z "$FAKE_ENV" ] || exit 2
echo "$image" >> "$FAKE_DIR/boots"
[ "$image" != "$FAKE_NOT_READY" ] || { echo "等了 300 秒還沒到 Ready" >&2; exit 1; }
n=$(grep -c "^$image$" "$FAKE_DIR/boots")
[ "$image$n" != "${FAKE_FLAKY}2" ] || { echo "等了 300 秒還沒到 Ready" >&2; exit 1; }
read -r login ready < <(sed -n "${n}p" "$FAKE_DIR/$image.times")
echo "login: ${login:-70.0} 秒"
echo "Ready: ${ready:-85.0} 秒"
echo "CurrentBMCState: xyz.openbmc_project.State.BMC.BMCState.Ready"
echo "VERSION_ID: $(cat "$FAKE_DIR/$image.version" 2> /dev/null || echo 3.2.0-dev-412)"
[ "$1" = -- ] || exit 0
shift
export FAKE_IMAGE=$image
"$@" || exit 1
[ "$image" != "$FAKE_STUCK" ]
"""

# 假的 sshpass：回答 journalctl。FAKE_HELLO 是有那句話的 image，FAKE_EMPTY 是什麼都沒回答的
SSHPASS = r"""#!/bin/bash
[[ $* == *journalctl*State.BMC* ]] || exit 1
[ "$FAKE_IMAGE" != "$FAKE_EMPTY" ] || exit 0
echo "Dec 23 11:00:01 romulus systemd[1]: Started Phosphor BMC State Manager."
[[ " $FAKE_HELLO " != *" $FAKE_IMAGE "* ]] || echo "Dec 23 11:00:02 romulus phosphor-bmc-state-manager[300]: Hello World"
"""

# 假的 image-diff。official 對 own 看 FAKE_DIFF，own 對 hello 看 FAKE_HELLO_DIFF：不同的檔案，逗號隔開
DIFF = r"""#!/bin/bash
echo "$*" >> "$FAKE_DIR/diffs"
files=$FAKE_DIFF
[[ $2 != *hello* ]] || files=$FAKE_HELLO_DIFF
[ "$files" != broken ] || { echo "不是 image" >&2; exit 2; }
echo "已知  不同：/etc/os-release  內容（時間）"
[ -z "$files" ] || tr , '\n' <<< "$files" | sed 's/^/不同  /; s/$/  內容，大小都是 9 byte/'
echo "檔案系統：總共 2000 個，1999 個相同"
[ -z "$files" ] || exit 1
"""

ACCEPT = r"""#!/bin/bash
echo "$(basename "$0") $*" >> "$FAKE_DIR/accepts"
echo "| 前一步的表 | x | ✅ |"
[ "$(basename "$0")" != "$FAKE_BROKEN_STEP" ]
"""
DAEMON = "/usr/libexec/phosphor-state-manager/phosphor-bmc-state-manager"


class AcceptStep06(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir)
        repo = self.dir / "repo"
        for name, text in (("scripts/boot-bmc.sh", BOOT), ("tools/image-diff", DIFF), ("bin/sshpass", SSHPASS),
                           ("scripts/accept-step03.sh", ACCEPT), ("scripts/accept-step04.sh", ACCEPT),
                           ("bin/qemu", "")):
            path = repo / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
            path.chmod(0o755)
        shutil.copy(ROOT / "scripts/accept-step06.sh", repo / "scripts")
        self.script = repo / "scripts/accept-step06.sh"
        self.images = [self.dir / f"{name}.mtd" for name in ("official", "own", "hello")]
        for image in self.images:
            image.write_text(image.name)
        self.env = dict(os.environ, FAKE_DIR=str(self.dir), FAKE_HELLO="hello", FAKE_HELLO_DIFF=DAEMON,
                        PATH=f"{repo}/bin:{os.environ['PATH']}")

    def run_script(self, *options, images=None, **env):
        done = subprocess.run([self.script, *options, "qemu", *(images or self.images)], env=dict(self.env, **env),
                              capture_output=True, text=True, timeout=60)
        self.out, self.err = done.stdout, done.stderr
        return done.returncode

    def failed(self):
        return [line.split("|")[1].strip() for line in self.out.splitlines() if "❌" in line]

    def times(self, image, *lines):
        (self.dir / f"{image}.times").write_text("\n".join(lines) + "\n")

    def test_all_good(self):
        self.assertEqual(self.run_script(), 0, self.out + self.err)
        self.assertEqual(self.failed(), [])

    def test_boots_take_turns(self):
        # 輪流開，機器忽快忽慢時兩邊才會一起受影響
        self.assertEqual(self.run_script("-n", "2"), 0, self.out + self.err)
        self.assertEqual((self.dir / "boots").read_text().split(), ["official", "own"] * 2 + ["hello"])

    def test_earlier_steps_run_on_the_new_image(self):
        self.assertEqual(self.run_script(), 0)
        self.assertEqual((self.dir / "accepts").read_text().splitlines(),
                         [f"accept-step0{n}.sh qemu {self.images[1]}" for n in (3, 4)])

    def test_compares_the_right_images(self):
        self.assertEqual(self.run_script(), 0)
        official, own, hello = self.images
        self.assertEqual((self.dir / "diffs").read_text().splitlines(), [f"{official} {own}", f"{own} {hello}"])

    def test_new_image_never_gets_ready(self):
        self.assertEqual(self.run_script(FAKE_NOT_READY="own"), 1)
        self.assertIn("自己編的到 Ready", self.failed())

    def test_official_never_gets_ready(self):
        # 沒有對照組，就不能說「一樣快」
        self.assertEqual(self.run_script(FAKE_NOT_READY="official"), 1)
        self.assertIn("開機時間", self.failed())

    def test_ready_only_sometimes(self):
        self.assertEqual(self.run_script(FAKE_FLAKY="own"), 1)
        self.assertEqual(self.failed(), ["自己編的到 Ready"])
        (self.dir / "boots").unlink()
        self.assertEqual(self.run_script(FAKE_FLAKY="official"), 1)
        self.assertEqual(self.failed(), ["開機時間"])

    def test_slower_within_tolerance(self):
        self.times("official", "70.0 85.0", "71.0 90.0", "70.5 86.0")
        self.times("own", "73.5 105.0", "70.0 86.0", "67.5 70.0")
        self.assertEqual(self.run_script(), 0, self.out)

    def test_login_out_of_tolerance(self):
        self.times("official", "70.0 85.0", "71.0 90.0", "70.5 86.0")
        for slow in ("73.6 86.0", "67.4 86.0"):
            self.times("own", "70.0 86.0", slow, "70.0 86.0")
            (self.dir / "boots").unlink(missing_ok=True)
            self.assertEqual(self.run_script(), 1, slow)
            self.assertEqual(self.failed(), ["開機時間"])

    def test_ready_out_of_tolerance(self):
        self.times("official", "70.0 85.0", "71.0 90.0", "70.5 86.0")
        for slow in ("70.0 105.1", "70.0 69.9"):
            self.times("own", "70.0 86.0", "70.0 86.0", slow)
            (self.dir / "boots").unlink(missing_ok=True)
            self.assertEqual(self.run_script(), 1, slow)
            self.assertEqual(self.failed(), ["開機時間"])

    def test_three_digit_seconds(self):
        # 當成文字比的話，"100.0" 會排在 "99.0" 前面
        self.times("official", "99.0 109.0", "100.0 110.0", "99.5 109.5")
        self.times("own", "102.6 110.0", "99.0 109.0", "99.0 109.0")
        self.assertEqual(self.run_script(), 1)
        self.assertEqual(self.failed(), ["開機時間"])

    def test_other_version(self):
        (self.dir / "own.version").write_text("851a1c4d56\n")
        self.assertEqual(self.run_script(), 1)
        self.assertEqual(self.failed(), ["版本"])

    def test_unexplained_difference(self):
        self.assertEqual(self.run_script(FAKE_DIFF="/usr/bin/bmcweb,/usr/bin/x"), 1)
        self.assertEqual(self.failed(), ["內容和官方比"])
        self.assertIn("/usr/bin/bmcweb", self.out)

    def test_diff_cannot_run(self):
        # 少了 squashfs-tools，或檔案不是 image。不是「不符合」，也不能等開完六次機才說
        self.assertEqual(self.run_script(FAKE_DIFF="broken"), 2)
        self.assertFalse((self.dir / "boots").exists())
        self.assertEqual(self.run_script(FAKE_HELLO_DIFF="broken"), 2)

    def test_earlier_step_fails(self):
        for step, name in (("accept-step03.sh", "Step 3 的驗收"), ("accept-step04.sh", "Step 4 的驗收")):
            self.assertEqual(self.run_script(FAKE_BROKEN_STEP=step), 1)
            self.assertEqual(self.failed(), [name])

    def test_no_hello(self):
        self.assertEqual(self.run_script(FAKE_HELLO=""), 1)
        self.assertEqual(self.failed(), ["Hello World"])

    def test_hello_everywhere(self):
        # 沒改過的 image 也有那句話，就不能證明是自己加的
        self.assertEqual(self.run_script(FAKE_HELLO="own hello"), 1)
        self.assertEqual(self.failed(), ["Hello World"])

    def test_empty_journal(self):
        # 沒讀到 log，不能當成「沒有那句話」
        self.assertEqual(self.run_script(FAKE_EMPTY="own"), 1)
        self.assertIn("Hello World", self.failed())

    def test_hello_image_does_not_shut_down(self):
        self.assertEqual(self.run_script(FAKE_STUCK="hello"), 1)
        self.assertEqual(self.failed(), ["Hello World"])

    def test_hello_image_never_gets_ready(self):
        self.assertEqual(self.run_script(FAKE_NOT_READY="hello"), 1)
        self.assertEqual(self.failed(), ["Hello World"])

    def test_hello_changed_something_else(self):
        for files in (f"{DAEMON},/usr/bin/bmcweb", "/usr/bin/bmcweb", ""):
            self.assertEqual(self.run_script(FAKE_HELLO_DIFF=files), 1, files)
            self.assertEqual(self.failed(), ["Hello World 改到的檔案"])

    def test_same_image_twice(self):
        # 把官方的 image 當成自己編的交出來，什麼都會一樣，也什麼都沒證明
        official, _, hello = self.images
        self.assertEqual(self.run_script(images=[official, official, hello]), 2)

    def test_environment_problem_stops_at_once(self):
        self.assertEqual(self.run_script(FAKE_ENV="1"), 2)
        self.assertFalse((self.dir / "accepts").exists())

    def test_usage(self):
        for args in ([], ["qemu", *self.images[:2]], ["-n", "0", "qemu", *self.images], ["-y", "qemu", *self.images]):
            done = subprocess.run([self.script, *args], env=self.env, capture_output=True, text=True)
            self.assertEqual(done.returncode, 2, args)
            self.assertIn("accept-step06.sh", done.stderr)

    def test_missing_image(self):
        self.assertEqual(self.run_script(images=[self.dir / "nope.mtd", *self.images[1:]]), 2)


if __name__ == "__main__":
    unittest.main()
