#!/usr/bin/env python3
"""scripts/accept-step14.sh 的測試：驗收會不會放過不該放過的東西。用假的 BMC，約二十秒跑完。

在 repo 根目錄執行：python3 tests/test_accept_step14.py
"""
import os
import shutil
import subprocess
import tempfile
import unittest
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# 假的 BMC。/sys 是一個真的目錄，驗收腳本的指令真的由 sh 執行，做完之後再照 kernel 的反應改目錄。
# FAKE_BUG 是哪裡不對：
#   taken     換了型號，還是被內建的驅動拿走        unloaded  驅動在 image 裡，沒有人載入
#   static    驅動編在 kernel 裡，不是載入的        nearest   自己的驅動取最近的一格，不是往下
#   control   內建的那一支讀錯                      wrap      自己的驅動沒有把上下限夾住
#   both      兩支的上下限錯得一樣                  readonly  上下限寫不進去
#   stuck     rmmod 沒有作用                        vanish    rmmod 連裝置都不見了
#   lost      modprobe 沒有作用                     sick      有服務失敗
#   leftover  都做完了，QEMU 卻關不掉               down      一直連不上
#   step08    Step 8 的驗收有一項不符合             empty     Step 8 的驗收什麼都沒印，卻說通過
#   style1    第一個檔案有 error                    style2    第二個檔案有 error
#   mute      checkpatch.pl 沒有說結果              model     驅動對，device tree 還是舊的型號
#   limits    內建的那一支上下限不同                cached    卸載之後還讀得到
#   other     卸載之後換別的驅動接手                remains   卸載之後 hwmon 的目錄還在
#   after     再載入之後讀錯
#   busy      一開始就說環境有問題                  busy08    Step 8 的驗收說環境有問題
#   half      開到一半就不見了，只有對照組那次開得起來
BOARD = r"""#!/usr/bin/env python3
import math, os, shutil, subprocess, sys
from pathlib import Path
here, bug, tool = Path(os.environ["FAKE_DIR"]), os.environ.get("FAKE_BUG"), Path(sys.argv[0]).name
chip = here / "sys/bus/i2c/devices/8-004d"
hwmon = chip / "hwmon/hwmon3"
modules = here / "proc/modules"

def bind(driver):
    hwmon.mkdir(parents=True)
    (chip / "driver").unlink(missing_ok=True)
    (chip / "driver").symlink_to(f"../../../../bus/i2c/drivers/{driver}")
    (hwmon / "name").write_text(driver.replace("-", "_") + "\n")
    for name in ("temp1_max", "temp1_max_hyst"):
        (hwmon / name).write_text("80000\n")

def unbind():
    shutil.rmtree(chip / "hwmon")
    if bug == "remains":
        (chip / "hwmon").mkdir()
    (chip / "driver").unlink()
    if bug == "other":
        (chip / "driver").symlink_to("../../../../bus/i2c/drivers/dummy")

def ours():
    return (chip / "driver").is_symlink() and os.readlink(chip / "driver").endswith("learn-lm75")

if tool == "sshpass":
    if bug == "down":
        sys.exit(255)
    command = sys.argv[-1]
    if "for v in" in command:  # kernel 會把寫進去的數字換成晶片存得下的，普通的檔案不會，所以自己做
        if not hwmon.exists():
            sys.exit(1)
        for _ in range(2):
            for value in (80250, -10250, 200000, -200000):
                if bug == "readonly" and ours():
                    print("寫不進去")
                    continue
                if bug != "both" and not (bug == "wrap" and ours()) and not (bug == "limits" and not ours()):
                    value = max(-55000, min(125000, value))
                print(int(math.copysign(math.floor(abs(value) / 500 + 0.5), value)) * 500)
        sys.exit(0)
    sys.exit(subprocess.run(["sh", "-c", command.replace("/sys/", f"{here}/sys/").replace("/proc/", f"{here}/proc/")]).returncode)
elif tool == "rmmod":
    assert sys.argv[1:] == ["learn_lm75"], sys.argv
    if not ours():
        sys.exit(1)
    if bug != "stuck":
        modules.write_text("")
        shutil.rmtree(chip) if bug == "vanish" else unbind()
elif tool == "modprobe":
    if bug not in ("lost", "vanish") and not ours():
        bind("learn-lm75")
elif tool == "systemctl":
    assert sys.argv[1] == "--failed"
    if bug == "sick":
        print("xyz.service loaded failed failed Something")
elif tool == "sensor-path":
    if os.environ.get("BMC_PASSWORD", "0penBmc") != "0penBmc":
        sys.exit(2)
    args = sys.argv[1:]
    assert args[0] == "--sysfs"
    if args[1:2] == ["-t"]:
        args = args[:1] + args[3:]
    if bug == "cached" and not hwmon.exists():
        sys.exit(0)
    if bug == "down" or not hwmon.exists():
        sys.exit(2)
    code = 0
    for text in args[1:]:
        right = math.floor(float(text) * 2) / 2
        wrong = bug == "nearest" and ours() or bug == "control" and not ours()
        value = math.floor(float(text) * 2 + 0.5) / 2 if wrong else right
        code = code or int(value != right or bug == "after" and text == "61.5")
        print(f"設成 {text} 度，每一層都該是 {right:g} 度")
        print(f"QEMU     {text} 度")
        print(f"sysfs    {value:g} 度  0.05 秒")
    sys.exit(code)
elif tool == "accept-step08.sh":
    with open(here / "boots", "a") as log:
        print("step08", *sys.argv[1:], file=log)
    if bug == "busy08":
        sys.exit(2)
    if bug != "empty":
        print("| 設成 42 度 | 42 | ✅ |")
        print(f"| 設成 25 度 | 25 | {'❌' if bug == 'step08' else '✅'} |")
    sys.exit(bug == "step08")
else:
    args = sys.argv[1:]
    with open(here / "boots", "a") as log:
        print(*args, file=log)
    split = args.index("--")
    kind = Path(args[split - 1]).read_text()
    if bug == "busy" or bug == "half" and kind != "learn":
        sys.exit(2 if bug == "busy" else 1)
    shutil.rmtree(here / "sys", ignore_errors=True)
    (chip / "of_node").mkdir(parents=True)
    modules.parent.mkdir(exist_ok=True)
    modules.write_text("")
    mine = kind != "learn"
    (chip / "of_node/compatible").write_text(("poyilee1030,learn-lm75" if mine and bug != "model" else "national,lm75") + "\0")
    if not mine or bug == "taken":
        bind("lm75")
    elif bug != "unloaded":
        bind("learn-lm75")
        if bug != "static":
            modules.write_text("learn_lm75 12288 0 - Live 0x7f000000 (O)\n")
    print("Ready: 60.0 秒", flush=True)
    failed = subprocess.run(args[split + 1:]).returncode
    sys.exit(1 if failed or bug == "leftover" else 0)
"""
# 假的 checkpatch.pl，格式和真的一樣。真的有 warning 時結束碼也是 1，不能當成有 error
STYLE = r"""my $file = $ARGV[-1];
die "沒有這個檔案\n" unless -r $file && "@ARGV[0,1]" eq "--no-tree -f";
exit 1 if $ENV{FAKE_BUG} eq "mute";
my $errors = $ENV{FAKE_BUG} eq ($file =~ /convert\.h$/ ? "style2" : "style1") ? 1 : 0;
print "total: $errors errors, 2 warnings, 40 lines checked\n";
exit 1;
"""

CHECKS = ["checkpatch", "對照組", "內建的，十個溫度", "開機就用", "十個溫度，和", "寫上下限", "卸載之後", "再載入",
          "Step 8", "每一次開機"]
# 哪裡不對時，紅的該是哪幾列
RED = {
    "taken": ["開機就用", "卸載之後", "再載入"],
    "unloaded": ["開機就用", "十個溫度，和", "寫上下限", "卸載之後"],
    "static": ["開機就用"],
    "nearest": ["十個溫度，和"],
    "control": ["內建的，十個溫度", "十個溫度，和"],
    "wrap": ["寫上下限"],
    "both": ["寫上下限"],
    "readonly": ["寫上下限"],
    "stuck": ["卸載之後"],
    "vanish": ["卸載之後", "再載入"],
    "lost": ["再載入"],
    "sick": ["每一次開機"],
    "leftover": ["每一次開機"],
    "step08": ["Step 8"],
    "empty": ["Step 8"],
    "style1": ["checkpatch"],
    "style2": ["checkpatch"],
    "model": ["開機就用", "卸載之後", "再載入"],
    "limits": ["寫上下限"],
    "cached": ["卸載之後"],
    "other": ["卸載之後"],
    "remains": ["卸載之後"],
    "after": ["再載入"],
    "mute": ["checkpatch"],
}


class Run:
    """跑一次驗收，全部放在自己的目錄裡，所以可以好幾個一起跑。"""

    def __init__(self, bug="", args=None, headers=True, password="0penBmc"):
        with tempfile.TemporaryDirectory() as folder:
            here = Path(folder)
            for name, text in (("scripts/accept-step14.sh", (ROOT / "scripts/accept-step14.sh").read_text()),
                               ("src/linux-headers-6.8.0-9/scripts/checkpatch.pl", "die;"),
                               ("src/linux-headers-6.8.0-51/scripts/checkpatch.pl", STYLE),
                               *((f"bin/{tool}", BOARD) for tool in ("sshpass", "rmmod", "modprobe", "systemctl")),
                               *((name, BOARD) for name in ("scripts/boot-bmc.sh", "scripts/accept-step08.sh",
                                                            "tools/sensor-path"))):
                path = here / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(text)
                path.chmod(0o755)
            if not headers:
                shutil.rmtree(here / "src")
            shutil.copytree(ROOT / "learn-lm75", here / "learn-lm75")
            (here / "tmp").mkdir()
            for kind in ("learn", "learn-lm75"):
                (here / f"evb-{kind}.mtd").write_text(kind)
            args = ["my-qemu", "evb-learn.mtd", "evb-learn-lm75.mtd"] if args is None else args
            done = subprocess.run([here / "scripts/accept-step14.sh", *args], text=True, capture_output=True, timeout=120,
                                  cwd=here, env=os.environ | {"PATH": f"{here}/bin:{os.environ['PATH']}", "FAKE_BUG": bug,
                                                              "FAKE_DIR": folder, "HEADERS": f"{here}/src",
                                                              "TMPDIR": f"{here}/tmp", "BMC_PASSWORD": password})
            self.code, self.out, self.err = done.returncode, done.stdout, done.stderr
            self.left = list((here / "tmp").iterdir())
            boots = here / "boots"
            self.boots = boots.read_text().splitlines() if boots.exists() else []
        self.rows = [line for line in self.out.partition("| 檢查 |")[2].splitlines()[2:] if line]
        self.red = [line for line in self.rows if line.endswith("| ❌ |")]


class AcceptStep14(unittest.TestCase):
    def test_everything_fine(self):
        run = Run()
        self.assertEqual(run.code, 0, run.out + run.err)
        self.assertEqual(len(run.rows), len(CHECKS), run.out)
        for row, check in zip(run.rows, CHECKS):
            self.assertIn(check, row)
            self.assertTrue(row.endswith("| ✅ |"), row)
        self.assertEqual(run.left, [], "暫存檔沒有清掉")
        # ROADMAP 說十個溫度點，要看得到每一個
        temperatures = [line.split(" | ") for line in run.out.partition("\n\n| 檢查")[0].splitlines()[4:]]
        self.assertEqual(len(temperatures), 10)
        self.assertEqual(temperatures[2], ["| -10.3", "-10.5", "-10.5", "✅ |"])
        self.assertGreaterEqual(sum(float(row[0][2:]) < 0 for row in temperatures), 4, "負數要夠多")
        # 三次都是該開的那一個
        self.assertEqual([boot.split(" -- ")[0] for boot in run.boots],
                         ["-M ast2600-evb -q my-qemu evb-learn.mtd", "-M ast2600-evb -q my-qemu evb-learn-lm75.mtd",
                          "step08 my-qemu evb-learn-lm75.mtd"])

    def test_every_kind_of_wrong(self):
        # 不能用 thread：一條在寫假的腳本時，另一條剛好開了新的程式，寫到一半的檔案會跟著過去，
        # 接著執行那支腳本，就可能說 Text file busy。GitHub 上碰到過
        with ProcessPoolExecutor(os.cpu_count()) as pool:
            runs = dict(zip(RED, pool.map(Run, RED)))
        for bug, names in RED.items():
            with self.subTest(bug):
                run = runs[bug]
                self.assertEqual(run.code, 1, run.out + run.err)
                self.assertEqual(len(run.rows), len(CHECKS), run.out)
                # 紅的就是這幾列，一列都不多
                self.assertEqual([next(c for c in CHECKS if c in line.split(" | ")[0]) for line in run.red], names, run.out + run.err)

    def test_no_connection_is_never_good(self):
        run = Run("down")
        self.assertEqual(run.code, 1)
        good = [row for row in run.rows if row.endswith("| ✅ |")]
        self.assertEqual(len(good), 2, run.out)  # checkpatch 和假的 Step 8，這兩個不靠這條連線
        # 兩邊都問不到，不能算「相同」
        self.assertNotIn("✅", run.out.partition("| 檢查 |")[0])

    def test_wrong_limits_are_shown(self):
        # 錯的是哪一支、哪一個檔案，看表就要知道
        row, = Run("limits").red
        self.assertIn("讀回 80500 -10500 125000 -55000 80500 -10500 125000 -55000，內建的是 80500 -10500 200000", row)

    def test_red_rows_say_why(self):
        # 紅的那一列，寫的不能和通過時一樣
        for bug, check, why in (("static", "開機就用", "learn_lm75 0"), ("stuck", "卸載之後", "rmmod 之後 hwmon 還在"),
                                ("cached", "卸載之後", "溫度還讀得到"), ("vanish", "卸載之後", "驅動是 問不到"),
                                ("after", "再載入", "61.5 度讀不對")):
            with self.subTest(bug):
                self.assertIn(why, next(row for row in Run(bug).red if check in row))

    def test_password_of_another_bmc(self):
        # 你的 shell 裡可能設了別台 BMC 的密碼
        run = Run(password="another-bmc")
        self.assertEqual(run.code, 0, run.out + run.err)

    def test_second_boot_fails(self):
        run = Run("half")
        self.assertEqual(run.code, 1)
        self.assertIn("不順利的：ours", run.out)
        self.assertNotIn("✅", run.out.partition("| 檢查 |")[0])

    def test_environment(self):
        for bug in ("busy", "busy08"):
            self.assertEqual(Run(bug).code, 2)
        run = Run(headers=False)  # 沒裝 linux-headers：開機之前就要說
        self.assertEqual((run.code, run.boots), (2, []))
        self.assertIn("checkpatch.pl", run.err)

    def test_usage(self):
        images = ["evb-learn.mtd", "evb-learn-lm75.mtd"]
        for args in ([], ["my-qemu", images[0]], ["-w", "my-qemu", *images], ["my-qemu", *images, "extra"]):
            run = Run(args=args)
            self.assertEqual((run.code, run.boots), (2, []), args)
            self.assertIn("accept-step14.sh", run.err)
        run = Run(args=["my-qemu", images[0], "gone.mtd"])
        self.assertEqual((run.code, run.boots), (2, []))
        self.assertIn("gone.mtd", run.err)
        run = Run(args=["-c", "gone.pl", "my-qemu", *images])
        self.assertEqual((run.code, run.boots), (2, []))


if __name__ == "__main__":
    unittest.main()
