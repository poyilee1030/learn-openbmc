#!/usr/bin/env python3
"""scripts/run-tests.sh 的測試：會不會漏跑、會不會把紅的說成綠的。幾秒跑完。

在 repo 根目錄執行：python3 tests/test_run_tests.py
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

GOOD = """import unittest
class T(unittest.TestCase):
    def test_a(self): open({mark!r}, "a").write("{name}\\n")
    def test_b(self): pass
unittest.main()
"""
BAD = GOOD.replace("def test_b(self): pass", 'def test_b(self): self.fail("兩個不一樣")')


class RunTests(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir)
        for name in ("scripts", "tests", "tmp"):
            (self.dir / name).mkdir()
        shutil.copy(ROOT / "scripts/run-tests.sh", self.dir / "scripts")
        self.mark = self.dir / "ran"

    def add(self, name, text=GOOD):
        (self.dir / f"tests/test_{name}.py").write_text(text.format(mark=str(self.mark), name=name))

    def run_script(self, *args, **env):
        done = subprocess.run([self.dir / "scripts/run-tests.sh", *args], cwd="/", text=True, capture_output=True, timeout=30,
                              env={**os.environ, "TMPDIR": str(self.dir / "tmp"), **env})
        self.out, self.err = done.stdout, done.stderr
        self.assertEqual(list((self.dir / "tmp").iterdir()), [], "暫存檔要清掉")
        return done.returncode

    def ran(self):
        return self.mark.read_text().split() if self.mark.exists() else []

    def test_runs_every_file(self):
        for name in "abc":
            self.add(name)
        self.assertEqual(self.run_script(), 0, self.out + self.err)
        self.assertEqual(self.ran(), ["a", "b", "c"])
        self.assertRegex(self.out, r"(?m)^\| test_b\.py \| 2 條，\d+\.\d 秒 \| ✅ \|$")

    def test_one_red_file_does_not_stop_the_others(self):
        self.add("a", BAD)
        self.add("b")
        self.assertEqual(self.run_script(), 1)
        self.assertEqual(self.ran(), ["a", "b"])
        self.assertRegex(self.out, r"\| test_a\.py \| .* \| ❌ \|")
        self.assertRegex(self.out, r"\| test_b\.py \| .* \| ✅ \|")
        self.assertIn("兩個不一樣", self.err)  # 看紀錄就要知道為什麼，不用自己再跑一次

    def test_file_that_cannot_even_start(self):
        self.add("a", "import no_such_module\n")
        self.assertEqual(self.run_script(), 1)
        self.assertIn("no_such_module", self.err)

    def test_file_without_tests_is_not_green(self):
        # 結束碼是 0，可是什麼都沒測到，例如忘了寫 unittest.main()
        self.add("a", "import unittest\n")
        self.assertEqual(self.run_script(), 1)
        self.assertRegex(self.out, r"\| test_a\.py \| 沒有跑到任何一條.* \| ❌ \|")

    def test_skipped_tests_are_shown(self):
        self.add("a", GOOD.replace("    def test_b", '    @unittest.skip("少了 gdb")\n    def test_b'))
        self.assertEqual(self.run_script(), 0, self.err)
        self.assertRegex(self.out, r"\| test_a\.py \| 2 條，跳過 1 條，.* \| ✅ \|")
        self.assertIn("少了 gdb", self.err)

    def test_parts_cover_every_file_once(self):
        names = [f"f{i:02}" for i in range(11)]
        for name in names:
            self.add(name)
        for part in ("1/3", "2/3", "3/3"):
            before = len(self.ran())
            self.assertEqual(self.run_script("-p", part), 0, self.err)
            self.assertGreater(len(self.ran()), before + 2)
        self.assertEqual(sorted(self.ran()), names)

    def test_leaves_the_slow_one_to_step05(self):
        # 約十分鐘，測的是 accept-step05.sh。它和 boot-counter 沒有改的話，結果不會變，所以交給 step05.yml
        self.add("accept_step05")
        self.add("a")
        self.assertEqual(self.run_script(), 0)
        self.assertEqual(self.ran(), ["a"])
        self.assertIn("test_accept_step05.py", self.out)
        self.assertNotRegex(self.out, r"test_accept_step05\.py.*✅")  # 沒跑的不能打勾
        self.assertEqual(self.run_script("tests/test_accept_step05.py"), 0)  # 指名要跑就跑
        self.assertEqual(self.ran(), ["a", "accept_step05"])

    def test_repeats(self):
        # 第三次才紅的，就是不穩定的測試
        self.add("a", BAD.replace("self.fail", f"len(open({{mark!r}}).readlines()) < 3 or self.fail"))
        self.assertEqual(self.run_script("-n", "4"), 1)
        self.assertEqual(self.ran(), ["a"] * 4)
        self.assertRegex(self.out, r"\| test_a\.py \| 4 次裡紅了 2 次.* \| ❌ \|")

    def test_ctrl_c_still_works_in_the_tests(self):
        # bash 放到背景的程式不理 Ctrl+C，底下的每一支也跟著不理。測「按了 Ctrl+C 會怎樣」的測試就會一直等下去
        self.add("a", GOOD.replace("pass", "import signal; self.assertIs(signal.getsignal(signal.SIGINT), signal.default_int_handler)"))
        self.assertEqual(self.run_script(), 0, self.err)

    def test_only_the_named_files(self):
        self.add("a")
        self.add("b")
        self.assertEqual(self.run_script("tests/test_b.py"), 0, self.err)
        self.assertEqual(self.ran(), ["b"])

    def test_usage(self):
        self.add("a")
        for args in (["-n", "0"], ["-p", "3"], ["-p", "0/3"], ["-p", "4/3"], ["-z"], ["tests/no_such.py"]):
            with self.subTest(args=args):
                self.assertEqual(self.run_script(*args), 2)
        self.assertEqual(self.ran(), [])

    def test_ctrl_c_stops(self):
        self.add("a", "import time\nopen({mark!r}, 'a').write('{name}\\n')\ntime.sleep(20)\n")
        self.add("b")
        proc = subprocess.Popen([self.dir / "scripts/run-tests.sh"], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                start_new_session=True, env={**os.environ, "TMPDIR": str(self.dir / "tmp")})
        for _ in range(200):
            if self.ran():
                break
            time.sleep(0.05)
        os.killpg(proc.pid, signal.SIGINT)
        proc.communicate(timeout=10)
        self.assertEqual(proc.returncode, 130)
        self.assertEqual(self.ran(), ["a"])
        self.assertEqual(list((self.dir / "tmp").iterdir()), [])

    def test_killed_script_takes_the_test_with_it(self):
        # Ctrl+C 會送給整組程式，kill 只送給腳本自己。留下來的測試會占著 port，影響下一次
        # 測試開的程式，和它們再開的程式，也都不能留下來
        self.add("a", "import os, subprocess\nsubprocess.run(['bash', '-c', 'sleep 47 & echo $! $$ >> {mark}; echo ' + str(os.getpid()) + ' >> {mark}; wait'])\n#{name}\n")
        proc = subprocess.Popen([self.dir / "scripts/run-tests.sh"], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                start_new_session=True, env={**os.environ, "TMPDIR": str(self.dir / "tmp")})
        self.addCleanup(lambda: subprocess.run(["pkill", "-KILL", "-g", str(proc.pid)]))
        for _ in range(200):
            if len(self.ran()) == 3:
                break
            time.sleep(0.05)
        proc.terminate()
        proc.wait(timeout=10)
        self.assertEqual(proc.returncode, 143)
        for pid in self.ran():
            state = Path(f"/proc/{pid}/stat")
            self.assertTrue(not state.exists() or state.read_text().split()[2] == "Z", "還在跑")
        proc.communicate(timeout=10)

    def test_a_test_that_does_not_stop_is_forced(self):
        self.add("a", "import signal, time\nsignal.signal(signal.SIGINT, signal.SIG_IGN)\nopen({mark!r}, 'a').write('{name}\\n')\ntime.sleep(40)\n")
        proc = subprocess.Popen([self.dir / "scripts/run-tests.sh"], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                start_new_session=True, env={**os.environ, "TMPDIR": str(self.dir / "tmp")})
        for _ in range(200):
            if self.ran():
                break
            time.sleep(0.05)
        proc.terminate()
        proc.communicate(timeout=25)
        self.assertEqual(proc.returncode, 143)

    def test_ctrl_c_reaches_the_test_once(self):
        # 第二次會打斷它收拾到一半的東西
        self.add("a", "import time\ntry:\n    open({mark!r}, 'a').write('{name}\\n')\n    time.sleep(20)\nexcept KeyboardInterrupt:\n    time.sleep(1)\n    open({mark!r}, 'a').write('clean\\n')\n")
        proc = subprocess.Popen([self.dir / "scripts/run-tests.sh"], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                start_new_session=True, env={**os.environ, "TMPDIR": str(self.dir / "tmp")})
        for _ in range(200):
            if self.ran():
                break
            time.sleep(0.05)
        os.killpg(proc.pid, signal.SIGINT)
        proc.communicate(timeout=25)
        self.assertEqual((proc.returncode, self.ran()), (130, ["a", "clean"]))


if __name__ == "__main__":
    unittest.main(verbosity=2)
