#!/usr/bin/env python3
"""scripts/accept-step15.sh 的測試：驗收會不會放過不該放過的東西。用假的 BMC，約十秒跑完。

在 repo 根目錄執行：python3 tests/test_accept_step15.py
"""
import os
import shutil
import subprocess
import tempfile
import unittest
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STEPS = (1, 3, 4, 7, 8, 9, 10, 11, 12, 13, 14)

# 假的 BMC。/etc、/sys、/proc 是真的目錄，驗收腳本的指令真的由 sh 執行。FAKE_BUG 是哪裡不對：
#   machine   os-release 還是 EVB 的                hostname  主機名稱還是 EVB 的
#   dts       device tree 還是 EVB 的               ports     多了一個網路孔
#   buses     多了一條 I2C                          counter   開機計數器沒有啟動
#   driver    晶片由內建的驅動管                     sensor    感測器走不到 Redfish
#   late      驅動比服務晚載入                      noload    服務啟動時沒有先載入驅動
#   gone      重新啟動服務，驅動沒有回來              stuck     rmmod 沒有作用
#   sick      有服務失敗                            down      一直連不上
#   leftover  都做完了，QEMU 卻關不掉               busy      說環境有問題
#   twice     全新的 flash，計數器卻說第二次          badload   服務啟動時載入失敗
#   unknown   問不到服務什麼時候啟動                 refused   重新啟動服務失敗
#   crash     沒有關電的那支服務，管主機狀態的當掉     shaky     那支服務在，管主機狀態的還是當掉過
#   idle      沒有當掉，可是根本沒走到關電那一步
#   early     關電的服務是開機時跑的，不是這次
#   stepN     Step N 的驗收有一項不符合             busyN     Step N 的驗收說環境有問題
#   emptyN    Step N 的驗收什麼都沒印，卻說通過
BOARD = r"""#!/usr/bin/env python3
import os, shutil, subprocess, sys
from pathlib import Path
here, bug, tool = Path(os.environ["FAKE_DIR"]), os.environ.get("FAKE_BUG", ""), Path(sys.argv[0]).name
chip = here / "sys/bus/i2c/devices/8-004d"
modules = here / "proc/modules"

def bind():
    (chip / "driver").unlink(missing_ok=True)
    (chip / "driver").symlink_to("../../drivers/" + ("lm75" if bug == "driver" else "learn-lm75"))
    modules.write_text("" if bug == "driver" else "learn_lm75 12288 0 - Live 0x7f000000 (O)\n")

if tool == "sshpass":
    if bug == "down":
        sys.exit(255)
    command = " ".join(sys.argv[sys.argv.index("root@127.0.0.1") + 1:])  # ssh 也是這樣接起來
    for root in ("etc", "sys", "proc"):
        command = command.replace(f"/{root}/", f"{here}/{root}/")
    sys.exit(subprocess.run(["sh", "-c", command]).returncode)
elif tool == "obmcutil":
    (here / "on").touch()
elif tool == "hostname":
    print("evb-ast2600" if bug == "hostname" else "learn-board")
elif tool == "rmmod":
    if bug != "stuck":
        (chip / "driver").unlink()
        modules.write_text("")
elif tool == "dmesg":
    if bug != "driver":
        print(f"[   {'61' if bug == 'late' else '40'}.123456] learn_lm75: loading out-of-tree module taints kernel.")
        print("[   70.000000] learn_lm75: something later")
elif tool == "busctl":
    if bug == "counter":
        sys.exit(1)
    print("t 2" if bug == "twice" else "t 1")
elif tool == "systemctl":
    if "--failed" in sys.argv:
        if bug == "sick" or (here / "on").exists():  # 主機開不起來，會留下失敗的服務
            print("xyz.service loaded failed failed Something")
    elif "restart" in sys.argv:
        with open(here / "restarts", "a") as log:
            print(sys.argv[-1], file=log)
        if bug not in ("gone", "stuck"):
            bind()
        sys.exit(bug == "refused")
    elif "ExecMainStartTimestampMonotonic" in sys.argv:
        print("" if bug == "unknown" else 45_500_000)
    elif "ExecMainExitTimestampMonotonic" in sys.argv:
        before = 30_000_000 if bug == "early" else 0  # 開機途中就有人跑過它
        print(90_000_000 if (here / "on").exists() and bug not in ("crash", "idle", "early") else before)
    elif "NRestarts" in sys.argv:
        print(int((here / "on").exists() and bug in ("crash", "shaky")))
    elif "ExecStartPre" in sys.argv:
        if bug != "noload":
            print("{ path=/sbin/modprobe ; argv[]=/sbin/modprobe learn-lm75 ; ignore_errors=yes ; start_time=[x] ; stop_time=[y] ; pid=1 ; code=exited ; status=" +
                  ("1 }" if bug == "badload" else "0 }"))
elif tool == "sensor-path":
    if os.environ.get("BMC_PASSWORD") != "0penBmc":
        sys.exit(2)
    if not (chip / "driver").is_symlink():
        sys.exit(2)
    sys.exit(1 if bug == "sensor" else 0)
elif tool.startswith("accept-step"):
    step = int(tool[11:13])
    with open(here / "boots", "a") as log:
        print(step, os.environ.get("BMC_MACHINE", "-"), *sys.argv[1:], file=log)
    if bug == f"busy{step}":
        sys.exit(2)
    if bug != f"empty{step}":
        print("| 檢查 | 結果 | 符合 |\n| --- | --- | --- |\n| 一 | x | ✅ |")
        print(f"| 二 | x | {'❌' if bug == f'step{step}' else '✅'} |")
    sys.exit(bug == f"step{step}")
else:
    args = sys.argv[1:]
    with open(here / "boots", "a") as log:
        print("boot", *args[:args.index("--")], file=log)
    if bug == "busy":
        sys.exit(2)
    evb = lambda name, theirs, ours: theirs if bug == name else ours
    files = {"etc/os-release": f'ID=x\nOPENBMC_TARGET_MACHINE="{evb("machine", "evb-ast2600", "learn-board")}"\n',
             "proc/device-tree/model": evb("dts", "AST2600 EVB", "Learn Board BMC") + "\0",
             "proc/device-tree/compatible": evb("dts", "aspeed,ast2600-evb", "poyilee1030,learn-board") + "\0aspeed,ast2600\0"}
    for name, text in files.items():
        (here / name).parent.mkdir(parents=True, exist_ok=True)
        (here / name).write_text(text)
    for name in ["eth0", "lo", *evb("ports", ["eth1"], [])]:
        (here / "sys/class/net" / name).mkdir(parents=True)
    for name in ["7-0050", "i2c-7", "i2c-8", *evb("buses", ["i2c-0"], [])]:
        (here / "sys/bus/i2c/devices" / name).mkdir(parents=True)
    chip.mkdir()
    bind()
    print("Ready: 60.0 秒", flush=True)
    failed = subprocess.run(args[args.index("--") + 1:]).returncode
    sys.exit(1 if failed or bug == "leftover" else 0)
"""

CHECKS = ["說自己是誰", "自己的 device tree", "只有板子上有的", "開機計數器", "自己的驅動，溫度走到 Redfish", "驅動比服務早",
          "重新啟動服務，驅動就回來", "主機開機失敗，程式沒有當掉", "這次開機順利"]
RED = {
    "machine": ["說自己是誰"],
    "hostname": ["說自己是誰"],
    "dts": ["自己的 device tree"],
    "ports": ["只有板子上有的"],
    "buses": ["只有板子上有的"],
    "counter": ["開機計數器"],
    "twice": ["開機計數器"],
    "driver": ["自己的驅動，溫度走到 Redfish", "驅動比服務早", "重新啟動服務，驅動就回來"],
    "sensor": ["自己的驅動，溫度走到 Redfish", "重新啟動服務，驅動就回來"],
    "late": ["驅動比服務早"],
    "noload": ["驅動比服務早"],
    "badload": ["驅動比服務早"],
    "unknown": ["驅動比服務早"],
    "gone": ["重新啟動服務，驅動就回來"],
    "stuck": ["重新啟動服務，驅動就回來"],
    "refused": ["重新啟動服務，驅動就回來"],
    "crash": ["主機開機失敗，程式沒有當掉"],
    "early": ["主機開機失敗，程式沒有當掉"],
    "idle": ["主機開機失敗，程式沒有當掉"],
    "shaky": ["主機開機失敗，程式沒有當掉"],
    "sick": ["這次開機順利"],
    "leftover": ["這次開機順利"],
}


class Run:
    """跑一次驗收，全部放在自己的目錄裡，所以可以好幾個一起跑。"""

    def __init__(self, bug="", *args, images=("", "-lm75", "-no-lm75", "-tmp105"), password="0penBmc", without=""):
        with tempfile.TemporaryDirectory() as folder:
            here = Path(folder)
            for name in ("scripts/boot-bmc.sh", "tools/sensor-path", *(f"scripts/accept-step{step:02}.sh" for step in STEPS),
                         *(f"bin/{tool}" for tool in ("sshpass", "obmcutil", "hostname", "rmmod", "dmesg", "busctl", "systemctl"))):
                path = here / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(BOARD)
                path.chmod(0o755)
            for tool in ("sleep", "curl", "ipmitool", "meson", "g++"):  # 後四個只看在不在
                (here / "bin" / tool).write_text("#!/bin/sh\n")
                (here / "bin" / tool).chmod(0o755)
            path = os.environ["PATH"]
            if without:  # 這台電腦可能真的有裝，所以另外做一個沒有它的 /usr/bin
                (here / "bin" / without).unlink()
                path = here / "usr"
                path.mkdir()
                for tool in Path("/usr/bin").iterdir():
                    if tool.name != without:
                        (path / tool.name).symlink_to(tool)
            shutil.copy(ROOT / "scripts/accept-step15.sh", here / "scripts")
            (here / "images").mkdir()
            (here / "tmp").mkdir()
            for kind in images:
                (here / f"images/learn-board{kind}.static.mtd").touch()
            env = {name: value for name, value in os.environ.items() if name != "BMC_MACHINE"}
            done = subprocess.run([here / "scripts/accept-step15.sh", *(args or ("my-qemu", "images"))], text=True,
                                  capture_output=True, timeout=120, cwd=here,
                                  env=env | {"PATH": f"{here}/bin:{path}", "FAKE_BUG": bug,
                                             "FAKE_DIR": folder, "TMPDIR": f"{here}/tmp", "BMC_PASSWORD": password})
            self.code, self.out, self.err = done.returncode, done.stdout, done.stderr
            self.left = list((here / "tmp").iterdir())
            boots = here / "boots"
            self.boots = boots.read_text().splitlines() if boots.exists() else []
        self.rows = [line for line in self.out.splitlines() if line.endswith(("| ✅ |", "| ❌ |"))]
        self.red = [line for line in self.rows if line.endswith("| ❌ |")]


def only_15(bug):
    return Run(bug, "-s", "15", "my-qemu", "images")


class AcceptStep15(unittest.TestCase):
    def test_everything_fine(self):
        run = Run()
        self.assertEqual(run.code, 0, run.out + run.err)
        names = [row.split(" | ")[0][2:] for row in run.rows]
        self.assertEqual(names, CHECKS + [f"Step {n} 的驗收" for n in (1, 7, 8, 9, 10, 11, 12, 13, 14)], run.out)
        self.assertEqual(run.red, [])
        self.assertEqual(run.left, [], "暫存檔沒有清掉")
        board = "images/learn-board"
        self.assertEqual(run.boots, [
            f"boot -M ast2600-evb -q my-qemu {board}.static.mtd",
            f"1 ast2600-evb my-qemu {board}.static.mtd",
            f"7 ast2600-evb -M ast2600-evb my-qemu {board}.static.mtd",  # 它自己會再跑 Step 3 和 4 的
            *(f"{n} ast2600-evb my-qemu {board}.static.mtd" for n in (8, 9, 10)),
            f"11 ast2600-evb -M ast2600-evb my-qemu {board}.static.mtd",
            f"12 ast2600-evb my-qemu {board}.static.mtd",
            f"13 ast2600-evb my-qemu {board}-lm75.static.mtd {board}-no-lm75.static.mtd {board}-tmp105.static.mtd",
            f"14 ast2600-evb my-qemu {board}-lm75.static.mtd {board}.static.mtd"])

    def test_every_kind_of_wrong(self):
        # 不能用 thread：一條在寫假的腳本時，另一條剛好開了新的程式，寫到一半的檔案會跟著過去，
        # 接著執行那支腳本，就可能說 Text file busy。GitHub 上碰到過
        with ProcessPoolExecutor(os.cpu_count()) as pool:
            runs = dict(zip(RED, pool.map(only_15, RED)))
        for bug, names in RED.items():
            with self.subTest(bug):
                run = runs[bug]
                self.assertEqual(run.code, 1, run.out + run.err)
                self.assertEqual(len(run.rows), len(CHECKS), run.out)
                self.assertEqual([row.split(" | ")[0][2:] for row in run.red], names, run.out + run.err)

    def test_no_connection_is_never_good(self):
        run = Run("down", "-s", "15", "my-qemu", "images")
        self.assertEqual((run.code, len(run.red)), (1, len(CHECKS)), run.out)

    def test_earlier_steps(self):
        for bug, step in (("step9", 9), ("empty12", 12), ("step1", 1)):
            with self.subTest(bug):
                run = Run(bug, "-s", f"{step} 8", "my-qemu", "images")
                self.assertEqual(run.code, 1, run.out)
                self.assertEqual([row.split(" | ")[0][2:] for row in run.red], [f"Step {step} 的驗收"])
                self.assertEqual(len(run.rows), 2)  # 一個不過，後面的照樣跑
        # 可以只跑 Step 3 或 4，不用連 Step 7 一起
        run = Run("", "-s", "3 4", "my-qemu", "images")
        self.assertEqual(run.code, 0, run.out + run.err)
        self.assertEqual(run.boots, [f"{n} ast2600-evb my-qemu images/learn-board.static.mtd" for n in (3, 4)])
        run = Run("", "-c", "some.pl", "-s", "14", "my-qemu", "images")
        self.assertIn("14 ast2600-evb -c some.pl my-qemu", run.boots[0])

    def test_tables_of_the_earlier_steps_are_shown(self):
        run = Run("step9", "-s", "9", "my-qemu", "images")
        self.assertIn("| 二 | x | ❌ |", run.err)
        self.assertIn("1 項符合，1 項不符合", run.red[0])

    def test_password_of_another_bmc(self):
        self.assertEqual(Run("", "-s", "15", "my-qemu", "images", password="another-bmc").code, 0)

    def test_environment(self):
        self.assertEqual(Run("busy", "-s", "15", "my-qemu", "images").code, 2)
        run = Run("busy9", "-s", "8 9 10", "my-qemu", "images")
        self.assertEqual(run.code, 2)
        self.assertEqual(len(run.boots), 2)
        self.assertEqual(len(run.rows), 1, run.out)  # 前面跑了一個小時的，不能跟著不見

    def test_missing_tool_is_said_at_once(self):
        run = Run("", "-s", "8 9", "my-qemu", "images", without="meson")
        self.assertEqual((run.code, run.boots), (2, []))
        self.assertIn("meson", run.err)
        self.assertEqual(Run("", "-s", "8", "my-qemu", "images", without="meson").code, 0)

    def test_missing_image_is_said_at_once(self):
        run = Run(images=("", "-lm75", "-tmp105"))
        self.assertEqual((run.code, run.boots), (2, []))
        self.assertIn("learn-board-no-lm75.static.mtd", run.err)
        run = Run("", "-s", "8 14", "my-qemu", "images", images=("",))
        self.assertEqual((run.code, run.boots), (2, []))
        # 用不到的不用有
        self.assertEqual(Run("", "-s", "8", "my-qemu", "images", images=("",)).code, 0)

    def test_usage(self):
        for args in (["my-qemu"], ["my-qemu", "images", "x"], ["-s", "2", "my-qemu", "images"], ["-s", "", "my-qemu", "images"],
                     ["-s", "8x", "my-qemu", "images"], ["-z", "my-qemu", "images"]):
            with self.subTest(args=args):
                run = Run("", *args)
                self.assertEqual((run.code, run.boots), (2, []))
                self.assertIn("accept-step15.sh", run.err)


if __name__ == "__main__":
    unittest.main()
