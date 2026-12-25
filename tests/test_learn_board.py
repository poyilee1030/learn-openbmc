#!/usr/bin/env python3
"""meta-learn-board 的檢查：自己的 machine，名稱散在好幾個檔案裡，有一個不同就編不出來，或編出來的不是它。
不用 bitbake，不到一秒。編不編得過、跑起來對不對，由 step15-build.yml 和 step15.yml 確認。

在 repo 根目錄執行：python3 tests/test_learn_board.py
"""
import json
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LAYER = ROOT / "meta-learn-board"
SHARED = ROOT / "meta-learn"
TEMPLATES = LAYER / "conf/templates/default"
KERNEL = LAYER / "recipes-kernel/linux"
DRIVER = LAYER / "recipes-kernel/learn-lm75"
DTS_DIR = "arch/arm/boot/dts/aspeed"
SERVICE = "xyz.openbmc_project.hwmontempsensor.service"


def machine():
    """自己的 machine 叫什麼：conf/machine 底下唯一的那個檔案"""
    conf, = (LAYER / "conf/machine").iterdir()
    return conf


def variable(path, name):
    return re.search(rf'^{re.escape(name)} *[?+:.=]*= "([^"]*)"$', path.read_text(), re.M)[1]


def added_files(patch):
    """patch 新增的檔案：{路徑: 內容}"""
    files = {}
    for part in patch.read_text().split("\ndiff --git ")[1:]:
        if "\nnew file mode" in part:
            body = part.split("\n@@", 1)[1].splitlines()[1:]
            files[part.splitlines()[0].split(" b/")[1]] = "\n".join(line[1:] for line in body if line[:1] == "+") + "\n"
    return files


class Machine(unittest.TestCase):
    def test_same_name_everywhere(self):
        # setup 用檔名找 machine；local.conf 裡的名稱不同的話，編的就是別塊板子
        self.assertEqual(machine().name, "learn-board.conf")
        self.assertEqual(variable(TEMPLATES / "local.conf.sample", "MACHINE ??"), machine().stem)
        self.assertEqual(variable(LAYER / "conf/layer.conf", "BBFILE_COLLECTIONS +").strip(), LAYER.name)
        layer = (LAYER / "conf/layer.conf").read_text()
        for name in ("BBFILE_PATTERN", "LAYERDEPENDS", "LAYERSERIES_COMPAT"):
            self.assertIn(f"\n{name}_{LAYER.name} = ", layer)
        # 感測器、驅動、開機計數器都在 meta-learn。沒有寫明的話，少了它也編得過，只是什麼都沒有
        self.assertIn("meta-learn", variable(LAYER / "conf/layer.conf", f"LAYERDEPENDS_{LAYER.name}").split())
        compat = f"LAYERSERIES_COMPAT_{LAYER.name}"
        self.assertEqual(variable(LAYER / "conf/layer.conf", compat),
                         variable(SHARED / "conf/layer.conf", "LAYERSERIES_COMPAT_meta-learn"))

    def test_layers_in_the_template(self):
        # openbmc 的 setup 只認得有 meta-phosphor 的範本。自己的兩個 layer 都要在，路徑是 README 說的那個位置
        layers = re.findall(r"^  ##OEROOT##/(\S+) \\$", (TEMPLATES / "bblayers.conf.sample").read_text(), re.M)
        self.assertIn("meta-phosphor", layers)
        self.assertIn("meta-aspeed", layers)
        self.assertEqual(layers[-2:], ["meta-learn-openbmc/meta-learn", "meta-learn-openbmc/meta-learn-board"])
        self.assertFalse([name for name in layers if "evb" in name], "不再借用 EVB 的 layer")
        self.assertTrue("LINK=$SOURCE/meta-learn-openbmc\n" in (ROOT / "scripts/build-image.sh").read_text())

    def test_takes_what_meta_learn_gives_the_evb(self):
        # meta-learn 的設定都寫 :evb-ast2600。有這一行，它們在這個 machine 上也算數。
        # 要加在前面：後面的優先，自己的名稱（:learn-board）才蓋得過它
        self.assertIn('\nMACHINEOVERRIDES =. "evb-ast2600:"\n', machine().read_text())
        # 沒有這兩行，image 裡是舊的那兩支，看不懂 entity-manager 的 JSON
        self.assertEqual(variable(machine(), "VIRTUAL-RUNTIME_obmc-sensors-hwmon"), "dbus-sensors")
        self.assertEqual(variable(machine(), "VIRTUAL-RUNTIME_obmc-inventory-manager"), "entity-manager")

    def test_does_not_allow_the_public_key(self):
        # openbmc 附的私鑰誰都有，用它簽等於沒有簽。範本也不能帶著真的位置
        for path in (machine(), TEMPLATES / "local.conf.sample"):
            self.assertNotRegex(path.read_text(), r"(?m)^ALLOW_INSECURE_SIGNING")
            self.assertNotRegex(path.read_text(), r"(?m)^SIGNING_KEY")


class DeviceTree(unittest.TestCase):
    def setUp(self):
        self.patch, = (KERNEL / "linux-aspeed").glob("*.patch")
        (self.path, self.text), = added_files(self.patch).items()
        self.code = re.sub(r"//.*|/\*.*?\*/", "", self.text)

    def node(self, name):
        """&name { ... }; 裡面的內容"""
        return re.search(rf"^&{name} \{{\n(.*?)^\}};$", self.code, re.M | re.S)[1]

    def test_the_kernel_builds_it(self):
        # 三個地方：patch 新增的檔案、kernel 的 Makefile、machine 說要哪一個
        dtb = variable(machine(), "KERNEL_DEVICETREE")
        self.assertEqual(f"{DTS_DIR}/{Path(dtb).stem}.dts", self.path)
        self.assertEqual(Path(dtb).parent.name, "aspeed")
        self.assertIn(f"\n+\t{Path(dtb).name} \\\n", self.patch.read_text())
        append = (KERNEL / "linux-aspeed_%.bbappend").read_text()
        self.assertIn('FILESEXTRAPATHS:prepend:learn-board := "${THISDIR}/${BPN}:"', append)
        self.assertIn(f"file://{self.patch.name}", append)

    def test_is_our_own(self):
        self.assertNotIn("ast2600-evb", self.code)
        self.assertIn('model = "Learn Board BMC";', self.code)
        self.assertIn('compatible = "poyilee1030,learn-board", "aspeed,ast2600";', self.code)

    def test_flash_is_as_big_as_the_image(self):
        # FLASH_SIZE 的單位是 KiB。分區表和它不同的話，做出來的 image，kernel 找不到根目錄
        self.assertEqual(variable(machine(), "FLASH_SIZE"), str(64 * 1024))
        self.assertIn('#include "openbmc-flash-layout-64.dtsi"', self.node("fmc"))

    def test_sensor_is_where_the_json_says(self):
        # device tree 和 entity-manager 講的是同一顆晶片
        board = json.loads((SHARED / "recipes-phosphor/configuration/entity-manager/qemu-ast2600-evb.json").read_text())
        sensor, = board["Exposes"]
        node = self.node(f"i2c{sensor['Bus']}")
        self.assertIn(f"reg = <{sensor['Address']}>;", node)
        # 節點的名稱和 EVB 的相同，Step 13 的驗收才能一個字不改
        self.assertIn("lm75@4d {", node)
        # 型號要是驅動認得的那一個，不然沒有人管它
        ours = re.search(r'\.compatible = "([^"]+)"', (ROOT / "learn-lm75/learn-lm75.c").read_text())[1]
        self.assertIn(f'compatible = "{ours}";', node)

    def test_eeprom_is_as_big_as_the_fru(self):
        # QEMU 放的是 256 byte 的（boot-bmc.sh 的 rom-size），24c02 就是 256 byte
        self.assertRegex(self.node("i2c7"), r'eeprom@50 \{\s*compatible = "atmel,24c02";\s*reg = <0x50>;')
        self.assertIn("address=0x50,rom-size=256", (ROOT / "scripts/boot-bmc.sh").read_text())

    def test_nothing_else_is_on(self):
        # 沒有接東西的不打開。這是和 EVB 最大的不同
        self.assertEqual(sorted(re.findall(r"^&(\w+) \{", self.code, re.M)),
                         ["fmc", "i2c7", "i2c8", "mac0", "mdio0", "rtc"])


class Variants(unittest.TestCase):
    """Step 13 和 14 要拿來對照的 device tree，改的是自己的那一份，不是 EVB 的"""

    WANTED = {"lm75": 'compatible = "national,lm75";', "tmp105": 'compatible = "ti,tmp105";', "no-lm75": None}

    def test_only_the_sensor_changes(self):
        patch, = (KERNEL / "linux-aspeed").glob("*.patch")
        (path, text), = added_files(patch).items()
        there = 'compatible = "poyilee1030,learn-lm75";'
        # crash 改的是開機計數器，由 tests/test_accept_step05.py 檢查
        self.assertEqual({p.name for p in (ROOT / "image").glob("learn-board-*.patch")},
                         {f"learn-board-{name}.patch" for name in (*self.WANTED, "crash")})
        for name, wanted in self.WANTED.items():
            with self.subTest(name=name), tempfile.TemporaryDirectory() as directory:
                dts = Path(directory) / path
                dts.parent.mkdir(parents=True)
                dts.write_text(text)
                subprocess.run(["git", "init", "-q"], cwd=directory, check=True)
                subprocess.run(["git", "apply", ROOT / f"image/learn-board-{name}.patch"], cwd=directory, check=True)
                if wanted:
                    self.assertEqual(dts.read_text(), text.replace(there, wanted))
                else:
                    node = re.search(r"\n\tlm75@4d \{.*?\n\t\};\n", text, re.S)[0]
                    self.assertEqual(dts.read_text(), text.replace(node, "", 1))


class Driver(unittest.TestCase):
    """讀溫度的服務啟動時只找一次晶片，所以驅動一定要比它早（後續清單的項目）"""

    def test_service_loads_the_driver_first(self):
        append = (DRIVER / "learn-lm75_%.bbappend").read_text()
        conf, = (DRIVER / "files").iterdir()
        self.assertIn(f"file://{conf.name}", append)
        self.assertIn(f"${{UNPACKDIR}}/{conf.name}", append)
        # 目錄的名稱是「服務.d」，差一個字 systemd 就不會理它，也不會說
        self.assertIn(f"${{systemd_system_unitdir}}/{SERVICE}.d", append)
        lines = [line for line in conf.read_text().splitlines() if line and line[0] != "#"]
        # 前面的 -：載入失敗也要啟動，不能連累別的感測器
        self.assertEqual(lines, ["[Service]", "ExecStartPre=-/sbin/modprobe learn-lm75"])
        module = re.search(r"obj-m\s*:?=\s*(\S+)\.o", (ROOT / "learn-lm75/Makefile").read_text())[1]
        self.assertEqual(module, "learn-lm75")

    def test_only_this_machine(self):
        # 加了這個 layer，不代表別的 machine 也要跟著變
        for append in LAYER.glob("recipes-*/*/*.bbappend"):
            for line in append.read_text().splitlines():
                if re.match(r"\w[\w:${}-]*(\(\)| [?+:.]*=)", line):
                    self.assertRegex(line, r":learn-board( :?=|\(\) \{)", append.name)


class PowerOff(unittest.TestCase):
    """主機開不起來時，要先關電再重試。關電少了一支服務的話，管主機狀態的程式會直接當掉"""

    def test_there_is_a_service_that_waits_for_the_power_to_go_off(self):
        append = (LAYER / "recipes-phosphor/state/phosphor-state-manager_%.bbappend").read_text()
        name = "phosphor-wait-power-off@.service"  # obmc-powered-off@.service 指名要這一支
        self.assertIn(f"file://{name}", append)
        self.assertRegex(append, r"FILES:\$\{PN\}-chassis:append:learn-board = .*/" + re.escape(name))
        unit = (LAYER / f"recipes-phosphor/state/phosphor-state-manager/{name}").read_text()
        # 主機的開機要求留著的話，關完電會以為主機還要開
        self.assertRegex(unit, r"\nExecStart=/bin/rm -f .*/run/openbmc/host@%i-request")
        self.assertIn("\nType=oneshot\n", unit)
        # 不能假裝有電源可以控制：會問它、會等它的都不能有
        self.assertNotIn("org/openbmc/control", unit)
        self.assertNotIn("org-openbmc-control", unit)


if __name__ == "__main__":
    unittest.main()
