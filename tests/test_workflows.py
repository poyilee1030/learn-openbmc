#!/usr/bin/env python3
""".github/workflows/ 的測試：該跑的有沒有漏掉。不到一秒。要有 python3-yaml。

在 repo 根目錄執行：python3 tests/test_workflows.py
"""
import re
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
FILES = sorted((ROOT / ".github/workflows").glob("*.yml"))
EVERY_PR = "verify-roadmap.yml"


def load(name):
    flow = yaml.safe_load((ROOT / ".github/workflows" / name).read_text())
    flow["on"] = flow.pop(True)  # YAML 1.1 把 on 當成 true
    return flow


def commands(job):
    return [step["run"] for step in job["steps"] if "run" in step]


def is_shell(path):
    with open(path, "rb") as file:
        return re.match(rb"#!.*\b(ba)?sh\b", file.readline()) is not None


class EveryPr(unittest.TestCase):
    def setUp(self):
        self.flow = load(EVERY_PR)
        self.runs = {name: "\n".join(commands(job)) for name, job in self.flow["jobs"].items()}

    def test_runs_on_every_pull_request(self):
        # 有 paths 或 branches 的話，沒改到的 PR 就什麼都不跑，看起來也沒有紅
        self.assertIn("pull_request", self.flow["on"])
        self.assertIsNone(self.flow["on"]["pull_request"])
        self.assertEqual(self.flow["on"]["push"], {"branches": ["main"]})
        self.assertIn("workflow_dispatch", self.flow["on"])

    def test_nothing_can_be_skipped_or_forgiven(self):
        for name, job in self.flow["jobs"].items():
            for where in (job, *job["steps"]):
                self.assertNotIn("if", where, name)
                self.assertNotIn("continue-on-error", where, name)
            self.assertNotIn("|| true", self.runs[name])

    def test_a_pipe_does_not_hide_the_result(self):
        # 沒有 pipefail 的話，結束碼是 tee 的，永遠是 0
        for name, job in self.flow["jobs"].items():
            for run in commands(job):
                if "| tee" in run:
                    self.assertIn("set -o pipefail", run, name)

    def test_the_parts_make_a_whole(self):
        parts = self.flow["jobs"]["tests"]["strategy"]["matrix"]["part"]
        self.assertEqual(parts, [f"{i}/{len(parts)}" for i in range(1, len(parts) + 1)])
        self.assertFalse(self.flow["jobs"]["tests"]["strategy"]["fail-fast"])
        self.assertIn('scripts/run-tests.sh -p "${{ matrix.part }}"', self.runs["tests"])

    def test_every_shell_script_is_checked(self):
        checked = re.search(r"^shellcheck (.*)$", self.runs["style"], re.M)[1].split()
        checked = {path for pattern in checked for path in ROOT.glob(pattern)}
        for folder in ("scripts", "tools", "tests/fakes"):
            for path in (ROOT / folder).iterdir():
                if path.is_file() and is_shell(path):
                    self.assertIn(path, checked)

    def test_every_cpp_file_is_formatted(self):
        folders = re.search(r"^find (.*) -name '\*\.\?pp'", self.runs["style"], re.M)[1].split()
        for path in ROOT.rglob("*.?pp"):
            top = path.relative_to(ROOT).parts
            if "subprojects" not in top and not top[0].startswith("build"):
                self.assertIn(top[0], folders)

    def test_boots_the_service_of_this_pull_request(self):
        run = self.runs["boot"]
        self.assertLess(run.index("scripts/cross-build.sh"), run.index("scripts/verify-boot.sh"))
        self.assertRegex(run, r"scripts/verify-boot\.sh .*\.static\.mtd build-bmc/boot-counter ")

    def test_the_other_image_is_the_one_step_16_accepted(self):
        accepted = load("step16.yml")["on"]["workflow_dispatch"]["inputs"]["run"]["default"]
        self.assertEqual(self.flow["jobs"]["boot"]["env"]["IMAGES"], accepted)


class All(unittest.TestCase):
    def test_no_permissions_unless_asked(self):
        for file in FILES:
            with self.subTest(file=file.name):
                self.assertEqual(load(file.name)["permissions"], {})

    def test_paths_exist(self):
        # 檔案改名之後，寫著舊名稱的那一行就再也不會觸發了
        for file in FILES:
            push = load(file.name)["on"].get("push") or {}
            for path in push.get("paths", []):
                with self.subTest(file=file.name, path=path):
                    self.assertTrue(list(ROOT.glob(path.removesuffix("**") + "*" if path.endswith("/**") else path)))

    def test_a_test_triggers_the_workflow_that_runs_it(self):
        for file in FILES:
            flow = load(file.name)
            paths = (flow["on"].get("push") or {}).get("paths")
            if paths is None:
                continue
            for job in flow["jobs"].values():
                for test in re.findall(r"python3 (tests/\S+\.py)", "\n".join(commands(job))):
                    with self.subTest(file=file.name, test=test):
                        self.assertIn(test, paths)

    def test_a_test_does_not_boot_a_bmc_of_another_step(self):
        # 改任何一支測試都觸發的話，每次要多等 Step 1 的十五分鐘
        for file in FILES:
            push = load(file.name)["on"].get("push") or {}
            with self.subTest(file=file.name):
                self.assertNotIn("tests/**", push.get("paths", []))

    def test_step_15_runs_only_for_the_scripts_it_uses(self):
        # 它開十三台機器、一個多小時。別的 step 加了自己的驗收腳本，不該把它叫起來
        steps = re.search(r'^STEPS="([\d ]+)"', (ROOT / "scripts/accept-step15.sh").read_text(), re.M)[1].split()
        used = {f"accept-step{int(step):02}.sh" for step in steps + ["3", "4"]}  # 3 和 4 由 Step 7 的叫起來
        paths = [path for path in load("step15.yml")["on"]["push"]["paths"] if "accept-step" in path and path.startswith("scripts/")]
        self.assertEqual({file.name for path in paths for file in ROOT.glob(path)}, used)


if __name__ == "__main__":
    unittest.main(verbosity=2)
