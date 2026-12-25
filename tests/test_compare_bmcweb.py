#!/usr/bin/env python3
"""scripts/compare-bmcweb.sh 的測試：會不會放過不該放過的東西。BMC 是假的，幾秒跑完。

在 repo 根目錄執行：python3 tests/test_compare_bmcweb.py
"""
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# 假的 boot-bmc.sh：不開機，直接執行 -- 後面的指令
BOOT = r"""#!/bin/bash
echo "$*" >> "$FAKE_DIR/boots"
while [ "$1" != -- ]; do shift; done
shift
"$@"
"""

# 假的 sshpass。program 是正在執行的 bmcweb，settings 是 Settings 的狀態：on、off、stuck
SSHPASS = r"""#!/bin/bash
D=$FAKE_DIR
case "$*" in
    *"cat > /tmp/try-bmcweb"*) cat > "$D/uploaded" ;;
    *"mount --bind /tmp/try-bmcweb /usr/bin/bmcweb"*) [ "$FAKE_SWAP" = fail ] || cp "$D/uploaded" "$D/program" ;;
    *sha256sum*) sha256sum < "$D/program" ;;
    *"systemctl stop"*Settings*) echo off > "$D/settings" ;;
    *"systemctl start"*Settings*) [ "$FAKE_START" = never ] || echo on > "$D/settings" ;;
    *"kill"*STOP*) echo stuck > "$D/settings" ;;
    *"kill"*CONT*) echo on > "$D/settings" ;;
    *"journalctl"*) echo "DBUS response error generic:113" ;;
    *) echo "沒想到會有這個指令：$*" >&2; exit 1 ;;
esac
"""

# 假的 curl。bmcweb 的內容就是它的行為，一行一個字：
#   broken    Settings 停掉就回 500        swallows  Settings 卡住也說沒事
#   default   停掉時還是有 StopBootOnFault  other     別的欄位也變了
#   dead      什麼都不回答                 extra     開著的時候就多一個欄位
CURL = r"""#!/usr/bin/env python3
import json, os, sys
d = os.environ["FAKE_DIR"]
does = open(d + "/program").read().split()
settings = open(d + "/settings").read().strip()
page = {"Id": "system", "PowerState": "Off", "Boot": {"BootSourceOverrideMode": "Legacy"}}
code = 200
if "dead" in does:
    print("\n000", end="")
    sys.exit(7)
if settings == "on" or "default" in does:
    page["Boot"]["StopBootOnFault"] = "Never"
if settings == "on":
    page["PowerRestorePolicy"] = "AlwaysOff"
if "extra" in does:
    page["Extra"] = 1
if settings != "on":
    if "other" in does:
        page["PowerState"] = "On"
    if (settings == "off" and "broken" in does) or (settings == "stuck" and "swallows" not in does):
        code, page["error"] = 500, {"code": "InternalError"}
print(json.dumps(page) + f"\n{code}", end="")
"""


class CompareBmcweb(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir)
        for folder in ("bin", "scripts"):
            (self.dir / folder).mkdir()
        shutil.copy(ROOT / "scripts/compare-bmcweb.sh", self.dir / "scripts")
        for name, text in {"scripts/boot-bmc.sh": BOOT, "bin/sshpass": SSHPASS, "bin/curl": CURL, "bin/sleep": "#!/bin/sh\n"}.items():
            (self.dir / name).write_text(text)
            (self.dir / name).chmod(0o755)
        (self.dir / "settings").write_text("on\n")
        (self.dir / "program").write_text("from the image\n")

    def compare(self, *args, before="broken", after="fixed", **env):
        (self.dir / "before").write_text(before)
        (self.dir / "after").write_text(after)
        done = subprocess.run([self.dir / "scripts/compare-bmcweb.sh", *(args or ("qemu", "image", self.dir / "before", self.dir / "after"))],
                              capture_output=True, text=True, timeout=60,
                              env={**os.environ, "PATH": f"{self.dir / 'bin'}:{os.environ['PATH']}", "FAKE_DIR": str(self.dir), **env})
        self.out, self.err = done.stdout, done.stderr
        return done.returncode

    def rejected(self, *words, **args):
        self.assertEqual(self.compare(**args), 1, self.out + self.err)
        red = "\n".join(line for line in self.out.splitlines() if "❌" in line)
        for word in words:
            self.assertIn(word, red)

    def test_all_good(self):
        self.assertEqual(self.compare(), 0, self.out + self.err)
        self.assertNotIn("❌", self.out)
        self.assertRegex(self.out, r"改之前.*停掉 Settings.*500")
        self.assertRegex(self.out, r"改之後.*停掉 Settings.*200")
        self.assertIn("Boot/StopBootOnFault", self.out)
        self.assertEqual((self.dir / "settings").read_text().strip(), "on")

    def test_the_bug_is_not_there(self):
        # 改之前也是 200 的話，這次的比較證明不了什麼
        self.rejected("改之前", before="fixed")

    def test_not_fixed(self):
        self.rejected("改之後", after="broken")

    def test_errors_must_not_be_swallowed(self):
        # Settings 卡住、不回答，不是「沒有這個服務」。改成什麼錯都不理，也會讓上面變綠
        self.rejected("卡住", after="swallows")

    def test_a_value_nobody_asked_for(self):
        self.rejected("StopBootOnFault", after="default")

    def test_other_fields_change(self):
        self.rejected("PowerState", after="other")

    def test_different_when_everything_is_fine(self):
        self.rejected("Extra", after="extra")

    def test_binary_that_does_not_start(self):
        self.assertEqual(self.compare(after="dead"), 1)

    def test_binary_was_not_replaced(self):
        # 測到的是 image 裡原來的那一支
        self.rejected("換上", FAKE_SWAP="fail")

    def test_settings_do_not_come_back(self):
        self.assertEqual(self.compare(FAKE_START="never"), 1)

    def test_usage(self):
        self.assertEqual(self.compare("qemu", "image"), 2)
        self.assertEqual(self.compare("qemu", "image", "/nothing", "/nothing"), 2)
        self.assertFalse((self.dir / "boots").exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
