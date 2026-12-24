#!/usr/bin/env python3
"""scripts/accept-step05.sh 的測試：把服務故意改壞，驗收要抓得到。

每一次都在複本上真的編譯、真的放到 D-Bus 上，全部約十分鐘。需要的套件和驗收腳本相同。
在 repo 根目錄執行：python3 tests/test_accept_step05.py
"""
import os
import shutil
import signal
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MAIN = "boot-counter/src/main.cpp"
STATE_FILE = "boot-counter/src/state_file.cpp"
COUNTER = "boot-counter/src/counter.cpp"
YAML = "boot-counter/yaml/io/github/poyilee1030/BootCounter.interface.yaml"


class AcceptStep05(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # sdbusplus 要編一分多鐘，所以全部的測試共用一份複本和編譯目錄，只重編改到的檔案
        cls.dir = Path(tempfile.mkdtemp())
        cls.addClassCleanup(shutil.rmtree, cls.dir)
        shutil.copytree(ROOT / "boot-counter", cls.dir / "boot-counter")
        (cls.dir / "scripts").mkdir()
        shutil.copy(ROOT / "scripts/accept-step05.sh", cls.dir / "scripts")
        cls.tmp = cls.dir / "tmp"  # 驗收腳本的暫存目錄放這裡，才看得出有沒有清掉
        cls.tmp.mkdir()

    def change(self, path, old, new):
        """改一個地方，測試結束時改回來"""
        file = self.dir / path
        text = file.read_text()
        self.assertEqual(text.count(old), 1, f"{path} 裡要剛好有一個 {old!r}")
        self.addCleanup(file.write_text, text)
        file.write_text(text.replace(old, new))

    def start(self, *args, **env):
        return subprocess.Popen([self.dir / "scripts/accept-step05.sh", *args], cwd="/", text=True, errors="replace",
                                env=dict(os.environ, TMPDIR=str(self.tmp), **env),
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True)

    def run_script(self, **env):
        proc = self.start(self.dir / "build", **env)
        self.out, self.err = proc.communicate(timeout=600)
        self.assertEqual(list(self.tmp.iterdir()), [], "暫存目錄要清掉")
        self.assert_nothing_left()
        return proc.returncode

    def assert_nothing_left(self):
        left = subprocess.run(["pgrep", "-af", str(self.dir)], capture_output=True, text=True).stdout
        self.assertEqual(left, "")

    def failed(self):
        """不符合的那幾列的名稱。開 sanitizer 再跑一次的那幾列會重複，所以不列"""
        rows = [line.split("|")[1].strip() for line in self.out.splitlines() if "❌" in line]
        return [row for row in rows if "UBSan" not in row]

    def test_all_good(self):
        self.assertEqual(self.run_script(), 0, self.out + self.err)
        self.assertEqual(self.failed(), [])
        self.assertEqual(self.out.count("✅"), 27)

    def test_no_cleared_signal(self):
        self.change(MAIN, "cleared(previous);", "static_cast<void>(previous);")
        self.assertEqual(self.run_script(), 1)
        self.assertEqual(self.failed(), ["monitor 看到的 signal"])

    def test_cleared_with_the_wrong_number(self):
        self.change(MAIN, "cleared(previous);", "cleared(previous * 0);")
        self.assertEqual(self.run_script(), 1)
        self.assertEqual(self.failed(), ["monitor 看到的 signal"])

    def test_property_change_is_not_announced(self):
        self.change(MAIN, "count(0); ", "count(0, true); ")
        self.assertEqual(self.run_script(), 1)
        self.assertEqual(self.failed(), ["monitor 看到的 signal"])

    def test_count_is_writable(self):
        self.change(YAML, "      flags:\n          - readonly\n", "")
        self.assertEqual(self.run_script(), 1)
        self.assertIn("從外面改 Count", self.failed())

    def test_error_that_is_not_in_the_yaml_kills_the_service(self):
        self.change(MAIN, "throw SaveFailed();", "throw;")
        self.assertEqual(self.run_script(), 1)
        self.assertEqual(self.failed(), ["無法寫入時呼叫 Reset", "Reset 途中 fsync 失敗，暫存檔和目錄各一次"])

    def test_counting_starts_instead_of_boots(self):
        self.change("boot-counter/src/state.cpp", "if (state.bootId == bootId)", "if (false)")
        self.assertEqual(self.run_script(), 1)
        self.assertIn("單元測試", self.failed())
        self.assertIn("第一次啟動、kill -9 後重啟、重開機兩次", self.failed())

    def test_the_crash_of_step_16(self):
        # Step 16 放回去的 bug。patch 套不上去的話，這裡也會說
        for name in ("counter.cpp", "counter.hpp"):
            file = self.dir / "boot-counter/src" / name
            self.addCleanup(file.write_text, file.read_text())
        subprocess.run(["git", "apply", ROOT / "image/learn-board-crash.patch"], cwd=self.dir / "boot-counter", check=True)
        self.assertEqual(self.run_script(), 1)
        self.assertEqual(self.failed(), ["單元測試", "等著再存的時候呼叫 Reset"])
        self.assertIn("服務在第 ", self.out)
        self.assertIn("heap-use-after-free", self.err)

    def test_tries_only_once_more(self):
        # 在 timer 的 callback 裡做的話，再約的那一次會不見：callback 回去之後，sdbusplus 會把 timer 停掉
        self.change("boot-counter/src/event_loop.hpp", "[this] { due = true; }", "[this] { std::exchange(task, nullptr)(); }")
        self.assertEqual(self.run_script(), 1)
        self.assertEqual(self.failed(), ["單元測試"])

    def test_never_tries_again(self):
        self.change(COUNTER, "        retry->schedule();\n", "")
        self.assertEqual(self.run_script(), 1)
        self.assertEqual(self.failed(), ["單元測試", "無法寫入，之後又可以了"])

    def test_no_fsync(self):
        # 單元測試抓不到，因為 kernel 還活著，資料還在它手上
        self.change(STATE_FILE, "if (fsync(out.get()) != 0)", "if (false)")
        self.assertEqual(self.run_script(), 1)
        self.assertEqual(self.failed(), ["存檔的順序", "在存檔的五個步驟各砍一次",
                                         "Reset 途中 fsync 失敗，暫存檔和目錄各一次"])

    def test_no_fsync_of_the_directory(self):
        self.change(STATE_FILE, "if (fsync(directory.get()) != 0)", "if (false)")
        self.assertEqual(self.run_script(), 1)
        self.assertEqual(self.failed(), ["存檔的順序", "在存檔的五個步驟各砍一次",
                                         "Reset 途中 fsync 失敗，暫存檔和目錄各一次"])

    def test_says_not_saved_after_the_file_has_changed(self):
        self.change(STATE_FILE, "        const std::string reason", "        fail(parent.string());\n        const std::string reason")
        self.assertEqual(self.run_script(), 1)
        self.assertEqual(self.failed(), ["Reset 途中 fsync 失敗，暫存檔和目錄各一次"])

    def test_unreadable_is_taken_for_missing(self):
        # 服務會跑起來，不會自己結束。驗收不能跟著卡住
        self.change(COUNTER, "= file.read();", "= std::filesystem::is_directory(file.path())\n        ? std::nullopt : file.read();")
        self.assertEqual(self.run_script(), 1)
        self.assertEqual(self.failed(), ["單元測試", "次數檔讀不到"])

    def test_writing_in_place(self):
        self.change(STATE_FILE, 'file.string() + ".tmp";', "file.string();")
        self.assertEqual(self.run_script(), 1)
        for row in ("單元測試", "存檔的順序", "在存檔的五個步驟各砍一次"):
            self.assertIn(row, self.failed())

    def test_does_not_start(self):
        self.change(MAIN, "bus.request_name(Service::default_service);", "")
        self.assertEqual(self.run_script(), 1)
        self.assertIn("D-Bus 上看得到的介面", self.failed())
        self.assertIn("服務沒有出現在 D-Bus 上", self.out)

    def test_does_not_compile(self):
        self.change(COUNTER, "State cleared = state;", "State cleared = state; int unused;")
        self.assertEqual(self.run_script(), 1)
        self.assertEqual(self.failed(), ["-Wall -Wextra -Werror 編譯"])
        self.assertIn("unused", self.out + self.err)

    def test_broken_environment_is_not_a_failure_of_the_code(self):
        # 例如少了套件，或連不上 GitHub：停在 setup，程式根本還沒編
        fakes = self.dir / "bin"
        fakes.mkdir()
        (fakes / "meson").write_text('#!/bin/sh\necho "Dependency not found" >&2\nexit 1\n')
        (fakes / "meson").chmod(0o755)
        proc = self.start(PATH=f"{fakes}:{os.environ['PATH']}")
        self.assertIn("Dependency not found", proc.communicate(timeout=60)[1])
        self.assertEqual(proc.returncode, 2)

    def test_missing_tools_is_not_a_failure_of_the_code(self):
        proc = self.start(PATH="/nonexistent")
        proc.communicate(timeout=60)
        self.assertNotIn(proc.returncode, (0, 1))

    def test_ctrl_c_cleans_up(self):
        proc = self.start(self.dir / "build")
        deadline = time.monotonic() + 300
        while not list(self.tmp.glob("*/monitor")):  # 等到服務已經在 bus 上了
            self.assertLess(time.monotonic(), deadline)
            self.assertIsNone(proc.poll())
            time.sleep(0.05)
        os.killpg(proc.pid, signal.SIGINT)
        proc.communicate(timeout=30)
        self.assertEqual(proc.returncode, 130)
        self.assertEqual(list(self.tmp.iterdir()), [])
        self.assert_nothing_left()


if __name__ == "__main__":
    unittest.main(verbosity=2)
