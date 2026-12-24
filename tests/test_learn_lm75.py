#!/usr/bin/env python3
"""learn-lm75 這支驅動的檢查：溫度換算在電腦上編來跑，名稱在每個檔案裡對得起來。約五秒。

在 repo 根目錄執行：python3 tests/test_learn_lm75.py（要有 gcc 或 clang，和完整的 git 歷史）
驅動編不編得過、在 BMC 上對不對，由 step14-build.yml 和 step14.yml 確認。
"""
import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DRIVER = ROOT / "learn-lm75"
SOURCE = DRIVER / "learn-lm75.c"
KERNEL = ROOT / "meta-learn/recipes-kernel"
RECIPE = KERNEL / "learn-lm75/learn-lm75_git.bb"
RULE = KERNEL / "learn-lm75/files/80-learn-modprobe.rules"
LINUX = KERNEL / "linux"
PATCH = ROOT / "image/evb-learn-lm75.patch"

MODEL = "learn-lm75"
COMPATIBLE = f"poyilee1030,{MODEL}"


def git(*args):
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True)


def variable(name):
    return re.search(rf'^{re.escape(name)} \??\+?= "(.*?)"$', RECIPE.read_text(), re.M | re.S)[1]


class Convert(unittest.TestCase):
    def test_on_this_computer(self):
        with tempfile.TemporaryDirectory() as folder:
            program = f"{folder}/convert_test"
            # test/ 在前面，<linux/...> 就會拿到那裡的替身。編的是同一份 convert.h
            subprocess.run([os.environ.get("CC", "cc"), "-std=gnu11", "-Wall", "-Wextra", "-Werror", "-g",
                            "-fsanitize=address,undefined", "-fno-sanitize-recover=all",
                            f"-I{DRIVER / 'test'}", "-o", program, DRIVER / "test/convert_test.c"], check=True)
            done = subprocess.run([program], capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)


class Names(unittest.TestCase):
    """同一個名稱寫在好幾個檔案裡，有一個不同，驅動就不會被載入，而且沒有錯誤訊息"""

    def test_model_is_not_one_the_built_in_driver_knows(self):
        # kernel 只看逗號後面也會配對。取名叫 lm75 的話，前面的廠牌不同也沒有用，會被內建的驅動拿走
        source = SOURCE.read_text()
        self.assertEqual(re.findall(r'\.compatible = "([^"]*)"', source), [COMPATIBLE])
        self.assertEqual(re.findall(r'^\s*\{ "([^"]*)" \},', source, re.M), [MODEL])
        self.assertNotRegex(MODEL, r"\A(lm|tmp|ds|max|adt)\d")

    def test_udev_can_find_the_module(self):
        # 這兩行把上面的表寫進 .ko，depmod 才知道哪個裝置要用這支
        source = SOURCE.read_text()
        for kind in ("of", "i2c"):
            self.assertRegex(source, rf"MODULE_DEVICE_TABLE\({kind}, \w+\);")
        rule = [line for line in RULE.read_text().splitlines() if line and not line.startswith("#")]
        self.assertEqual(rule, ['ACTION=="add", SUBSYSTEM=="i2c", ENV{MODALIAS}=="?*", '
                                'RUN+="/sbin/modprobe -b -q $env{MODALIAS}"'])

    def test_hwmon_name_has_no_dash(self):
        # hwmon 的名稱不能有減號，kernel 會抱怨，lm-sensors 也會讀錯
        name = re.search(r'devm_hwmon_device_register_with_info\(\w+, "([^"]*)"', SOURCE.read_text())[1]
        self.assertEqual(name, MODEL.replace("-", "_"))

    def test_device_tree_asks_for_it(self):
        patch = PATCH.read_text()
        self.assertIn(f'\n+\t\tcompatible = "{COMPATIBLE}";', patch)
        changed = [line for line in patch.splitlines() if re.match(r"[-+](?![-+])", line)]
        self.assertEqual(len(changed), 2, "只能換型號，別的都不動")

    def test_makefile_builds_it(self):
        self.assertRegex((DRIVER / "Makefile").read_text(), rf"(?m)^obj-m := {MODEL}\.o$")


class Recipe(unittest.TestCase):
    def test_pinned_code_is_the_code_in_this_repo(self):
        # 和 boot-counter 一樣：改了驅動卻忘了換 SRCREV，編得過，裡面還是舊的
        rev = variable("SRCREV")
        self.assertRegex(rev, r"\A[0-9a-f]{40}\Z")
        self.assertEqual(git("cat-file", "-e", f"{rev}^{{commit}}").returncode, 0, "找不到 SRCREV 的 commit")
        diff = git("diff", "--stat", rev, "--", "learn-lm75")
        self.assertEqual(diff.returncode, 0, diff.stderr)
        self.assertEqual(diff.stdout, "", "SRCREV 之後 learn-lm75 又改過。先 commit、push，再換 SRCREV")

    def test_license_is_the_one_the_module_says(self):
        # hwmon 的函式只准 GPL 的模組用。MODULE_LICENSE 寫別的，載入時會說找不到那些函式
        self.assertIn('MODULE_LICENSE("GPL");', SOURCE.read_text())
        self.assertEqual(variable("LICENSE"), "GPL-2.0-only")
        for path in (SOURCE, DRIVER / "convert.h", DRIVER / "Makefile"):
            self.assertIn("SPDX-License-Identifier: GPL-2.0-only", path.read_text().splitlines()[0])

    def test_installs_the_rule(self):
        self.assertIn(f"file://{RULE.name}", variable("SRC_URI"))
        self.assertIn(f"${{UNPACKDIR}}/{RULE.name}", RECIPE.read_text())


class OnlyThisMachine(unittest.TestCase):
    """Romulus 的 image 每個 byte 都不能變，所以每一樣都要限定 evb-ast2600"""

    def settings(self, path):
        return [line for line in path.read_text().splitlines() if re.match(r"[A-Z]\w*(:|\s*[?+.]?=)", line)]

    def test_kernel_gets_modules(self):
        lines = self.settings(LINUX / "linux-aspeed_%.bbappend")
        self.assertTrue(lines)
        for line in lines:
            self.assertRegex(line, r"\A[^=]*:evb-ast2600\s*:?=")
        self.assertTrue(any("file://modules.cfg" in line for line in lines))
        options = [line for line in (LINUX / "linux-aspeed/modules.cfg").read_text().splitlines()
                   if line.startswith("CONFIG")]
        self.assertEqual(options, ["CONFIG_MODULES=y", "CONFIG_MODULE_UNLOAD=y"])

    def test_image_gets_the_driver(self):
        image = (ROOT / "meta-learn/recipes-learn/images/obmc-phosphor-image.bbappend").read_text()
        self.assertEqual(re.findall(rf"^(\S+) = \".*{MODEL}.*\"$", image, re.M),
                         ["OBMC_IMAGE_EXTRA_INSTALL:append:evb-ast2600"])


if __name__ == "__main__":
    unittest.main()
