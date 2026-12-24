#!/usr/bin/env python3
"""scripts/boot-bmc.sh 的測試。用假的 QEMU 和 sshpass，幾十秒跑完，不需要 image。

在 repo 根目錄執行：python3 tests/test_boot_bmc.py
真的開機由 scripts/accept-step01.sh 驗收。
"""
import hashlib
import os
import re
import shutil
import signal
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "boot-bmc.sh"
FAKES = ROOT / "tests" / "fakes"
IMAGE_BYTES = b"clean image"


class BootBmc(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir)
        self.image = self.dir / "image.mtd"
        self.image.write_bytes(IMAGE_BYTES)
        self.tmp = self.dir / "tmp"
        self.tmp.mkdir()
        # 每個測試用不同的 sleep 秒數，pgrep 才分得出是誰留下的
        self.sleep = f"98765.{os.getpid()}{time.monotonic_ns() % 10**6}"

    def start(self, *args, qemu="login", states="Ready", eeprom=""):
        env = dict(os.environ, PATH=f"{FAKES}:{os.environ['PATH']}", TMPDIR=str(self.tmp),
                   FAKE_DIR=str(self.dir), FAKE_QEMU=qemu, FAKE_STATES=states, FAKE_SLEEP=self.sleep,
                   FAKE_EEPROM=eeprom)
        return subprocess.Popen([SCRIPT, *map(str, args)], env=env, text=True,
                                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE)

    def run_script(self, *args, **kwargs):
        proc = self.start(*args, **kwargs)
        began = time.monotonic()
        try:
            self.out, self.err = proc.communicate(timeout=60)
        except subprocess.TimeoutExpired:
            proc.kill()
            subprocess.run(["pkill", "-f", self.sleep])
            self.fail("腳本 60 秒內沒有結束")
        self.seconds = time.monotonic() - began
        return proc.returncode

    def leftovers(self):
        return subprocess.run(["pgrep", "-f", self.sleep], capture_output=True, text=True).stdout.split()

    def wait_until(self, condition):
        for _ in range(100):
            if condition():
                return
            time.sleep(0.1)
        self.fail("等不到")

    # --- 正常開機 ---

    def test_ready(self):
        self.assertEqual(self.run_script(self.image), 0, self.err)
        for line in (r"^QEMU: QEMU emulator version 0\.0\.0",
                     rf"^SHA-256: {hashlib.sha256(IMAGE_BYTES).hexdigest()}$",
                     r"^login: \d+\.\d 秒$",
                     r"^Ready: \d+\.\d 秒$",
                     r"^multi-user: 61\.9 秒$",
                     r"^VERSION_ID: fake-1\.0$",
                     r"^CurrentBMCState: xyz\.openbmc_project\.State\.BMC\.BMCState\.Ready$"):
            self.assertRegex(self.out, re.compile(line, re.M))
        self.assertEqual(self.leftovers(), [])
        self.assertEqual(list(self.tmp.iterdir()), [], "成功時不該留下暫存檔")

    def test_waits_through_refused_and_not_ready(self):
        self.assertEqual(self.run_script(self.image, states="refused NotReady UpdateInProgress Ready"), 0, self.err)
        self.assertEqual((self.dir / "asked").read_text().strip(), "4")

    def test_original_image_is_never_given_to_qemu(self):
        self.run_script(self.image)
        args = (self.dir / "qemu.args").read_text()
        self.assertIn("if=mtd", args)
        self.assertNotIn(str(self.image), args)
        self.assertEqual(self.image.read_bytes(), IMAGE_BYTES)

    def test_keep_boots_the_file_itself(self):
        # -k：BMC 寫進 flash 的東西要留在這個檔案，所以不能給複本，結束後也不能刪掉
        self.assertEqual(self.run_script("-k", self.image), 0, self.err)
        self.assertIn(f"file={self.image},", (self.dir / "qemu.args").read_text())
        self.assertEqual(self.image.read_bytes(), IMAGE_BYTES)
        self.assertEqual(list(self.tmp.iterdir()), [])

    def test_keep_with_a_comma_in_the_name(self):
        # QEMU 用逗號分隔選項，名稱裡的逗號要寫兩次，不然會開到別的檔案
        image = self.dir / "a,b.mtd"
        image.write_bytes(IMAGE_BYTES)
        self.assertEqual(self.run_script("-k", image), 0, self.err)
        self.assertIn(f"file={self.dir}/a,,b.mtd,", (self.dir / "qemu.args").read_text())

    def test_keep_survives_a_failed_boot(self):
        self.assertEqual(self.run_script("-k", "-t", 2, self.image, qemu="silent"), 1)
        self.assertEqual(self.image.read_bytes(), IMAGE_BYTES)

    @unittest.skipIf(os.geteuid() == 0, "root 不受檔案權限限制")
    def test_keep_needs_a_writable_file(self):
        self.image.chmod(0o444)
        self.assertEqual(self.run_script("-k", self.image), 2)
        self.assertIn(str(self.image), self.err)

    def test_command_can_cut_the_power(self):
        # 指令自己把 QEMU 砍掉（模擬斷電）時，成不成功只看指令，不是 QEMU 還在不在
        code = self.run_script("-k", self.image, "--", "pkill", "-KILL", "-f", f"^sleep {self.sleep}")
        self.assertEqual(code, 0, self.err)
        self.assertEqual(self.leftovers(), [])

    def test_romulus_by_default(self):
        self.assertEqual(self.run_script(self.image), 0, self.err)
        self.assertIn("-M\nromulus-bmc\n-m\n256\n", (self.dir / "qemu.args").read_text())

    def test_other_machine(self):
        # 256 MiB 是 Romulus 那塊板子的，別的 machine 用 QEMU 預設的大小
        self.assertEqual(self.run_script("-M", "ast2600-evb", self.image), 0, self.err)
        args = (self.dir / "qemu.args").read_text().splitlines()
        self.assertEqual(args[args.index("-M") + 1], "ast2600-evb")
        self.assertNotIn("-m", args)

    def test_machine_from_the_environment(self):
        # 前幾步的驗收沒有 -M。設了 BMC_MACHINE，它們一個字不改也能換板子跑。有寫 -M 的話，聽 -M 的
        os.environ["BMC_MACHINE"] = "ast2600-evb"
        self.addCleanup(os.environ.pop, "BMC_MACHINE")
        self.assertEqual(self.run_script("-e", "none", self.image), 0, self.err)
        self.assertIn("-M\nast2600-evb\n", (self.dir / "qemu.args").read_text())
        self.assertEqual(self.run_script("-M", "romulus-bmc", self.image), 0, self.err)
        self.assertIn("-M\nromulus-bmc\n", (self.dir / "qemu.args").read_text())

    def test_command_gets_the_qemu_control_socket(self):
        # 開機後要改 QEMU 裡的硬體（例如感測器的溫度），指令要知道從哪裡連進去
        self.assertEqual(self.run_script(self.image, "--", "bash", "-c", "echo socket=$BMC_QMP"), 0, self.err)
        socket = re.search(r"^socket=(.+)$", self.out, re.M)[1]
        self.assertTrue(socket.startswith(f"{self.tmp}/"), "要在只有自己進得去的暫存目錄裡")
        args = (self.dir / "qemu.args").read_text().splitlines()
        self.assertEqual(args[args.index("-qmp") + 1], f"unix:{socket},server=on,wait=off")

    def test_long_temp_directory_still_boots(self):
        # socket 的路徑最多 107 byte。放不下時少的只有改硬體，不能連開機都不行
        deep = self.tmp / ("深" * 20) / ("d" * 60)
        deep.mkdir(parents=True)
        self.tmp = deep
        self.assertEqual(self.run_script(self.image, "--", "bash", "-c", "echo socket=${BMC_QMP-none}"), 0, self.err)
        self.assertIn("socket=none", self.out)
        self.assertNotIn("-qmp", (self.dir / "qemu.args").read_text())
        self.assertIn("TMPDIR", self.err)

    def test_ports_only_listen_on_localhost(self):
        self.run_script(self.image)
        forwards = re.findall(r"hostfwd=([^,\n]+)", (self.dir / "qemu.args").read_text())
        self.assertEqual(len(forwards), 3)
        for forward in forwards:
            self.assertIn(":127.0.0.1:", forward)

    # --- 到 Ready 之後執行指令 ---

    def test_command_runs_while_bmc_is_up(self):
        code = self.run_script(self.image, "--", "pgrep", "-c", "-f", f"^sleep {self.sleep}")
        self.assertEqual(code, 0, self.err)
        self.assertRegex(self.out, re.compile(r"^1$", re.M))
        self.assertEqual(self.leftovers(), [])

    def test_failing_command_fails_the_script(self):
        self.assertEqual(self.run_script(self.image, "--", "false"), 1)
        self.assertEqual(self.leftovers(), [])

    # --- 每一行 console 是第幾秒，Step 12 ---

    def test_command_gets_the_console_with_times(self):
        self.assertEqual(self.run_script(self.image, "--", "bash", "-c", "cat $BMC_CONSOLE"), 0, self.err)
        self.assertRegex(self.out, r"(?m)^# 0 = \d+\.\d+$")
        login = float(re.search(r"(?m)^(\d+\.\d+)\tromulus login: ", self.out)[1])
        said = float(re.search(r"login: (\d+\.\d) 秒", self.out)[1])
        # 0 要是啟動 QEMU 的那一刻，兩邊的秒數才比得起來。腳本每 0.5 秒看一次，所以它的比較晚
        self.assertLess(login, said + 0.1)
        self.assertLess(said - login, 1.5)

    def test_console_with_times_is_cleaned_up(self):
        self.assertEqual(self.run_script(self.image, "--", "bash", "-c", "echo at=$BMC_CONSOLE"), 0, self.err)
        path = Path(re.search(r"at=(.+)", self.out)[1])
        self.assertTrue(path.is_relative_to(self.tmp))
        self.assertFalse(path.exists())
        self.assertEqual(subprocess.run(["pgrep", "-f", str(self.tmp)], capture_output=True).stdout, b"")

    def test_boots_without_python(self):
        # 記時間要 python3。沒有的話照樣要能開機，只是沒有秒數
        bare = self.dir / "bare"
        bare.mkdir()
        for name in os.listdir("/usr/bin"):
            if not name.startswith("python"):
                (bare / name).symlink_to(f"/usr/bin/{name}")
        path, os.environ["PATH"] = os.environ["PATH"], str(bare)
        self.addCleanup(os.environ.__setitem__, "PATH", path)
        self.assertEqual(self.run_script(self.image, "--", "bash", "-c", "echo at=${BMC_CONSOLE-none}"), 0, self.err)
        self.assertIn("at=none", self.out)
        self.assertIn("python3", self.err)

    def test_boots_when_the_times_cannot_be_recorded(self):
        # python3 在，記時間的那支卻跑不起來，例如 python 太舊。要說出來，不要讓人白等，也不要給一份空的
        old = self.dir / "old"
        old.mkdir()
        (old / "python3").write_text("#!/bin/bash\necho SyntaxError >&2\nexit 1\n")
        (old / "python3").chmod(0o755)
        path, os.environ["PATH"] = os.environ["PATH"], f"{old}:{os.environ['PATH']}"
        self.addCleanup(os.environ.__setitem__, "PATH", path)
        self.assertEqual(self.run_script(self.image, "--", "bash", "-c", "echo at=${BMC_CONSOLE-none}"), 0, self.err)
        self.assertIn("at=none", self.out)
        self.assertIn("SyntaxError", self.err)
        self.assertLess(self.seconds, 4)

    # --- evb-ast2600 的 EEPROM，Step 10 ---

    def test_evb_has_an_eeprom_that_survives_a_reboot(self):
        # QEMU 自己放的那顆，BMC 重開機就清成 0。換成 at24c-eeprom，內容會留著，和真的一樣
        self.assertEqual(self.run_script("-M", "ast2600-evb", self.image), 0, self.err)
        args = (self.dir / "qemu.args").read_text().splitlines()
        self.assertEqual(args[args.index("-device") + 1], "at24c-eeprom,bus=aspeed.i2c.bus.7,address=0x50,rom-size=256")
        self.run_script(self.image)
        self.assertNotIn("eeprom", (self.dir / "qemu.args").read_text(), "Romulus 不能多出東西")

    def burned(self, *args):
        """跑一次，回傳 -- 後面的指令開始時，EEPROM 裡已經有什麼"""
        seen = self.dir / "seen"
        for old in (seen, self.dir / "eeprom"):
            old.unlink(missing_ok=True)
        code = self.run_script("-M", "ast2600-evb", *args, self.image, "--",
                               "bash", "-c", f"cat {self.dir}/eeprom > {seen} 2> /dev/null; true")
        self.assertEqual(code, 0, self.err)
        return seen.read_bytes()

    def test_evb_gets_the_identity_of_this_board(self):
        # 沒有身分的話，image 裡的設定用不上，連溫度感測器都沒有。前面幾步的指令都假設有
        fru = self.dir / "fru.bin"
        subprocess.run([ROOT / "tools/fru", "-o", fru], check=True)
        self.assertEqual(self.burned(), fru.read_bytes())
        self.assertRegex(self.out, "(?m)^FRU: ")

    def test_other_identity(self):
        other = self.dir / "other.bin"
        other.write_bytes(b"anything, also a broken one")
        self.assertEqual(self.burned("-e", other), other.read_bytes())

    def test_blank_eeprom(self):
        self.assertEqual(self.burned("-e", "none"), b"")
        self.assertNotIn("FRU: ", self.out)

    def test_eeprom_is_not_touched_without_a_command(self):
        # 到 Ready 就關機的話，沒有人會看
        self.assertEqual(self.run_script("-M", "ast2600-evb", self.image), 0, self.err)
        self.assertFalse((self.dir / "eeprom").exists())

    def test_eeprom_that_cannot_be_written(self):
        ran = self.dir / "ran"
        code = self.run_script("-M", "ast2600-evb", self.image, "--", "touch", ran, eeprom="broken")
        self.assertEqual(code, 1)
        self.assertIn("Connection timed out", self.err)
        self.assertFalse(ran.exists(), "身分沒寫進去，後面看到的都不能信")
        self.assertEqual(self.leftovers(), [])

    # --- 開不起來 ---

    def test_silent_image_times_out(self):
        self.assertEqual(self.run_script("-t", 3, self.image, qemu="silent"), 1)
        self.assertLess(self.seconds, 10)
        self.assertIn("3 秒", self.err)
        self.assertEqual(self.leftovers(), [])

    def test_never_ready_reports_last_state(self):
        self.assertEqual(self.run_script("-t", 3, self.image, states="NotReady"), 1)
        self.assertIn("BMCState.NotReady", self.err)
        self.assertTrue(self.err.endswith("\n"), "console 停在提示符號時，也要換行再把終端機還給你")
        self.assertEqual(self.leftovers(), [])

    def test_ssh_failure_shows_why(self):
        self.assertEqual(self.run_script("-t", 3, self.image, states="refused"), 1)
        self.assertIn("Permission denied (fake)", self.err)

    def test_quiesced_fails_without_waiting(self):
        # bmc_state_manager.cpp：進了 Quiesced，除了重開 BMC 就出不來，等下去沒有意義
        self.assertEqual(self.run_script("-t", 50, self.image, states="NotReady Quiesced"), 1)
        self.assertLess(self.seconds, 20)
        self.assertIn("Quiesced", self.err)
        self.assertEqual(self.leftovers(), [])

    def test_qemu_dying_fails_without_waiting(self):
        self.assertEqual(self.run_script("-t", 50, self.image, qemu="die"), 1)
        self.assertLess(self.seconds, 10)
        self.assertIn("device requires 33554432 bytes", self.err)

    def test_failure_keeps_console_log_but_not_image_copy(self):
        self.run_script("-t", 2, self.image, qemu="silent")
        kept = [p.name for p in self.tmp.rglob("*") if p.is_file()]
        self.assertIn("console.log", kept)
        self.assertNotIn("run.mtd", kept)

    # --- 中途被打斷 ---

    def test_signals_clean_up(self):
        for sig, code in ((signal.SIGTERM, 143), (signal.SIGINT, 130), (signal.SIGHUP, 129)):
            with self.subTest(sig=sig.name):
                proc = self.start("-t", 50, self.image, qemu="silent")
                self.wait_until(self.leftovers)
                proc.send_signal(sig)
                proc.communicate(timeout=30)
                self.assertEqual(proc.returncode, code)
                self.assertEqual(self.leftovers(), [])

    def assert_stops_quickly(self, proc, sig, code):
        began = time.monotonic()
        proc.send_signal(sig)
        proc.communicate(timeout=60)
        self.assertEqual(proc.returncode, code)
        self.assertLess(time.monotonic() - began, 5, "收到訊號後太久才結束")
        self.assertEqual(self.leftovers(), [])

    def test_signal_while_ssh_hangs(self):
        # bash 要等前景的指令結束才處理訊號，SSH 不能放在前景等
        proc = self.start(self.image, states="hang")
        self.wait_until(lambda: (self.dir / "asked").exists())
        self.assert_stops_quickly(proc, signal.SIGTERM, 143)

    def test_signal_while_command_runs(self):
        started = self.dir / "started"
        proc = self.start(self.image, "--", "bash", "-c", f"touch {started}; exec sleep 30")
        self.wait_until(started.exists)
        self.assert_stops_quickly(proc, signal.SIGTERM, 143)

    def test_command_can_still_be_interrupted(self):
        # 背景執行的指令預設會忽略 INT，那樣在 -- bash 裡按 Ctrl+C 就沒有用
        code = self.run_script(self.image, "--", "bash", "-c", "kill -INT $$; echo ignored")
        self.assertEqual(code, 1)
        self.assertNotIn("ignored", self.out)

    # --- 用法或環境有問題：一律 2，不能和「BMC 沒開起來」的 1 混在一起 ---

    def test_usage_errors(self):
        for args in ([], ["-t", "abc", self.image], ["-t", "0", self.image], ["-x", self.image],
                     [self.dir / "missing.mtd"], [self.image, "extra"],
                     ["-q", self.dir / "no-such-qemu", self.image], ["-M", "", self.image],
                     ["-M", "ast2600-evb", "-e", self.dir / "missing.bin", self.image], ["-e", "none", self.image],
                     ["-M", "ast2600-evb", "-e", "", self.image]):
            with self.subTest(args=[str(a) for a in args]):
                self.assertEqual(self.run_script(*args), 2)
                self.assertNotEqual(self.err, "")

    def test_port_in_use(self):
        self.assertEqual(self.run_script(self.image, qemu="port"), 2)
        self.assertIn("Could not set up host forwarding rule", self.err)
        self.assertIn("pgrep", self.err)

    def test_unknown_machine(self):
        # 打錯 machine 的名稱，和 image 無關
        self.assertEqual(self.run_script("-M", "wat", self.image, qemu="machine"), 2)
        self.assertIn("unsupported machine type", self.err)

    def test_qemu_that_cannot_start_shows_why(self):
        self.assertEqual(self.run_script(self.image, qemu="broken"), 2)
        self.assertIn("libfdt.so.1", self.err)


if __name__ == "__main__":
    unittest.main(verbosity=2)
