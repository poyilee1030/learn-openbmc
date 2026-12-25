#!/usr/bin/env python3
"""scripts/build-bmcweb.sh 的測試：openbmc 和 bitbake 是假的，一秒跑完。

在 repo 根目錄執行：python3 tests/test_build_bmcweb.py
"""
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# 和真的一樣：要用 source 執行、會 cd 到編譯目錄，也會讀沒設定的變數
SETUP = 'if [ -z "$ZSH_NAME" ] && [ "$1" = romulus ]; then export PATH="$PWD/bin:$PATH"; cd build/romulus; fi\n'

# 假的 bitbake。照 -R 給的檔案找原始碼，把它的內容當成編出來的程式
BITBAKE = r"""#!/bin/bash
echo "$*" > "$FAKE_DIR/args"
echo "NOTE: building"
case $FAKE_BITBAKE in
    fail) echo "ERROR: bmcweb do_compile failed"; echo "systems.hpp:9:1: error: expected ;"; exit 1 ;;
    userns) echo "ERROR: User namespaces are not usable by BitBake"; exit 1 ;;
    nothing) exit 0 ;;
esac
[ "$1" = -R ] || exit 1
source=$(sed -n 's/^EXTERNALSRC:pn-bmcweb = "\(.*\)"$/\1/p' "$2")
out=tmp/work/arm1176jzs-openbmc-linux-gnueabi/bmcweb/1.0+git/packages-split
mkdir -p "$out/bmcweb/usr/bin" "$out/bmcweb-dbg/usr/bin/.debug"
cat "$source/redfish-core/lib/systems.hpp" > "$out/bmcweb/usr/bin/bmcweb"
echo symbols > "$out/bmcweb-dbg/usr/bin/.debug/bmcweb"
"""


class BuildBmcweb(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir)
        self.lab = self.dir / "lab"
        for path, text in {"lab/openbmc/setup": SETUP, "lab/openbmc/bin/bitbake": BITBAKE, "lab/openbmc/build/romulus/conf/local.conf": "mine\n",
                           "bmcweb/redfish-core/lib/systems.hpp": "fixed\n"}.items():
            (self.dir / path).parent.mkdir(parents=True, exist_ok=True)
            (self.dir / path).write_text(text)
        (self.lab / "openbmc/bin/bitbake").chmod(0o755)

    def build(self, *args, **env):
        done = subprocess.run([ROOT / "scripts/build-bmcweb.sh", *(args or ("lab", "bmcweb", "out/after"))], cwd=self.dir, text=True,
                              capture_output=True, timeout=30, env={**os.environ, "FAKE_DIR": str(self.dir), **env})
        self.out, self.err = done.stdout, done.stderr
        return done.returncode

    def test_builds_your_source(self):
        self.assertEqual(self.build(), 0, self.err)
        self.assertEqual((self.dir / "out/after").read_text(), "fixed\n")
        self.assertRegex(self.out, r"after: 6 byte，SHA-256 [0-9a-f]{12}")

    def test_does_not_touch_the_configuration(self):
        # 留在設定檔裡的話，之後編的 image 會悄悄用到改過的 bmcweb
        self.build()
        conf = self.lab / "openbmc/build/romulus/conf"
        self.assertEqual([file.name for file in conf.iterdir()], ["local.conf"])
        self.assertEqual((conf / "local.conf").read_text(), "mine\n")

    def test_failure(self):
        self.assertEqual(self.build(FAKE_BITBAKE="fail"), 1)
        self.assertIn("expected ;", self.err)
        self.assertFalse((self.dir / "out/after").exists())

    def test_says_done_but_nothing_is_there(self):
        self.assertEqual(self.build(FAKE_BITBAKE="nothing"), 1)
        self.assertFalse((self.dir / "out/after").exists())

    def test_nothing_changed_since_last_time(self):
        # 真的 bitbake 看到原始碼沒變，就什麼都不做，上次編的還在原來的地方
        self.assertEqual(self.build(), 0, self.err)
        self.assertEqual(self.build("lab", "bmcweb", "out/again", FAKE_BITBAKE="nothing"), 0, self.err)
        self.assertEqual((self.dir / "out/again").read_text(), "fixed\n")

    def test_environment(self):
        self.assertEqual(self.build(FAKE_BITBAKE="userns"), 2)
        self.assertIn("AppArmor", self.err)
        self.assertEqual(self.build("lab", "lab", "x"), 2)
        shutil.rmtree(self.lab / "openbmc/build")
        self.assertEqual(self.build(), 2)
        self.assertEqual(self.build("nothing", "bmcweb", "x"), 2)
        self.assertEqual(self.build("lab"), 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
