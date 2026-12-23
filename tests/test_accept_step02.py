#!/usr/bin/env python3
"""scripts/accept-step02.sh 的測試：把程式故意改壞，驗收要抓得到。

每一次都在複本上真的編譯，全部約兩分鐘。需要 g++、meson 和 libgtest-dev。
在 repo 根目錄執行：python3 tests/test_accept_step02.py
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
MODERN = "threshold/modern/threshold.cpp"
CLASSIC = "threshold/classic/threshold.cpp"


class AcceptStep02(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir)
        shutil.copytree(ROOT / "threshold", self.dir / "threshold")
        (self.dir / "scripts").mkdir()
        shutil.copy(ROOT / "scripts/accept-step02.sh", self.dir / "scripts")
        self.tmp = self.dir / "tmp"  # 驗收腳本的暫存目錄放這裡，才看得出有沒有清掉
        self.tmp.mkdir()

    def change(self, path, old, new):
        file = self.dir / path
        text = file.read_text()
        self.assertIn(old, text)
        file.write_text(text.replace(old, new, 1))

    def start(self, **env):
        return subprocess.Popen([self.dir / "scripts/accept-step02.sh"], cwd="/", text=True,
                                env=dict(os.environ, TMPDIR=str(self.tmp), **env),
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True)

    def run_script(self, **env):
        proc = self.start(**env)
        self.out, self.err = proc.communicate(timeout=300)
        self.assertEqual(list(self.tmp.iterdir()), [], "暫存目錄要清掉")
        return proc.returncode

    def failed(self):
        """不符合的那幾列的名稱"""
        return [line.split("|")[1].strip() for line in self.out.splitlines() if "❌" in line]

    def test_all_good(self):
        self.assertEqual(self.run_script(), 0, self.out + self.err)
        self.assertEqual(self.failed(), [])
        self.assertEqual(self.out.count("bugs/"), 14)

    def test_forbidden_words_memory_errors_and_stale_examples(self):
        self.change(MODERN, "std::vector<Threshold> thresholds;",
                    "std::vector<Threshold> thresholds; int* a = new int;\n"
                    "    bool b = a || !a; delete a; (void)b;")
        self.change(CLASSIC, "delete[] alarms;", "")  # 只有 ASan 看得到
        self.change("threshold/bugs/leak/classic.cpp", "return nullptr;", "delete monitor; return nullptr;")
        self.change("threshold/bugs/copy/modern.cpp", "*first;", "*frist;")  # 編譯失敗，但原因不對
        self.assertEqual(self.run_script(), 1)
        self.assertEqual(self.failed(), ["ASan 和 UBSan", "現代版沒有 new 和 delete",
                                         "bugs/copy/modern.cpp", "bugs/leak/classic.cpp"])
        self.assertIn("| 現代版沒有 new 和 delete | threshold.cpp 有 2 行 | ❌ |", self.out)

    def test_undefined_behavior_is_not_just_printed(self):
        # UBSan 預設只印一行就繼續跑，結束碼還是 0
        self.change(MODERN, "bool Monitor::isAsserted(Severity severity, Direction direction) const\n{",
                    "bool Monitor::isAsserted(Severity severity, Direction direction) const\n{\n"
                    "    volatile int big = 2147483647; big = big + 1;")
        self.assertEqual(self.run_script(), 1)
        self.assertEqual(self.failed(), ["ASan 和 UBSan"])

    def test_versions_that_disagree(self):
        # 只有 90 度的門檻差了 0.01，表格式的測試都沒碰到，靠兩版互相對照才抓得到
        self.change("threshold/modern/threshold.hpp", "reading >= threshold.value)",
                    "reading >= threshold.value + 0.01 * (threshold.value == 90))")
        self.assertEqual(self.run_script(), 1)
        self.assertEqual(self.failed(), ["兩個版本的測試", "ASan 和 UBSan"])

    def test_one_version_is_not_tested(self):
        self.change("threshold/tests/subjects.cpp", '{"modern", createModern}', "")
        self.assertEqual(self.run_script(), 1)
        self.assertEqual(self.failed(), ["兩個版本的測試", "ASan 和 UBSan"])

    def test_does_not_compile(self):
        self.change(MODERN, "std::vector<Threshold> thresholds;", "std::vector<Threshold> thresholds; int unused;")
        self.assertEqual(self.run_script(), 1)
        self.assertIn("-Wall -Wextra -Werror 編譯", self.failed())
        self.assertIn("unused", self.err)

    def wrap(self, tool, body):
        """在 PATH 最前面放一個假的工具，body 裡的 $REAL 是真的那個"""
        fakes = self.dir / "bin"
        fakes.mkdir(exist_ok=True)
        (fakes / tool).write_text(f"#!/bin/bash\nREAL={shutil.which(tool)}\n{body}\n")
        (fakes / tool).chmod(0o755)
        return {"PATH": f"{fakes}:{os.environ['PATH']}"}

    def test_broken_environment_is_not_a_failure_of_the_code(self):
        # 例如 meson 太舊，或少了 GoogleTest：停在 setup，程式根本還沒編
        env = self.wrap("meson", '[ "$1" = setup ] && { echo "Meson version is too old" >&2; exit 1; }; exec $REAL "$@"')
        self.assertEqual(self.run_script(**env), 2)
        self.assertIn("too old", self.err)

    def test_search_that_did_not_run_is_not_a_pass(self):
        env = self.wrap("g++", '[[ "$*" == *-fpreprocessed* ]] && exit 1; exec $REAL "$@"')
        self.assertEqual(self.run_script(**env), 1)
        self.assertEqual(self.failed(), ["現代版沒有 new 和 delete"])

    def test_replay_shows_what_was_typed(self):
        # 79.96 印成 80.0 的話，看起來像是到了門檻卻沒有警告
        self.change("threshold/examples/replay.cpp", '"%6s%s\\n", line.c_str()', '"%6.1f%s\\n", *reading')
        self.assertEqual(self.run_script(), 1)
        self.assertEqual(self.failed(), ["threshold-replay"])

    def test_missing_tools_is_not_a_failure_of_the_code(self):
        self.assertEqual(self.run_script(PATH="/nonexistent:/bin-without-meson"), 2)

    def test_ctrl_c_cleans_up(self):
        proc = self.start()
        time.sleep(5)
        os.killpg(proc.pid, signal.SIGINT)
        proc.communicate(timeout=30)
        self.assertEqual(proc.returncode, 130)
        self.assertEqual(list(self.tmp.iterdir()), [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
