#!/usr/bin/env python3
"""tools/boot-timeline 和 tools/bmc-analyze 的測試。用錄下來的 console，不用開 BMC，約十秒。

在 repo 根目錄執行：python3 tests/test_boot_timeline.py
真的開機由 scripts/accept-step12.sh 驗收。

tests/recorded/*-console.log 是真的開機錄的，每行前面是啟動 QEMU 之後的秒數。
只拿掉了 systemd 那三百行「Starting…」「OK…」，其他一個字都沒改。
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_loader
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
TOOL = ROOT / "tools/boot-timeline"
LOADER = SourceFileLoader("boot_timeline", str(TOOL))
timeline = module_from_spec(spec_from_loader("boot_timeline", LOADER))
LOADER.exec_module(timeline)
ANALYZE = ROOT / "tools/bmc-analyze"
EVB = ROOT / "tests/recorded/evb-console.log"
ROMULUS = ROOT / "tests/recorded/romulus-console.log"
STAGES = ["通電", "SPL", "U-Boot", "kernel", "initramfs", "systemd"]

# 假的 sshpass。BMC 的時鐘從 QEMU 啟動後 FAKE_ZERO 秒開始走，外面過 FAKE_RATE 秒它才走 1 秒。
# 其他的照錄到的格式說：systemctl show 的「名稱=微秒」，和 journalctl -o short-monotonic 的一行
SSHPASS = r'''#!/usr/bin/env python3
import os, sys, time
if os.environ.get("FAKE_HANG"):
    print("12.34 1.00", flush=True)
    time.sleep(30)
if os.environ.get("FAKE_REFUSED"):
    sys.exit("ssh: connect to host 127.0.0.1 port 2222: Connection refused")
get = lambda name: float(os.environ[name])
for _ in range(5):
    now = (time.time() - get("FAKE_START") - get("FAKE_ZERO")) / get("FAKE_RATE")
    print(f"{now:.2f} 9.04", flush=True)
    time.sleep(0.05)
print("UserspaceTimestampMonotonic=6115000")
early = int(os.environ.get("FAKE_EARLY", 0)) # Ready 早幾秒，accept-step12.sh 的測試用
if os.environ.get("FAKE_NOT_READY") == "all":
    print("ActiveEnterTimestampMonotonic=0")
else:
    print(f"ActiveEnterTimestampMonotonic={51647000 - early * 1000000}")
if not os.environ.get("FAKE_NOT_READY"):
    print(f"[   {51.903941 - early:.6f}] evb-ast2600 phosphor-bmc-state-manager[370]: BMC_READY")
    print("[   99.000000] evb-ast2600 phosphor-bmc-state-manager[370]: Setting the BMCState field to BMC_READY")
'''


def rows(text):
    """輸出的表：{階段: (開始, 花多久)}，沒有「花多久」的是 None。"""
    found = {}
    for line in text.splitlines():
        if m := re.match(r"(\S+)\s+(\d+\.\d\d)(?:\s+(\d+\.\d\d))?(?:\s|$)", line):
            found[m[1]] = (float(m[2]), m[3] and float(m[3]))
    return found


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir)

    def run_tool(self, *args, **env):
        done = subprocess.run([TOOL, *map(str, args)], text=True, capture_output=True, timeout=30,
                              env={k: v for k, v in os.environ.items() if k != "BMC_CONSOLE"} | env)
        self.out, self.err = done.stdout, done.stderr
        return done.returncode

    def log(self, text):
        path = self.dir / f"console{len(list(self.dir.iterdir()))}"  # 同一個測試裡可以有好幾份
        path.write_bytes(text)
        return path


class SavedConsole(Base):
    """給它一份存下來的 console，不用有 BMC。"""

    def test_evb(self):
        self.assertEqual(self.run_tool(EVB), 0, self.err)
        table = rows(self.out)
        self.assertEqual([name for name in table if name in STAGES], STAGES)
        # 每一段的開始，都是拿 grep 在錄下來的檔案裡找到的那一行
        self.assertEqual({k: v[0] for k, v in table.items()},
                         {"通電": 0.00, "SPL": 0.38, "U-Boot": 0.51, "kernel": 4.04, "initramfs": 9.24,
                          "systemd": 13.27, "登入提示": 55.18})

    def test_stages_add_up_to_the_login_prompt(self):
        for log, args in ((EVB, []), (ROMULUS, ["--no-spl"])):
            with self.subTest(log=log.name):
                self.assertEqual(self.run_tool(*args, log), 0, self.err)
                table = rows(self.out)
                total = sum(table[name][1] for name in STAGES if name in table)
                # 印出來的每一段都四捨五入到 0.01 秒，所以加起來最多差幾個 0.01
                self.assertAlmostEqual(total, table["登入提示"][0], delta=0.04)

    def test_romulus_has_no_spl(self):
        # AST2500 直接從 U-Boot 開始。沒有說好的話要當成少了一段，不能默默放過
        self.assertEqual(self.run_tool(ROMULUS), 1)
        self.assertIn("SPL", self.err)
        self.assertIn("--no-spl", self.err)
        self.assertEqual(self.run_tool("--no-spl", ROMULUS), 0, self.err)
        self.assertNotIn("SPL", rows(self.out))

    def test_no_spl_does_not_hide_one(self):
        self.assertEqual(self.run_tool("--no-spl", EVB), 1)
        self.assertIn("SPL", self.err)

    def test_systemd_starts_before_its_first_sentence(self):
        # systemd 先問終端機幾個問題，等不到回答，過一秒多才在同一行接著說「running in system mode」。
        # 起點要看那一行的第一個字，不是那句話的時間
        self.assertEqual(self.run_tool("--no-spl", ROMULUS), 0, self.err)
        line = next(x for x in ROMULUS.read_bytes().splitlines() if b"running in system mode" in x)
        self.assertEqual(rows(self.out)["systemd"][0], round(float(line.split(b"\t")[0]), 2))

    def test_each_missing_stage_is_noticed(self):
        text = EVB.read_bytes()
        for name, mark in (("SPL", b"U-Boot SPL 2019"), ("U-Boot", b"U-Boot 2019"), ("kernel", b"Starting kernel"),
                           ("initramfs", b"Run /init"), ("systemd", b"systemd[1]: "), ("登入提示", b" login: ")):
            with self.subTest(name=name):
                self.assertEqual(self.run_tool(self.log(text.replace(mark, b"XX"))), 1)
                self.assertRegex(self.err, rf"{re.escape(name)}\b")

    def test_order(self):
        # 每一段都要在前一段之後。kernel 的那一行搬到最後面，它後面就沒有 initramfs 了
        lines = EVB.read_bytes().splitlines(keepends=True)
        kernel = next(x for x in lines if b"Starting kernel" in x)
        lines.remove(kernel)
        self.assertEqual(self.run_tool(self.log(b"".join(lines) + b"\n" + kernel)), 1)
        self.assertIn("initramfs", self.err)

    def test_prompt_is_not_any_line_about_login(self):
        text = EVB.read_bytes().replace(b"\n51.049\t", b"\n51.000\tStarting user login: greeter\n51.049\t")
        self.assertEqual(self.run_tool(self.log(text)), 0, self.err)
        self.assertEqual(rows(self.out)["登入提示"][0], 55.18)

    def test_the_last_boot_counts(self):
        # 重開機之後，同一份 console 裡有兩次。BMC 的 journal 講的是最後一次
        first = EVB.read_bytes()
        later = re.sub(rb"(?m)^(\d+\.\d+)\t", lambda m: b"%.3f\t" % (float(m[1]) + 100), first.split(b"\n", 1)[1])
        self.assertEqual(self.run_tool(self.log(first + b"\n" + later)), 0, self.err)
        table = rows(self.out)
        self.assertNotIn("通電", table)  # 重開機沒有通電，前面那段是上一次的系統在關機
        self.assertEqual(table["SPL"][0], 0)
        self.assertEqual(table["登入提示"][0], 54.80)

    def test_unfinished_reboot(self):
        first = EVB.read_bytes()
        self.assertEqual(self.run_tool(self.log(first + b"\n101.0\tU-Boot SPL 2019.04\n")), 1)
        self.assertIn("U-Boot", self.err)

    def test_usage(self):
        for args in ([self.dir / "missing"], [self.log(b"")], [self.log(b"U-Boot SPL 2019.04\nno times\n")],
                     [self.log(b"0.377\tU-Boot SPL 2019.04\n")], [EVB, EVB], ["--what"], []):
            with self.subTest(args=[str(a) for a in args]):
                self.assertEqual(self.run_tool(*args), 2)
                self.assertNotEqual(self.err, "")


class LiveBmc(Base):
    """不給檔案：用 BMC_CONSOLE 的那一份，再問 BMC 它自己記的時間。"""

    def setUp(self):
        super().setUp()
        (self.dir / "sshpass").write_text(SSHPASS)
        (self.dir / "sshpass").chmod(0o755)

    def live(self, log=EVB, rate=1.2, zero=5.66, ago=70, args=(), **env):
        # 錄的時候，開頭那一行是 QEMU 啟動的時刻。改成 ago 秒前，假的 BMC 才對得上
        start = time.time() - ago
        text = re.sub(rb"^# .*", b"# 0 = %.3f" % start, log.read_bytes())
        return self.run_tool(*args, BMC_CONSOLE=str(self.log(text)), PATH=f"{self.dir}:{os.environ['PATH']}",
                             FAKE_START=str(start), FAKE_RATE=str(rate), FAKE_ZERO=str(zero), **env)

    def test_bmc_time_is_converted(self):
        # QEMU 的 ast2600-evb 走得慢：BMC 說 51.90 秒，外面其實是 5.66 + 51.90 × 1.2
        self.assertEqual(self.live(), 0, self.err)
        table = rows(self.out)
        self.assertAlmostEqual(table["Ready"][0], 5.66 + 51.903941 * 1.2, delta=0.1)
        self.assertAlmostEqual(table["multi-user"][0], 5.66 + 51.647 * 1.2, delta=0.1)
        self.assertRegex(self.out, r"1\.20\d? 秒|1\.19\d 秒")

    def test_a_clock_that_keeps_time(self):
        self.assertEqual(self.live(ROMULUS, rate=1.0, zero=5.84, args=["--no-spl"]), 0, self.err)
        self.assertAlmostEqual(rows(self.out)["Ready"][0], 5.84 + 51.903941, delta=0.1)

    def test_own_record_of_systemd(self):
        # 6.115 秒是那次開機真的記的，換算後是 13.0。console 上看到的 13.27 不能差太遠
        self.assertEqual(self.live(), 0, self.err)
        self.assertRegex(self.out, r"早 0\.[23]\d 秒")

    def test_stages_are_still_there(self):
        self.assertEqual(self.live(), 0, self.err)
        self.assertEqual([name for name in rows(self.out) if name in STAGES], STAGES)

    def test_ready_can_come_before_the_prompt(self):
        # 同一份 flash 開第二次就會這樣。Ready 在 67.94 秒，把登入提示改到它後面
        later = self.dir / "later"
        later.write_bytes(EVB.read_bytes().replace(b"\n55.176\t", b"\n70.000\t"))
        self.assertEqual(self.live(later, ago=80), 0, self.err)
        self.assertRegex(self.out, r"登入提示之前 2\.0\d 秒")
        self.assertEqual(self.live(), 0, self.err)
        self.assertRegex(self.out, r"登入提示之後 12\.7\d 秒")

    def test_not_ready_yet(self):
        # 兩個都還沒有，和服務都好了、只差 BMC 還沒說 Ready
        for how in ("all", "ready"):
            with self.subTest(how=how):
                self.assertEqual(self.live(FAKE_NOT_READY=how), 1)
                self.assertEqual(self.err, "BMC 還沒到 Ready\n")

    def test_after_a_reboot(self):
        # 上一次開機的 kernel 也印過自己的時間，拿來換算這一次就錯了
        first = EVB.read_bytes()
        later = re.sub(rb"(?m)^(\d+\.\d+)\t", lambda m: b"%.3f\t" % (float(m[1]) + 100), first.split(b"\n", 1)[1])
        both = self.dir / "both"
        both.write_bytes(first + b"\n" + later)
        self.assertEqual(self.live(both, zero=105.66, ago=180), 0, self.err)
        # SPL 在 100.377 秒，重開機之後從它起算
        self.assertAlmostEqual(rows(self.out)["Ready"][0], 105.66 - 100.377 + 51.903941 * 1.2, delta=0.1)

    def test_kernel_line_from_just_now(self):
        # kernel 剛剛才印過東西。離現在太近，SSH 慢 0.05 秒就會把比例算歪，剛好同一刻的話還會除以 0
        lines = [(5.66 + 1.2 * up, b"[%12.6f] x" % up) for up in (0.5, 3.0, 25.0, 79.0, 79.8, 80.0)]
        now = 5.66 + 1.2 * 80 + 0.05
        rate, outside = timeline.bmc_clock(lines, [(1000 + now, 80.0), (1000 + now + 0.3, 80.2)], 1000)
        self.assertAlmostEqual(rate, 1.2, delta=0.005)
        self.assertAlmostEqual(outside(50.0), 5.66 + 1.2 * 50, delta=0.1)

    def test_bmc_that_stops_answering(self):
        # 連上了，說到一半就沒有下文。不能一直等下去
        env = {"PATH": f"{self.dir}:{os.environ['PATH']}", "FAKE_HANG": "1"}
        began = time.monotonic()
        with mock.patch.dict(os.environ, env), mock.patch.object(timeline, "PATIENCE", 1, create=True):
            with self.assertRaises(timeline.NoAnswer):
                timeline.ask_bmc("0penBmc")
        self.assertLess(time.monotonic() - began, 10)

    def test_bmc_does_not_answer(self):
        self.assertEqual(self.live(FAKE_REFUSED="1"), 2)
        self.assertIn("Connection refused", self.err)


class Follow(Base):
    """boot-bmc.sh 在背景用的：每一行出現時，前面加上那一刻的秒數。"""

    def follow(self, console, parent=None):
        self.out_path = self.dir / "times"
        code = f"import subprocess, sys, time; subprocess.Popen({[str(TOOL), '--follow', str(console)]!r}, " \
               f"stdout=open({str(self.out_path)!r}, 'wb')); time.sleep(float(sys.argv[1]))"
        proc = subprocess.Popen([sys.executable, "-c", code, str(parent)]) if parent else \
            subprocess.Popen([TOOL, "--follow", console], stdout=open(self.out_path, "wb"))
        self.addCleanup(proc.wait)
        self.addCleanup(proc.kill)
        return proc

    def wait_for(self, text, seconds=5):
        deadline = time.monotonic() + seconds
        while not self.out_path.exists() or text not in self.out_path.read_bytes():
            self.assertLess(time.monotonic(), deadline, f"等不到 {text}")
            time.sleep(0.01)

    def test_time_of_the_first_byte(self):
        # 倒數、登入提示、systemd 問終端機的那一行，都是先印一半。算第一個字出現的時候
        console = self.dir / "raw"
        console.write_bytes(b"")
        zero = time.time()
        self.follow(console)
        self.wait_for(b"# 0 = ")
        with open(console, "ab", buffering=0) as out:
            out.write(b"\r\nfirst")
            began = time.time()
            self.wait_for(b"first")
            time.sleep(2) # 算成最後一個字的話會差兩秒，下面准一秒的誤差
            out.write(b" half\r\nsecond\r\nbmc login: ")
            later = time.time()
            self.wait_for(b"bmc login: ")
        header, *lines = self.out_path.read_bytes().split(b"\n")
        start = float(header.split(b"=")[1])
        self.assertAlmostEqual(start, zero, delta=1)
        seen = {x.split(b"\t", 1)[1].strip(): start + float(x.split(b"\t")[0]) for x in lines if b"\t" in x}
        self.assertAlmostEqual(seen[b"first half"], began, delta=1)
        self.assertAlmostEqual(seen[b"second"], later, delta=1)
        self.assertAlmostEqual(seen[b"bmc login:"], later, delta=1)

    def test_bytes_that_are_not_text(self):
        console = self.dir / "raw"
        console.write_bytes(b"\xff\x00\xe6\n")
        self.follow(console)
        self.wait_for(b"\t\xff\x00\xe6\n")

    def test_does_not_outlive_the_script(self):
        console = self.dir / f"raw{os.getpid()}"
        console.write_bytes(b"x\n")
        self.follow(console, parent=0.5)
        self.wait_for(b"\tx")
        for _ in range(50):
            if subprocess.run(["pgrep", "-f", f"follow {console}"], stdout=subprocess.DEVNULL).returncode:
                return
            time.sleep(0.1)
        self.fail("叫它的程式結束了，它還在跑")


class BmcAnalyze(Base):
    """tools/bmc-analyze：替 systemd-analyze 準備好 ssh 的選項。"""

    def setUp(self):
        super().setUp()
        self.fakes = self.dir / "bin"
        self.fakes.mkdir()
        # systemd-analyze 自己從 PATH 找 ssh 來執行，所以假的也這樣做
        self.fake("systemd-analyze", 'echo "analyze $*"; ssh -xT -p 2222 -- root@127.0.0.1 systemd-stdio-bridge; exit ${FAKE_CODE:-0}')
        self.fake("ssh", 'echo "real ssh $*"')
        self.fake("sshpass", '[ "$1 $2" = "-p 0penBmc" ] || exit 9; shift 2; exec "$@"')

    def fake(self, name, body):
        (self.fakes / name).write_text(f"#!/bin/bash\n{body}\n")
        (self.fakes / name).chmod(0o755)

    def analyze(self, *args, path=None, **env):
        done = subprocess.run([ANALYZE, *args], text=True, capture_output=True, timeout=30,
                              env=os.environ | {"PATH": path or f"{self.fakes}:{os.environ['PATH']}",
                                                "TMPDIR": str(self.dir)} | env)
        self.out, self.err = done.stdout, done.stderr
        return done.returncode

    def test_arguments_go_through(self):
        self.assertEqual(self.analyze("critical-chain", "multi-user.target"), 0, self.err)
        said = re.search(r"^analyze (.*)$", self.out, re.M)[1]
        self.assertTrue(said.endswith("critical-chain multi-user.target"), said)
        self.assertIn("-H root@127.0.0.1:2222", said)

    def test_ssh_ignores_your_own_settings(self):
        # 每次開機 BMC 的 host key 都不同，照平常的設定會被 ssh 擋下來
        self.assertEqual(self.analyze("blame"), 0, self.err)
        said = re.search(r"^real ssh (.*)$", self.out, re.M)[1]
        for option in ("-F /dev/null", "StrictHostKeyChecking=no", "UserKnownHostsFile=/dev/null"):
            self.assertIn(option, said)
        self.assertTrue(said.endswith("-xT -p 2222 -- root@127.0.0.1 systemd-stdio-bridge"), said)

    def test_exit_code_and_clean_up(self):
        self.assertEqual(self.analyze("blame", FAKE_CODE="1"), 1)
        self.assertEqual([x.name for x in self.dir.iterdir()], ["bin"])

    def test_usage(self):
        self.assertEqual(self.analyze(), 2)
        self.assertIn("blame", self.err)

    def test_missing_program(self):
        for name in ("systemd-analyze", "ssh", "sshpass"):
            with self.subTest(name=name):
                bare = self.dir / f"bare-{name}"
                bare.mkdir()
                for tool in ("bash", "env", "mktemp", "rm", "sed", "cat", "chmod", "dirname"):
                    (bare / tool).symlink_to(shutil.which(tool))
                for other in {"systemd-analyze", "ssh", "sshpass"} - {name}:
                    (bare / other).symlink_to(self.fakes / other)
                self.assertEqual(self.analyze("blame", path=str(bare)), 2)
                self.assertIn(name, self.err)


if __name__ == "__main__":
    unittest.main(verbosity=2)
