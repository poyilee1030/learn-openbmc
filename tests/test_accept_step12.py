#!/usr/bin/env python3
"""scripts/accept-step12.sh 的測試：驗收會不會放過不該放過的東西。用錄下來的 console，不開機，約半分鐘。

在 repo 根目錄執行：python3 tests/test_accept_step12.py
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_boot_timeline import EVB, SSHPASS  # noqa: E402  假的 BMC，時鐘比外面慢

ROOT = Path(__file__).resolve().parent.parent

# 假的 boot-bmc.sh。console 是錄下來的，tools/boot-timeline 是真的，所以兩邊的格式對不上就會紅。
# FAKE_BUG 是「第幾次:哪裡不對」，第幾次是 all 就每一次都是：
#   no-kernel   console 少了 kernel 那一行       late-systemd  systemd 的前兩行沒有出現
#   login       說的登入提示晚 1.5 秒           early-ready   說 Ready 的時候，BMC 其實還沒到
#   late-ready  Ready 之後 32 秒才問到          no-boot       沒開起來
#   leftover    都做完了，QEMU 卻關不掉
#   busy-port   環境有問題                    still-slow    第二次開機沒有比較快
#   lucky       第一次開機就比第二次還快
BOOT = r"""#!/usr/bin/env python3
import os, re, subprocess, sys, time
from pathlib import Path
here = Path(os.environ["FAKE_DIR"])
with open(here / "boots", "a") as f:
    print(*sys.argv[1:], file=f)
n = len((here / "boots").read_text().splitlines())
which, _, bug = os.environ.get("FAKE_BUG", "").partition(":")
if which not in ("all", str(n)):
    bug = ""
if bug == "busy-port":
    sys.exit(2)
if bug == "no-boot":
    sys.exit(1)
image = Path(sys.argv[sys.argv.index("--") - 1])
if "-k" in sys.argv: # flash 會留著：第二次開機比較快
    if image.read_text() == "used":
        os.environ["FAKE_EARLY"] = "-1" if bug == "still-slow" else "10"
    image.write_text("used")
if bug == "lucky":
    os.environ["FAKE_EARLY"] = "11"
log = Path(os.environ["FAKE_LOG"]).read_bytes()
start = time.time() - 70
log = re.sub(rb"^# .*", b"# 0 = %.3f" % start, log)
if bug == "no-kernel":
    log = log.replace(b"Starting kernel", b"XX")
if bug == "late-systemd":
    log = re.sub(rb"(?m)^13\.2\d+\t.*\n", b"", log)
os.environ |= {"BMC_CONSOLE": str(here / "console"), "FAKE_START": str(start), "FAKE_RATE": "1.2", "FAKE_ZERO": "5.66"}
(here / "console").write_bytes(log)
print("QEMU: QEMU emulator version 0.0.0 (fake)")
print("SHA-256: 0")
print("login:", 56.9 if bug == "login" else 55.4, "秒")
print("Ready:", {"early-ready": 60.0, "late-ready": 100.0, "lucky": 58.0}.get(bug, 69.8), "秒")
print("multi-user: 51.6 秒", flush=True)
failed = subprocess.run(sys.argv[sys.argv.index("--") + 1:]).returncode
sys.exit(1 if failed or bug == "leftover" else 0)
"""

# 假的 tools/bmc-analyze，每一行是真的 systemd-analyze 印的樣子
ANALYZE = r"""#!/bin/bash
echo "$*" >> "$FAKE_DIR/analyze"
[ "$FAKE_ANALYZE" != empty ] || exit 0
[ "$FAKE_ANALYZE" != fail ] || exit 1
[ "${BMC_PASSWORD:-0penBmc}" = 0penBmc ] || exit 1
echo "1min 1.057s dropbearkey.service"
echo "17.676s xyz.openbmc_project.User.Manager.service"
echo " 9.986s dev-mtdblock4.device"
echo "  14ms sys-kernel-tracing.mount"
"""


class AcceptStep12(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir)
        for name in ("scripts", "tools", "bin", "tmp"):
            (self.dir / name).mkdir()
        shutil.copy(ROOT / "scripts/accept-step12.sh", self.dir / "scripts")
        shutil.copy(ROOT / "tools/boot-timeline", self.dir / "tools")
        for path, text in (("scripts/boot-bmc.sh", BOOT), ("tools/bmc-analyze", ANALYZE), ("bin/sshpass", SSHPASS)):
            (self.dir / path).write_text(text)
            (self.dir / path).chmod(0o755)
        self.image = self.dir / "evb.mtd"
        self.image.write_text("clean")

    def accept(self, *args, bug="", **env):
        done = subprocess.run([self.dir / "scripts/accept-step12.sh", *map(str, args or ("-n", 2, "my-qemu", self.image))],
                              text=True, capture_output=True, timeout=120,
                              env=os.environ | {"PATH": f"{self.dir}/bin:{os.environ['PATH']}", "FAKE_DIR": str(self.dir),
                                                "TMPDIR": str(self.dir / "tmp"), "FAKE_LOG": str(EVB), "FAKE_BUG": bug} | env)
        self.out, self.err = done.stdout, done.stderr
        return done.returncode

    def row(self, name):
        return next(line for line in self.out.splitlines() if line.startswith(f"| {name}"))

    def assert_only(self, name):
        """紅的只有這一列。"""
        bad = [line for line in self.out.splitlines() if "❌" in line]
        self.assertEqual(len(bad), 1, self.out + self.err)
        self.assertTrue(bad[0].startswith(f"| {name}"), bad[0])

    def test_everything_fine(self):
        self.assertEqual(self.accept(), 0, self.out + self.err)
        self.assertNotIn("❌", self.out)
        self.assertEqual(self.out.count("✅"), 7, self.out)
        # 每一段的範圍也要印，之後每一步拿來對照
        for name in ("通電", "SPL", "U-Boot", "kernel", "initramfs", "systemd"):
            self.assertRegex(self.out, rf"(?m)^\| {name} \| \d+\.\d\d 到 \d+\.\d\d \|")
        self.assertRegex(self.out, r"(?m)^\| `dropbearkey.service` \| 61\.1 \| 61\.1 \| 61\.1 \|")
        self.assertRegex(self.out, r"(?m)^CPU: ")

    def test_boots(self):
        self.assertEqual(self.accept(), 0, self.out + self.err)
        boots = (self.dir / "boots").read_text().splitlines()
        # 兩次乾淨的，再加一次接著用最後那一份 flash
        self.assertEqual(len(boots), 3)
        for boot in boots:
            self.assertIn("-M ast2600-evb -q my-qemu", boot)
        self.assertNotIn("-k", boots[0].split(" -- ")[0].split())
        self.assertIn("-k", boots[1].split())
        self.assertEqual(self.image.read_text(), "clean", "不能動到原本的 image")
        self.assertEqual(list((self.dir / "tmp").iterdir()), [], "暫存檔沒有清掉")

    def test_five_boots_by_default(self):
        self.assertEqual(self.accept("my-qemu", self.image), 0, self.out + self.err)
        self.assertEqual(len((self.dir / "boots").read_text().splitlines()), 6)
        self.assertIn("5 次", self.row("五段都有起點"))

    def test_missing_stage(self):
        for which in ("1", "2"):
            with self.subTest(which=which):
                (self.dir / "boots").unlink(missing_ok=True)
                self.assertEqual(self.accept(bug=f"{which}:no-kernel"), 1)
                self.assertIn("❌", self.row("五段都有起點"))

    def test_sum_that_does_not_match(self):
        self.assertEqual(self.accept(bug="2:login"), 1)
        self.assert_only("加起來就是登入提示")

    def test_ready_that_does_not_match(self):
        for bug in ("early-ready", "late-ready"):
            with self.subTest(bug=bug):
                (self.dir / "boots").unlink(missing_ok=True)
                self.assertEqual(self.accept(bug=f"1:{bug}"), 1)
                self.assert_only("Ready 對得上")

    def test_start_of_systemd_that_does_not_match(self):
        self.assertEqual(self.accept(bug="2:late-systemd"), 1)
        self.assert_only("systemd 的起點對得上")

    def test_no_slow_services(self):
        for how in ("empty", "fail"):
            with self.subTest(how=how):
                (self.dir / "boots").unlink(missing_ok=True)
                self.assertEqual(self.accept(FAKE_ANALYZE=how), 1)
                self.assertIn("❌", self.row("最慢的服務"))
                # 問不到要算進結束碼。問到了、裡面是空的，不算
                self.assertIn("❌" if how == "fail" else "✅", self.row("每一次都順利結束"))

    def test_second_boot_that_is_not_faster(self):
        self.assertEqual(self.accept(bug="3:still-slow"), 1)
        self.assert_only("同一份 flash 再開一次比較快")

    def test_one_lucky_first_boot(self):
        # 真的遇過：五次第一次開機裡，有一次只比第二次開機慢 0.4 秒
        self.assertEqual(self.accept(bug="1:lucky"), 0, self.out + self.err)

    def test_boot_that_fails(self):
        for which in ("1", "3"):
            with self.subTest(which=which):
                (self.dir / "boots").unlink(missing_ok=True)
                self.assertEqual(self.accept(bug=f"{which}:no-boot"), 1)
                self.assertIn("❌", self.out)

    def test_boot_that_ends_badly(self):
        # 表都印出來了，最後才失敗。每一列都對，也不能算通過
        for which in ("1", "3"):
            with self.subTest(which=which):
                (self.dir / "boots").unlink(missing_ok=True)
                self.assertEqual(self.accept(bug=f"{which}:leftover"), 1)
                self.assert_only("每一次都順利結束")

    def test_password_of_another_bmc(self):
        self.assertEqual(self.accept(BMC_PASSWORD="other"), 0, self.out + self.err)

    def test_nothing_boots(self):
        self.assertEqual(self.accept(bug="all:no-boot"), 1)
        self.assertNotIn("✅", self.out)
        self.assertNotIn("Traceback", self.err)

    def test_environment(self):
        self.assertEqual(self.accept(bug="1:busy-port"), 2)
        self.assertEqual(len((self.dir / "boots").read_text().splitlines()), 1)

    def test_usage(self):
        for args in (["only-qemu"], ["-n", "0", "q", self.image], ["-n", "x", "q", self.image], ["-z", "q", self.image],
                     ["q", self.dir / "missing"]):
            with self.subTest(args=[str(a) for a in args]):
                self.assertEqual(self.accept(*args), 2)
                self.assertNotEqual(self.err, "")
        self.assertFalse((self.dir / "boots").exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
