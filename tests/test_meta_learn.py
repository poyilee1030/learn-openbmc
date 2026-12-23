#!/usr/bin/env python3
"""meta-learn 這個 layer 的檢查：不用 bitbake，不到一秒。編不編得過、跑起來對不對，由 step07-build.yml 確認。

在 repo 根目錄執行：python3 tests/test_meta_learn.py（要有完整的 git 歷史）
"""
import configparser
import re
import subprocess
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LAYER = ROOT / "meta-learn"
RECIPE = LAYER / "recipes-learn/boot-counter/boot-counter_git.bb"
INTERFACE = ROOT / "boot-counter/yaml/io/github/poyilee1030/BootCounter.interface.yaml"


def git(*args):
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True)


def variable(name):
    return re.search(rf'^{re.escape(name)} \??\+?= "(.*?)"$', RECIPE.read_text(), re.M | re.S)[1]


def unit():
    parser = configparser.ConfigParser(interpolation=None)
    parser.optionxform = str
    parser.read(RECIPE.parent / "files/boot-counter.service")
    return parser


class Recipe(unittest.TestCase):
    def test_commit_is_pinned(self):
        # 分支名稱和 AUTOREV 每天都可能指到不同的東西，編過的 image 就重現不了
        self.assertRegex(variable("SRCREV"), r"\A[0-9a-f]{40}\Z")

    def test_pinned_code_is_the_code_in_this_repo(self):
        # 改了 boot-counter 卻忘了改 SRCREV 的話，編得過，也開得了機，只是裡面還是舊的程式
        rev = variable("SRCREV")
        self.assertEqual(git("cat-file", "-e", f"{rev}^{{commit}}").returncode, 0, "找不到 SRCREV 的 commit")
        diff = git("diff", "--stat", rev, "--", "boot-counter")
        self.assertEqual(diff.returncode, 0, diff.stderr)
        self.assertEqual(diff.stdout, "", "SRCREV 之後 boot-counter 又改過。先 commit、push，再換 SRCREV")

    def test_tests_are_not_built_for_the_bmc(self):
        # 選項的名稱要和 meson 那邊的相同
        self.assertIn("-Dtests=disabled", variable("EXTRA_OEMESON"))
        self.assertRegex((ROOT / "boot-counter/meson.options").read_text(), r"option\(\s*'tests',\s*type: 'feature'")


class Names(unittest.TestCase):
    """同一個名稱寫在四個地方，有一個不同，服務就起不來，或是別人找不到"""

    def setUp(self):
        self.name = re.search(r"^\s*- default: (\S+)$", INTERFACE.read_text(), re.M)[1]

    def test_unit_waits_for_the_name_the_service_registers(self):
        # Type=dbus：systemd 等到 BusName 出現才算啟動完成。寫錯的話會等到逾時，再把它砍掉
        service = unit()["Service"]
        self.assertEqual(service["Type"], "dbus")
        self.assertEqual(service["BusName"], self.name)

    def test_policy_allows_that_name(self):
        policy = ET.parse(RECIPE.parent / f"files/{self.name}.conf").getroot()
        root = policy.find("policy[@user='root']")
        self.assertEqual([rule.attrib for rule in root],
                         [{"own": self.name}, {"send_destination": self.name}])
        self.assertTrue(all(rule.tag == "allow" for rule in root))
        self.assertEqual(len(policy), 1, "只開給 root")

    def test_recipe_installs_every_file(self):
        text = RECIPE.read_text()
        for path in (RECIPE.parent / "files").iterdir():
            self.assertIn(f"file://{path.name}", text)
            self.assertIn(f"${{UNPACKDIR}}/{path.name}", text)
        self.assertEqual(variable("SYSTEMD_SERVICE:${PN}"), "boot-counter.service")


class Unit(unittest.TestCase):
    def test_state_directory_is_where_the_count_goes(self):
        # 目錄由 systemd 建，程式自己不會建。兩邊的名稱不同，次數就存不進去
        service = unit()["Service"]
        self.assertEqual(service["ExecStart"], f"/usr/bin/boot-counter %S/{service['StateDirectory']}/count")

    def test_comes_back_and_starts_at_boot(self):
        self.assertEqual(unit()["Service"]["Restart"], "always")
        self.assertEqual(unit()["Install"]["WantedBy"], "multi-user.target")


if __name__ == "__main__":
    unittest.main()
