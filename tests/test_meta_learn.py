#!/usr/bin/env python3
"""meta-learn 這個 layer 的檢查：不用 bitbake，不到一秒。編不編得過、跑起來對不對，由 step07-build.yml 和 step08-build.yml 確認。

在 repo 根目錄執行：python3 tests/test_meta_learn.py（要有完整的 git 歷史）
"""
import configparser
import json
import re
import subprocess
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LAYER = ROOT / "meta-learn"
RECIPE = LAYER / "recipes-learn/boot-counter/boot-counter_git.bb"
PHOSPHOR = LAYER / "recipes-phosphor"
BOARD = PHOSPHOR / "configuration/entity-manager/qemu-ast2600-evb.json"
LEDS = PHOSPHOR / "leds/phosphor-led-manager/led-group-config.json"
STATE = PHOSPHOR / "state/phosphor-state-manager_%.bbappend"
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


class Evb(unittest.TestCase):
    """Step 8：evb-ast2600 的設定，加在 openbmc 自己的 recipe 上"""

    APPENDS = {PHOSPHOR / "configuration/entity-manager_%.bbappend": BOARD,
               PHOSPHOR / "leds/phosphor-led-manager_%.bbappend": LEDS}

    def test_each_file_is_installed(self):
        for append, config in self.APPENDS.items():
            text = append.read_text()
            self.assertIn('FILESEXTRAPATHS:prepend:evb-ast2600 := "${THISDIR}/${BPN}:"', text)
            self.assertEqual(config.parent.name, append.name.split("_")[0], "BPN 是 recipe 的名稱，目錄要相同")
            self.assertEqual([path.name for path in config.parent.iterdir()], [config.name])
            self.assertIn(f'SRC_URI:append:evb-ast2600 = " file://{config.name}"', text)
            self.assertIn(f"${{UNPACKDIR}}/{config.name}", text)

    def test_nobody_waits_for_a_power_control_that_never_comes(self):
        # 指到 /dev/null 就是 systemd 的 mask。名稱差一個字就遮不到，BMC 又會停在 NotReady
        text = STATE.read_text()
        unit = "${systemd_system_unitdir}/mapper-wait@-org-openbmc-control-power0.service"
        self.assertIn(f"ln -s /dev/null ${{D}}{unit}\n", text)
        self.assertIn(f'FILES:${{PN}}-chassis:append:evb-ast2600 = " {unit}"', text.splitlines())

    def test_romulus_does_not_change(self):
        # layer 是兩個 machine 共用的。Romulus 也有一份同名的 led-group-config.json，只要搜尋的目錄
        # 沒有限定，它拿到的就是這裡這一份空的，燈就都不見了（自審發現）
        for append in (*self.APPENDS, STATE):
            for line in append.read_text().splitlines():
                if re.match(r"\w[\w:${}-]*(\(\)| [?+:.]*=)", line):
                    self.assertRegex(line, r":evb-ast2600( :?=|\(\) \{)")

    def test_sensor_is_where_qemu_has_one(self):
        # QEMU 的 hw/arm/aspeed.c 和 kernel 的 aspeed-ast2600-evb.dts 都寫 bus 8、位址 0x4d
        board = json.loads(BOARD.read_text())
        self.assertEqual(len(board["Exposes"]), 1)
        sensor = {key: value for key, value in board["Exposes"][0].items() if key != "Thresholds"}
        self.assertEqual(sensor, {"Address": "0x4d", "Bus": 8, "Name": "QEMU Temp", "Type": "TMP75"})

    def test_probe_is_the_name_in_the_eeprom(self):
        # Step 10。名稱寫在兩個地方，不同的話，整塊板子連同感測器都不會出現
        probe = json.loads(BOARD.read_text())["Probe"]
        # 照 entity-manager 的 docs/probe_grammar.md：介面({'property': '內容'})，內容是 regular expression
        found = re.fullmatch(r"xyz\.openbmc_project\.FruDevice\(\{'(\w+)': '([^']+)'\}\)", probe)
        self.assertIsNotNone(found, probe)
        with tempfile.TemporaryDirectory() as directory:
            fru = f"{directory}/fru.bin"
            subprocess.run([ROOT / "tools/fru", "-o", fru], check=True)
            fields = dict(line.split(maxsplit=1) for line in
                          subprocess.run([ROOT / "tools/fru", fru], check=True, capture_output=True, text=True).stdout.splitlines())
        self.assertEqual(found[1], "BOARD_PRODUCT_NAME")
        name = fields[found[1]]
        # utils.cpp 用 std::regex_search：只要有一段符合就算。前後沒有 ^ 和 $，名稱比較長的板子也會被認成這一塊
        self.assertTrue(re.search(found[2], name))
        for other in (f"{name} 2", f"Not {name}", name[:-1], fields["PRODUCT_PRODUCT_NAME"]):
            self.assertFalse(re.search(found[2], other), other)

    def test_thresholds(self):
        # Step 9。欄位名稱照 dbus-sensors 的 Thresholds.cpp：少了 Value、Severity 或 Direction，
        # 它就停在那裡，後面的門檻全部不要；Severity 和 Direction 寫錯只跳過那一個，兩種都只記在 log 裡。
        # Name 是 entity-manager 的 schema 要求的
        thresholds = json.loads(BOARD.read_text())["Exposes"][0]["Thresholds"]
        for threshold in thresholds:
            self.assertEqual(set(threshold), {"Direction", "Hysteresis", "Name", "Severity", "Value"},
                             "Hysteresis 也要寫：不寫的話，dbus-sensors 用量程的 1%，Step 2 的函式庫用 0")
            self.assertIn(threshold["Direction"], ("greater than", "less than"))
        self.assertEqual({(t["Severity"], t["Direction"]): (t["Value"], t["Hysteresis"]) for t in thresholds},
                         {(0, "greater than"): (80, 2), (1, "greater than"): (90, 2)})
        self.assertEqual(len(thresholds), 2, "同一個警告寫兩次，讀溫度的服務會當掉，所有溫度感測器都不見")

    def test_leds(self):
        # 這塊板子沒有 LED，所以每一組都是空的。bmc_booted 和 power_on 是 systemd 開機、開電源時會去點的，
        # 少了的話，那些服務會失敗
        groups = {group["group"]: group["members"] for group in json.loads(LEDS.read_text())["leds"]}
        self.assertEqual(groups, {"bmc_booted": [], "power_on": []})


if __name__ == "__main__":
    unittest.main()
