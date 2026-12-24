#!/usr/bin/env python3
"""scripts/accept-step13.sh 的測試：驗收會不會放過不該放過的東西。用假的 BMC，約半分鐘跑完。

在 repo 根目錄執行：python3 tests/test_accept_step13.py
"""
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# 假的 BMC。/sys 是一個真的目錄，驗收腳本的指令真的由 sh 執行，做完之後再照 kernel 和 dbus-sensors 的反應改目錄。
# 那些反應是在 QEMU 裡看到的：device tree 加的裝置有 of_node，delete_device 不收；手動加的沒有 of_node；
# entity-manager 認得板子、kernel 又沒有這個裝置時，dbus-sensors 自己用 new_device 加，板子換掉就拿走。
# 12 bit 的型號也要等有人寫過 update_interval，才是 0.0625 度一格，那是這版 lm75 驅動的 bug。
# FAKE_BUG 是哪裡不對：
#   ghost      沒寫在 device tree 裡，裝置還是在      absent    寫在 device tree 裡，裝置卻不在
#   old-model  換了型號的 image 還是舊的型號          loose     device tree 加的也拿得掉
#   no-chip    晶片不回答                            echo      每個位址都有人回答
#   fixed      驅動的 bug 修好了，12 bit 的型號不用寫 update_interval 就是 0.0625 度一格
#   deaf       new_device 收下，卻沒有作用           sticky    delete_device 收下，卻沒有作用
#   stamped    手動加的也有 of_node                  coarse    寫了 update_interval 也還是 0.5 度一格
#   remembers  手動加的，重開機後還在                away      其實沒有重開機
#   never      認得板子，裝置也不會自己回來          stays     換成別的板子，自己加的還留著
#   sick       有服務失敗                            leftover  都做完了，QEMU 卻關不掉
#   known      空的 EEPROM 也認得                    down      一直連不上
#   blip       拿掉裝置的那一次剛好斷線，前後都正常
#   cut        每次問裝置在不在，都只回第一行就斷線  no-bus    整條 bus 8 都不見了
#   lost       重開機之後就連不上了                  no-fru    產生不出別的板子的 FRU
#   half       做到一半斷線，之後都連不上            busy      一開始就說環境有問題
BOARD = r"""#!/usr/bin/env python3
import json, os, shutil, subprocess, sys
from pathlib import Path
here, bug = Path(os.environ["FAKE_DIR"]), os.environ.get("FAKE_BUG")
devices, state = here / "sys/bus/i2c/devices", here / "state.json"
bus, device, eeprom = devices / "i2c-8", devices / "8-004d", devices / "7-0050/eeprom"

def add(name, compatible=None):
    device.mkdir()
    (device / "name").write_text(name + "\n")
    (device / "hwmon/hwmon0").mkdir(parents=True)
    (device / "hwmon/hwmon0/update_interval").write_text("還沒有人寫過")
    if compatible:
        (device / "of_node").mkdir()
        (device / "of_node/compatible").write_text(compatible + "\0")

def by_hand():
    return device.exists() and not (device / "of_node").exists()

def settle():
    known = b"QEMU Learn Board" in eeprom.read_bytes()
    if known and not device.exists() and bug != "never":
        add("tmp75")
        (here / "itself").touch()
    elif not known and (here / "itself").exists() and bug != "stays":
        (here / "itself").unlink()
        shutil.rmtree(device)

def boot(kind, again=False):
    kept = bug == "remembers" and by_hand() and again
    if not kept:  # 每次開機都從頭來，包括之前動過的 EEPROM
        shutil.rmtree(devices, ignore_errors=True)
        (bus / "of_node").mkdir(parents=True)
        eeprom.parent.mkdir()
        eeprom.write_bytes(b"")
    for name in ("new_device", "delete_device"):
        (bus / name).write_text("")
    shutil.rmtree(here / "run", ignore_errors=True)
    (here / "run").mkdir()
    (here / "itself").unlink(missing_ok=True)
    tree = {"learn": "national,lm75", "no-lm75": None, "tmp105": "national,lm75" if bug == "old-model" else "ti,tmp105"}[kind]
    if tree:
        (bus / "of_node/lm75@4d").mkdir()
    if not kept and tree and bug != "absent" or bug == "ghost" and not kept:
        add((tree or "national,lm75").split(",")[1], tree or "national,lm75")
    state.write_text(json.dumps({"kind": kind}))

if "sshpass" in sys.argv[0]:
    command = sys.argv[-1]
    count = here / "count"
    count.write_text(str(int(count.read_text() or 0) + 1))
    if bug == "down" or bug == "half" and int(count.read_text()) > 4:
        sys.exit(255)
    if command == "reboot":
        (here / "lost").touch()
        if bug != "away":
            boot(json.loads(state.read_text())["kind"], again=True)
        sys.exit(255)  # 連線被重開機切斷
    if bug == "lost" and (here / "lost").exists():
        sys.exit(255)
    if bug == "blip" and "delete_device" in command:
        sys.exit(255)
    if bug == "cut" and "else echo" in command:
        print("none")
        sys.exit(255)
    if bug == "no-bus":
        shutil.rmtree(bus, ignore_errors=True)
    code = subprocess.run(["sh", "-c", command.replace("/sys/", f"{here}/sys/").replace("/run/", f"{here}/run/")]).returncode
    if bug == "no-bus":
        sys.exit(code)
    new, old = (bus / "new_device").read_text().split(), (bus / "delete_device").read_text().split()
    if new:
        assert new[1] == "0x4d", new
        (bus / "new_device").write_text("")
        if device.exists():
            code = 1
        elif bug != "deaf":
            add(new[0], "national,lm75" if bug == "stamped" else None)
    if old:
        assert old == ["0x4d"], old
        (bus / "delete_device").write_text("")
        if by_hand() and bug != "sticky" or bug == "loose" and device.exists():
            shutil.rmtree(device)
        elif bug != "sticky":
            code = 1
    settle()
    if code and "|| echo refused" in command:  # 真的是寫檔案的那一刻失敗，後面這一段在 BMC 上跑
        print("refused")
        code = 0
    sys.exit(code)
elif "i2cget" in sys.argv[0]:
    assert sys.argv[1:3] == ["-y", "8"], sys.argv
    if device.exists():
        sys.exit("Error: Could not set address to 0x4d: Device or resource busy")
    if bug == "no-chip" or sys.argv[3] != "0x4d" and bug != "echo":
        sys.exit("Error: Read failed")
    print("0x0000")
elif "systemctl" in sys.argv[0]:
    assert sys.argv[1] == "--failed"
    if bug == "sick":
        print("xyz.service loaded failed failed Something")
elif "obmcutil" in sys.argv[0]:
    print("CurrentBMCState     : xyz.openbmc_project.State.BMC.BMCState.Ready")
elif "busctl" in sys.argv[0]:
    assert "ReScan" in sys.argv
elif "curl" in sys.argv[0]:
    known = b"QEMU Learn Board" in eeprom.read_bytes()
    print(200 if known or bug == "known" else 404, end="")
elif "sensor-path" in sys.argv[0]:
    with open(here / "sensor.args", "a") as log:
        print(*sys.argv[1:], file=log)
    known = b"QEMU Learn Board" in eeprom.read_bytes()
    if bug in ("down", "half") or not device.exists() or not known and "--sysfs" not in sys.argv:
        sys.exit(2)
    name = (device / "name").read_text().strip()
    written = (device / "hwmon/hwmon0/update_interval").read_text() == "220\n"
    real = "0.0625" if name != "lm75" and (written and bug != "coarse" or bug == "fixed") else "0.5"
    asked = sys.argv[sys.argv.index("--step") + 1] if "--step" in sys.argv else "0.5"
    print("sysfs    42 度")
    sys.exit(real != asked)
else:
    args = sys.argv[1:]
    with open(here / "boots", "a") as log:
        print(*args, file=log)
    if bug == "busy":
        sys.exit(2)
    split = args.index("--")
    boot(Path(args[split - 1]).read_text())
    if "none" not in args[:split]:
        eeprom.write_bytes(b"QEMU Learn Board")
        settle()
    print("SHA-256: 0")
    print("Ready: 60.0 秒", flush=True)
    failed = subprocess.run(args[split + 1:]).returncode
    sys.exit(1 if failed or bug == "leftover" else 0)
"""
ROWS = 15

# 哪裡不對時，紅的該是哪幾列
RED = {
    "ghost": ["就沒有裝置", "晶片其實還在", "手動加回來", "拿得掉", "寫成 tmp105", "手動加的，寫了", "重開機",
              "裝置自己回來", "自己回來的，寫了", "又不見"],
    "absent": ["裝置就在", "拿不掉", "型號換了", "device tree 加的，寫了"],
    "old-model": ["型號換了", "device tree 加的，寫了"],
    "loose": ["拿不掉"],
    "no-chip": ["晶片其實還在"],
    "echo": ["晶片其實還在"],
    "deaf": ["手動加回來", "拿得掉", "寫成 tmp105", "手動加的，寫了", "重開機"],
    "blip": ["拿不掉", "拿得掉", "寫成 tmp105", "手動加的，寫了", "重開機"],
    "sticky": ["拿不掉", "拿得掉", "寫成 tmp105", "手動加的，寫了", "重開機"],
    "stamped": ["手動加回來", "拿得掉", "寫成 tmp105", "手動加的，寫了", "重開機"],
    "coarse": ["手動加的，寫了", "自己回來的，寫了", "device tree 加的，寫了"],
    "fixed": ["寫成 tmp105", "型號換了"],
    "remembers": ["重開機"],
    "away": ["重開機"],
    "never": ["裝置自己回來", "自己回來的，寫了", "又不見"],
    "stays": ["又不見"],
    "known": ["裝置就在", "就沒有裝置"],
    "sick": ["每一次開機都順利"],
    "leftover": ["每一次開機都順利"],
}


class AcceptStep13(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir)
        script = (ROOT / "scripts/accept-step13.sh").read_text()
        self.assertIn("-lt 40000000 ]", script)  # 等不到東西的時候不要真的等 40 秒
        self.assertIn("SECONDS + 300", script)
        for name, text in (("bin/sleep", "#!/bin/sh\n"),
                           ("scripts/accept-step13.sh", script.replace("-lt 40000000 ]", "-lt 300000 ]")
                            .replace("SECONDS + 300", "SECONDS + 1")),
                           *((f"bin/{tool}", BOARD) for tool in ("sshpass", "curl", "i2cget", "systemctl", "obmcutil",
                                                                 "busctl")),
                           ("scripts/boot-bmc.sh", BOARD), ("tools/sensor-path", BOARD)):
            path = self.dir / name
            path.parent.mkdir(exist_ok=True)
            path.write_text(text)
            path.chmod(0o755)
        shutil.copy(ROOT / "tools/fru", self.dir / "tools/fru.real")
        (self.dir / "tools/fru").write_text('#!/bin/sh\n[ "$FAKE_BUG" != no-fru ] || exit 1\n'
                                            'exec python3 "$0.real" "$@"\n')
        (self.dir / "tools/fru").chmod(0o755)
        (self.dir / "tmp").mkdir()
        self.images = []
        for kind in ("learn", "no-lm75", "tmp105"):
            self.images.append(self.dir / f"evb-{kind}.static.mtd")
            self.images[-1].write_text(kind)

    def accept(self, *args, bug=""):
        (self.dir / "count").write_text("0")
        done = subprocess.run([self.dir / "scripts/accept-step13.sh", *map(str, args or ("my-qemu", *self.images))],
                              text=True, capture_output=True, timeout=120,
                              env=os.environ | {"PATH": f"{self.dir}/bin:{os.environ['PATH']}", "FAKE_BUG": bug,
                                                "FAKE_DIR": str(self.dir), "TMPDIR": str(self.dir / "tmp")})
        self.out, self.err = done.stdout, done.stderr
        return done.returncode

    def assert_red(self, *names):
        """紅的就是這幾列，一列都不多。"""
        bad = [line for line in self.out.splitlines() if line.endswith("| ❌ |")]
        self.assertEqual(len(bad), len(names), self.out + self.err)
        for line, name in zip(bad, names):
            self.assertIn(name, line)

    def test_everything_fine(self):
        self.assertEqual(self.accept(), 0, self.out + self.err)
        self.assertEqual(self.out.count("| ✅ |"), ROWS, self.out + self.err)
        self.assert_red()
        self.assertEqual(list((self.dir / "tmp").iterdir()), [], "暫存檔沒有清掉")

    def test_boots(self):
        self.assertEqual(self.accept(), 0, self.out + self.err)
        boots = [line.split(" -- ")[0] for line in (self.dir / "boots").read_text().splitlines()]
        learn, no_lm75, tmp105 = self.images
        self.assertEqual(boots, [f"-M ast2600-evb -q my-qemu -e none {learn}",
                                 f"-M ast2600-evb -q my-qemu -e none {no_lm75}",
                                 f"-M ast2600-evb -q my-qemu {no_lm75}", f"-M ast2600-evb -q my-qemu {tmp105}"])

    def test_temperatures_between_two_steps(self):
        # 42 度在兩種格子上都有。要用不在格子上的，才分得出是幾個 bit
        self.accept()
        asked = (self.dir / "sensor.args").read_text().splitlines()
        self.assertEqual(asked, ["--sysfs 42.3", "--sysfs 42.3", "--sysfs --step 0.0625 42.3", "42.3",
                                 "--step 0.0625 42.3 -10.3", "42.3", "--step 0.0625 42.3 -10.3"])

    def test_no_connection_is_never_good(self):
        # 「不在」和「問不到」是兩回事。bus 整條不見的話，也不能說是裝置不在
        self.assertEqual(self.accept(bug="down"), 1)
        self.assertNotIn("| ✅ |", self.out)
        for bug in ("cut", "no-bus"):
            self.assertEqual(self.accept(bug=bug), 1)
            self.assertRegex(self.out, r"就沒有裝置 .*❌")
        self.assertEqual(self.accept(bug="half"), 1)
        self.assertGreater(self.out.count("| ❌ |"), 5, self.out)

    def test_busy_port(self):
        self.assertEqual(self.accept(bug="busy"), 2)
        self.assertEqual(len((self.dir / "boots").read_text().splitlines()), 1)

    def test_never_comes_back(self):
        # 沒有回來，就不能說「手動加的還在」：那是重開之前看到的
        self.assertEqual(self.accept(bug="lost"), 1)
        row = next(line for line in self.out.splitlines() if "重開機" in line)
        self.assertIn("300 秒內沒有回到 Ready", row)
        self.assertNotIn("by-hand", row)

    def test_no_other_board(self):
        # 環境的問題，而且要在開機之前就說，不要等八分鐘
        self.assertEqual(self.accept(bug="no-fru"), 2)
        self.assertFalse((self.dir / "boots").exists())
        self.assertEqual(list((self.dir / "tmp").iterdir()), [], "暫存檔沒有清掉")

    def test_usage(self):
        for args in (("my-qemu",), ("my-qemu", *self.images[:2]), ("-w", "my-qemu", *self.images),
                     ("my-qemu", *self.images, "extra")):
            self.assertEqual(self.accept(*args), 2, args)
            self.assertIn("accept-step13.sh", self.err)
        self.assertEqual(self.accept("my-qemu", *self.images[:2], self.dir / "gone.mtd"), 2)
        self.assertIn("gone.mtd", self.err)
        self.assertFalse((self.dir / "boots").exists())


def red(bug, names):
    def test(self):
        self.assertEqual(self.accept(bug=bug), 1, self.out + self.err)
        self.assert_red(*names)
    return test


# 一種一個測試，才知道是哪一種放過了
for BUG, NAMES in RED.items():
    setattr(AcceptStep13, "test_red_" + BUG.replace("-", "_"), red(BUG, NAMES))


if __name__ == "__main__":
    unittest.main()
