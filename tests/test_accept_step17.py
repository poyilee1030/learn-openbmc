#!/usr/bin/env python3
"""scripts/accept-step17.sh 的測試：驗收會不會放過不該放過的東西。GitHub 是假的，幾秒跑完。

在 repo 根目錄執行：python3 tests/test_accept_step17.py
"""
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
JOBS = ("style", "tests (1/4)", "tests (2/4)", "tests (3/4)", "tests (4/4)", "service", "boot")

# 假的 curl：網址去掉前面固定的那段，就是 answers.json 裡的名稱
CURL = r"""#!/usr/bin/env python3
import json, os, sys
url = next(arg for arg in sys.argv if arg.startswith("https://api.github.com/"))
print(url, file=open(os.environ["FAKE_DIR"] + "/urls", "a"))
answers = json.load(open(os.environ["FAKE_DIR"] + "/answers.json"))
name = url.split("/learn-openbmc/")[1]
if name not in answers and "head_sha=" in name:
    answers[name] = {"workflow_runs": []}  # 真的 GitHub 不管有沒有那個 commit，都說一次都沒有
if name not in answers:
    print("curl: (22) The requested URL returned error: 404", file=sys.stderr)
    sys.exit(22)
print(json.dumps(answers[name]))
"""


class AcceptStep17(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir)
        (self.dir / "bin").mkdir()
        (self.dir / "bin/curl").write_text(CURL)
        (self.dir / "bin/curl").chmod(0o755)
        self.jobs = {}
        self.pull = {"state": "closed", "merged": False, "head": {"ref": "broken"}, "changed_files": 2}
        # GitHub 把新的排在前面
        self.on_pull = [self.run_of(3, "fix", ()), self.run_of(2, "logic", ("service", "boot")), self.run_of(1, "path", ("boot",))]
        self.repeated = [self.run_of(10 + i, "same", ()) for i in range(10)]

    def run_of(self, number, title, red, **more):
        """一次執行。red 是紅了的 job"""
        self.jobs[number] = [{"name": name, "conclusion": "failure" if name in red else "success"} for name in JOBS]
        return {"id": number, "status": "completed", "conclusion": "failure" if red else "success", "run_attempt": 1,
                "display_title": title, "head_commit": {"message": f"{title}\n\nmore"}, "head_sha": f"{number:040}",
                "run_started_at": "2026-12-25T02:00:00Z", "updated_at": f"2026-12-25T02:{number:02}:30Z", **more}

    def accept(self, *args):
        flow = "actions/workflows/verify-roadmap.yml/runs"
        # 真的 GitHub 找執行紀錄時只認 40 個字的 commit，給短的就說一次都沒有。查 commit 時短的也可以
        whole = "abc1234" + "0" * 33
        answers = {"pulls/18": self.pull, "commits/abc1234": {"sha": whole}, f"commits/{whole}": {"sha": whole},
                   f"{flow}?event=workflow_dispatch&head_sha=abc1234&per_page=100": {"workflow_runs": []},
                   f"{flow}?event=pull_request&branch=broken&per_page=100": {"workflow_runs": self.on_pull},
                   f"{flow}?event=workflow_dispatch&head_sha={whole}&per_page=100": {"workflow_runs": self.repeated}}
        for number, jobs in self.jobs.items():
            answers[f"actions/runs/{number}/jobs?per_page=100"] = {"jobs": jobs}
        (self.dir / "answers.json").write_text(json.dumps(answers))
        done = subprocess.run([ROOT / "scripts/accept-step17.sh", *(args or ("18", "abc1234"))], text=True, capture_output=True, timeout=30,
                              env={**os.environ, "PATH": f"{self.dir / 'bin'}:{os.environ['PATH']}", "FAKE_DIR": str(self.dir)})
        self.out, self.err = done.stdout, done.stderr
        return done.returncode

    def rejected(self, row):
        self.assertEqual(self.accept(), 1, self.out + self.err)
        red = [line for line in self.out.splitlines() if "❌" in line]
        self.assertEqual(len(red), 1, self.out)
        self.assertIn(row, red[0])

    def test_all_good(self):
        self.assertEqual(self.accept(), 0, self.out + self.err)
        self.assertRegex(self.out, r"\| path \| 紅了：boot \| ✅ \|")
        self.assertRegex(self.out, r"\| logic \| 紅了：service、boot \| ✅ \|")
        self.assertRegex(self.out, r"\| fix \| 全綠，7 個 job \| ✅ \|")
        self.assertRegex(self.out, r"\| 同一個 commit 連跑 \| 10 次，全綠，每次 10 分 30 秒到 19 分 30 秒 \| ✅ \|")

    def test_broken_change_that_stays_green(self):
        self.on_pull[2] = self.run_of(1, "path", ())
        self.rejected("path")

    def test_still_red_after_the_fix(self):
        self.on_pull[0] = self.run_of(3, "fix", ("boot",))
        self.rejected("fix")

    def test_never_broken(self):
        self.on_pull = self.on_pull[:1]
        self.rejected("故意弄壞的 PR")

    def test_cancelled_is_not_red(self):
        # 又推了新的，舊的會被取消。那不代表抓到了什麼
        self.on_pull[2]["conclusion"] = "cancelled"
        self.jobs[1] = [{"name": name, "conclusion": "cancelled"} for name in JOBS]
        self.rejected("path")

    def test_merged_by_mistake(self):
        self.pull["merged"] = True
        self.rejected("故意弄壞的 PR")

    def test_still_open(self):
        self.pull["state"] = "open"
        self.rejected("故意弄壞的 PR")

    def test_one_red_in_ten(self):
        self.repeated[4] = self.run_of(14, "same", ("tests (3/4)",))
        self.rejected("連跑")
        self.assertIn("tests (3/4)", self.out)

    def test_nine_is_not_ten(self):
        self.repeated.pop()
        self.rejected("連跑")

    def test_green_only_after_a_second_try(self):
        self.repeated[0]["run_attempt"] = 2
        self.rejected("連跑")

    def test_an_older_red_run_counts_too(self):
        # 只挑綠的那十次來看，就看不出不穩定
        self.repeated.append(self.run_of(9, "same", ("service",)))
        self.rejected("連跑")

    def test_not_finished_yet(self):
        self.repeated[0].update(status="in_progress", conclusion=None)
        self.assertEqual(self.accept(), 2)
        self.assertIn("還沒跑完", self.err)

    def test_no_answer_is_not_a_failure(self):
        self.assertEqual(self.accept("99", "abc1234"), 2)
        self.assertIn("404", self.err)

    def test_whole_commit(self):
        self.assertEqual(self.accept("18", "abc1234" + "0" * 33), 0, self.out + self.err)

    def test_no_such_commit(self):
        self.assertEqual(self.accept("18", "def5678"), 2, self.out)
        self.assertIn("commits/def5678", self.err)

    def test_usage(self):
        for args in (("18",), ("x", "abc1234"), ("18", "main"), ("1", "abc1234", "3"), ("-z",)):
            with self.subTest(args=args):
                self.assertEqual(self.accept(*args), 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
