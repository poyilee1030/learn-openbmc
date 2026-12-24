#!/usr/bin/env python3
"""scripts/accept-step10.sh 的測試：驗收會不會放過不該放過的東西。用假的 BMC，約半分鐘跑完。

在 repo 根目錄執行：python3 tests/test_accept_step10.py
"""
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# 假的 boot-bmc.sh：不開機，記下參數，直接執行 -- 後面的指令
BOOT = r"""#!/bin/bash
echo "$*" > "$FAKE_DIR/boot.args"
while [ "$1" != -- ]; do shift; done
shift
"$@" || exit 1
"""

# 假的 BMC。EEPROM 是一個檔案，寫進去之後照真的 fru-device 和 entity-manager 的反應做，那些反應是在 QEMU 裡量到的：
# WriteFru 不看開頭的 checksum，其他有問題的都不收；自己讀的時候，一區的 checksum 錯也收，開頭或長度錯就當成沒有 FRU。
# FAKE_BUG 是這台 BMC 哪裡不對：
#   blind      寫了什麼都認不得            always   什麼都沒寫也有感測器（Step 8 的 "Probe": "TRUE"）
#   sticky     認過一次就一直在            prefix   名稱只看前面（Probe 少了 $）
#   mangled    D-Bus 上少了一個欄位        lost     說寫好了，EEPROM 裡卻差一個 byte
#   trusting   WriteFru 什麼都收           careful  WriteFru 也看開頭的 checksum
#   refuses    WriteFru 什麼都不收
#   sneaky     WriteFru 說不收，其實寫進去了
#   strict     一區的 checksum 錯就不收     lenient  開頭錯也照樣讀
#   forgets    重開機後 EEPROM 是空的       away     其實沒有重開機
#   stuck      重開機後一直是 NotReady    cut      叫它重開機時剛好斷線，什麼都沒做
#   down       每次問物件都斷線             no-redfish  Redfish 上一直沒有
#   no-sensor  D-Bus 上有板子，但沒有感測器
#   dbus-only  D-Bus 上一直有，Redfish 上一直沒有             redfish-only  剛好相反
SSHPASS = r"""#!/usr/bin/env python3
import os, re, subprocess, sys
from pathlib import Path
here, bug, command = Path(os.environ["FAKE_DIR"]), os.environ.get("FAKE_BUG"), sys.argv[-1]
eeprom, sticky, mark = here / "eeprom", here / "sticky", here / "mark"
if not eeprom.exists():
    eeprom.write_bytes(bytes(256))

def tool(data):
    done = subprocess.run([os.environ["FAKE_TOOL"], "-"], input=data, capture_output=True)
    return done.returncode, dict(line.split(maxsplit=1) for line in done.stdout.decode().splitlines()), done.stderr.decode()

def published():
    data = eeprom.read_bytes()
    code, fields, problems = tool(data)
    if bug == "lenient" and "開頭" in problems:
        code, fields, problems = tool(data[:7] + bytes([data[7] ^ 0xFF]) + data[8:])
    fine = code == 0 or "checksum" in problems and "開頭" not in problems and bug != "strict"
    return fields if fine else {}

def known():
    name = published().get("BOARD_PRODUCT_NAME", "")
    right = name.startswith("QEMU Learn Board") if bug == "prefix" else name == "QEMU Learn Board"
    if bug == "sticky" and (right or sticky.exists()):
        sticky.touch()
        return True
    return bug in ("always", "dbus-only") or right and bug not in ("blind", "redfish-only")

if "curl" in sys.argv[0]:
    there = known() and bug not in ("no-redfish", "dbus-only")
    print(200 if there or bug == "redfish-only" else 404, end="")
elif "busctl tree" in command:
    if bug == "down":
        sys.exit(255)
    print("/xyz/openbmc_project/FruDevice\n/xyz/openbmc_project/FruDevice/4_29")
    if name := published().get("BOARD_PRODUCT_NAME"):
        print("/xyz/openbmc_project/FruDevice/" + re.sub(r"\W", "_", name))
    if known():
        print("/xyz/openbmc_project/inventory/system/board/QEMU_Board")
        if bug != "no-sensor":
            print("/xyz/openbmc_project/sensors/temperature/QEMU_Temp")
elif "WriteFru" in command:
    bus, address, size, *data = map(int, command.split("qyay")[1].split())
    data = bytes(data)
    assert (bus, address, size) == (7, 0x50, len(data))
    code, fields, problems = tool(data)
    if bug == "refuses" or code and bug != "trusting" and (bug == "careful" or "開頭" not in problems):
        if bug == "sneaky":
            eeprom.write_bytes(data)
        sys.exit("Call failed: Invalid argument")
    eeprom.write_bytes(data[:-1] + b"\1" if bug == "lost" else data)
elif "get-property" in command:
    fields = published()
    if bug == "mangled":
        fields.pop("PRODUCT_VERSION", None)
    for name in command.split("xyz.openbmc_project.FruDevice ")[-1].split():
        if name not in fields:
            sys.exit(f"Failed to get property {name}")
        print(f's "{fields[name]}"')
elif command.startswith("cat >"):
    assert "ReScan" in command
    eeprom.write_bytes(sys.stdin.buffer.read())
elif command.startswith("dd "):
    sys.stdout.buffer.write(eeprom.read_bytes())
elif "before-reboot" in command and "touch" in command:
    if bug == "cut":
        sys.exit(255)
    mark.touch()
elif command == "reboot":
    if bug == "forgets":
        eeprom.write_bytes(bytes(256))
    if bug != "away":
        mark.unlink()
    sys.exit(255)  # 連線被重開機切斷
elif "obmcutil" in command:
    if mark.exists() and "test ! -e /run/before-reboot" in command:
        sys.exit(1)
    print(f"CurrentBMCState     : xyz.openbmc_project.State.BMC.BMCState.{'NotReady' if bug == 'stuck' else 'Ready'}")
else:
    sys.exit(f"假的 BMC 看不懂：{command}")
"""


class AcceptStep10(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir)
        for name, text in (("scripts/boot-bmc.sh", BOOT), ("bin/sshpass", SSHPASS), ("bin/curl", SSHPASS),
                           ("bin/sleep", "#!/bin/sh\n")):
            path = self.dir / name
            path.parent.mkdir(exist_ok=True)
            path.write_text(text)
            path.chmod(0o755)
        # 等不到東西的時候不要真的等 40 秒
        script = (ROOT / "scripts/accept-step10.sh").read_text()
        self.assertIn("-lt 40000000 ]", script)
        (self.dir / "scripts/accept-step10.sh").write_text(script.replace("-lt 40000000 ]", "-lt 300000 ]"))
        (self.dir / "scripts/accept-step10.sh").chmod(0o755)
        (self.dir / "tools").mkdir()
        shutil.copy(ROOT / "tools/fru", self.dir / "tools")

    def accept(self, *args, bug=""):
        for name in ("eeprom", "sticky", "mark"):
            (self.dir / name).unlink(missing_ok=True)
        env = {**os.environ, "PATH": f"{self.dir / 'bin'}:{os.environ['PATH']}", "FAKE_DIR": str(self.dir),
               "FAKE_BUG": bug, "FAKE_TOOL": str(ROOT / "tools/fru")}
        done = subprocess.run([self.dir / "scripts/accept-step10.sh", *(args or ("qemu", "image"))],
                              env=env, text=True, capture_output=True, timeout=120)
        self.out, self.err = done.stdout, done.stderr
        return done.returncode

    def rejected(self, bug, *rows):
        self.assertEqual(self.accept(bug=bug), 1, self.out)
        failed = [line.split(" | ")[0].strip("| ") for line in self.out.splitlines() if line.endswith("| ❌ |")]
        for row in rows:
            self.assertIn(row, failed, self.out + self.err)
        return failed

    def test_everything_fine(self):
        self.assertEqual(self.accept(), 0, self.out + self.err)
        self.assertNotIn("❌", self.out)
        self.assertEqual(self.out.count("✅"), 11, self.out)
        self.assertEqual((self.dir / "boot.args").read_text().split()[:8],
                         ["-M", "ast2600-evb", "-e", "none", "-q", "qemu", "image", "--"])
        # 「不出現」要等多久，靠的是名稱出現之後幾秒才有感測器，所以每次都要印出來
        self.assertRegex(self.out, r"名稱對，感測器出現 \| 寫完 [\d.]+ 秒後有名稱，再過 [\d.]+ 秒有感測器，")

    def test_waits_long_enough_before_saying_it_is_gone(self):
        # 量過一次寫完 16.1 秒感測器才出現。等得比那個短，會把「還沒出現」當成「不出現」
        (self.dir / "bin/sleep").write_text('#!/bin/sh\necho "$1" >> "$FAKE_DIR/slept"\n')
        self.accept()
        slept = [float(s) for s in (self.dir / "slept").read_text().split()]
        self.assertEqual(sum(s >= 30 for s in slept), 5, slept)

    def test_old_image_that_always_has_the_sensor(self):
        self.rejected("always", "EEPROM 是空的，沒有感測器", "換成別的名稱，感測器不見", "名稱後面多一個 2，也不認")

    def test_sensor_that_never_appears(self):
        self.rejected("blind", "名稱對，感測器出現", "一區的 checksum 錯", "重開機之後，沒有人寫也認得")

    def test_sensor_that_stays(self):
        self.rejected("sticky", "換成別的名稱，感測器不見")

    def test_name_that_only_starts_the_same(self):
        self.assertEqual(self.rejected("prefix"), ["名稱後面多一個 2，也不認"])

    def test_missing_field(self):
        self.assertEqual(self.rejected("mangled"), ["自己寫的產品名稱出現在 D-Bus"])

    def test_wrong_bytes_in_the_eeprom(self):
        self.rejected("lost", "EEPROM 裡就是那 256 個 byte")

    def test_write_without_checking(self):
        self.rejected("trusting", "長度錯", "一區的 checksum 錯")

    def test_refused_but_written_anyway(self):
        self.assertEqual(self.rejected("sneaky"), ["長度錯", "一區的 checksum 錯"])

    def test_nothing_can_be_written(self):
        # 第一次寫就失敗，也要印出整張表，才看得出是哪裡
        self.assertIn("自己寫的產品名稱出現在 D-Bus", self.rejected("refuses", "名稱對，感測器出現"))
        self.assertEqual(self.out.count("❌") + self.out.count("✅"), 11, self.out)

    def test_different_reaction_to_a_broken_one(self):
        # 教學頁寫了 BMC 碰到壞的會怎樣。上游改了的話，要紅，才知道文件過時
        self.assertEqual(self.rejected("strict"), ["一區的 checksum 錯"])
        self.assertEqual(self.rejected("lenient"), ["開頭的 checksum 錯"])
        self.assertEqual(self.rejected("careful"), ["開頭的 checksum 錯"])

    def test_tool_that_misses_a_broken_one(self):
        # 工具說壞的沒有問題，和 BMC 怎麼反應無關，也不能通過
        tool = self.dir / "tools/fru"
        tool.write_text(tool.read_text().replace("return 1 if problems else 0", "return 0"))
        self.assertIn("工具看得出三種都壞了", self.rejected(""))

    def test_reboot(self):
        self.assertEqual(self.rejected("forgets"), ["重開機之後，沒有人寫也認得"])
        self.assertEqual(self.rejected("away"), ["重開機之後，沒有人寫也認得"])
        self.assertEqual(self.rejected("cut"), ["重開機之後，沒有人寫也認得"])
        self.assertEqual(self.rejected("stuck"), ["重開機之後，沒有人寫也認得"])

    def test_redfish_matters_too(self):
        self.assertIn("名稱對，感測器出現", self.rejected("no-redfish"))

    def test_board_without_its_sensor(self):
        self.assertIn("名稱對，感測器出現", self.rejected("no-sensor"))

    def test_both_sides_must_say_it_is_gone(self):
        for bug in ("dbus-only", "redfish-only"):
            with self.subTest(bug=bug):
                self.rejected(bug, "EEPROM 是空的，沒有感測器", "名稱對，感測器出現", "換成別的名稱，感測器不見",
                              "名稱後面多一個 2，也不認")

    def test_bmc_that_does_not_answer(self):
        # 什麼都沒說，不能當成「沒有感測器」
        self.rejected("down", "EEPROM 是空的，沒有感測器", "換成別的名稱，感測器不見", "開頭的 checksum 錯", "長度錯")

    def test_usage(self):
        for args in (["qemu"], ["-z"], ["qemu", "image", "extra"]):
            with self.subTest(args=args):
                self.assertEqual(self.accept(*args), 2)


if __name__ == "__main__":
    unittest.main()
