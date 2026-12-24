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
BMCWEB = PHOSPHOR / "interfaces"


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


class Bmcweb(unittest.TestCase):
    """Step 11：給 bmcweb 的 patch。同一個名稱散在好幾種檔案裡，編得過不代表對得上"""

    SCHEMA = "poyilee1030_github_io_BootCounter"

    def setUp(self):
        self.patch, = (BMCWEB / "bmcweb").iterdir()
        # patch 新增的檔案：每一行前面都有一個 +
        self.files = {}
        for part in self.patch.read_text().split("\ndiff --git ")[1:]:
            name = part.splitlines()[0].split(" b/")[1]
            if "\nnew file mode" in part:
                body = part.split("\n@@", 1)[1].splitlines()[1:]
                self.files[Path(name).name] = "\n".join(line[1:] for line in body)
        self.code = self.files["boot_counter.hpp"]

    def test_patch_is_used_on_both_machines(self):
        text = (BMCWEB / "bmcweb_%.bbappend").read_text()
        self.assertIn('FILESEXTRAPATHS:prepend := "${THISDIR}/${BPN}:"', text.splitlines())
        self.assertIn(f'SRC_URI += "file://{self.patch.name}"', text.splitlines())
        # 少了這一行，bitbake 會警告不知道這個 patch 要不要送上游
        self.assertRegex(self.patch.read_text(), r"(?m)^Upstream-Status: Inappropriate \[.+\]$")

    def test_asks_for_what_the_service_offers(self):
        text = INTERFACE.read_text()
        name = re.search(r"^\s*- default: (\S+)$", text, re.M)[1]
        path = re.search(r"^\s*- instance: (\S+)$", text, re.M)[1]
        # 服務名稱、物件路徑、介面、property。介面的名稱來自 YAML 放在哪個目錄
        interface = ".".join(INTERFACE.relative_to(ROOT / "boot-counter/yaml").parts).removesuffix(".interface.yaml")
        asked = re.search(r"getProperty<(\w+)>\((.*?)std::bind_front", self.code, re.S)
        self.assertEqual(re.findall(r'"([^"]*)"', asked[2]), [name, path, interface, "Count"])
        self.assertRegex(text, r"- name: Count\s+type: uint64\n")
        # 型別不同時，讀到的會是錯誤，欄位就永遠不會出現
        self.assertEqual(asked[1], "uint64_t")

    def test_schema_is_the_one_it_says(self):
        kind = re.search(r'"@odata.type"\] =\s*"#(\w+)\.(v\d+_\d+_\d+)\.(\w+)"', self.code)
        self.assertEqual(kind[1], self.SCHEMA)
        shown = re.findall(r'jsonValue\["(\w+)"\]', self.code)
        described = json.loads(self.files[f"{self.SCHEMA}.{kind[2]}.json"])
        self.assertEqual(described["title"], f"#{self.SCHEMA}.{kind[2]}")
        self.assertEqual(list(described["definitions"][kind[3]]["properties"]), shown)
        # 同一份說明的另一種寫法，$metadata 列的是這一種。檔名要以 _v1.xml 結尾，bmcweb 才會列進去
        edm = "{http://docs.oasis-open.org/odata/ns/edm}"
        spaces = {node.get("Namespace"): node for node in ET.fromstring(self.files[f"{self.SCHEMA}_v1.xml"].encode()).iter(f"{edm}Schema")}
        self.assertEqual(set(spaces), {self.SCHEMA, f"{self.SCHEMA}.{kind[2]}"})
        only, = spaces[f"{self.SCHEMA}.{kind[2]}"].iter(f"{edm}ComplexType")
        self.assertEqual(only.get("Name"), kind[3])
        self.assertEqual([node.get("Name") for node in only.iter(f"{edm}Property")], shown)
        for name in self.files:
            if name.startswith(self.SCHEMA):
                self.assertIn(f"'{name}'", self.files["meson.build"], "沒有裝進 image")

    def test_does_not_use_the_name_of_openbmc(self):
        # Redfish 規格的 9.8.3：Oem 底下用自己的網域，點換成底線。OpenBmc 那一塊是上游的
        route = re.search(r'"/redfish/v1/Managers/<str>/#/Oem/(\w+)"', self.code)
        self.assertEqual(route[1], "poyilee1030_github_io")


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
