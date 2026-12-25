#!/usr/bin/env python3
"""scripts/accept-step16.sh 的測試：驗收會不會放過不該放過的東西。用假的 BMC，約半分鐘跑完。

在 repo 根目錄執行：python3 tests/test_accept_step16.py
"""
import os
import shutil
import subprocess
import tempfile
import unittest
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FILES = ("learn-board.static.mtd", "learn-board-crash.static.mtd", "learn-board-crash.debug.tar.zst")

# 假的 BMC。/var/lib 是真的目錄，驗收腳本的指令真的由 sh 執行。FAKE_BUG 是哪裡不對：
#   nocrash   有 bug 的卻沒有當掉                   exited    結束了，但不是當掉
#   dead      當掉之後沒有再啟動                    counted   當掉之後次數不對
#   sick      有服務失敗                            down      一直連不上
#   line      gdb 指到別的行                        caller    看不到是哪一個 callback
#   unchecked 沒有核對過除錯資訊
#   nolines   gdb 看不出是哪一行                    program   看到的是別的程式的 core
#   stays     core 留在原來的地方
#   nolimit   一直都能再啟動                        stuck     reset-failed 之後還是起不來
#   hostok    管主機狀態的程式沒有當掉              hostline  看不出它是碰到 noexcept 才結束的
#   hostold   看到的還是上一次的 core               hostsignal  它當掉的原因不同
#   again     修好的也當掉                          stale     修好的把舊的次數寫回去
#   nosave    之後可以寫入了，也不補存               other     修好的那次開機，有別的程式當掉
#   hostlog   它的 log 沒有說原因                  hostcheck 沒有核對過它的除錯資訊
#   full      第一次的 core 太大，沒有存到，不算錯。收的時候清單裡還看不到    never     每次都沒有存到
#   hostleft  stack 的殘留裡沒有丟例外的那一行
#   asked     問失敗的服務時斷線了                  wrong     修好的檔案對了，D-Bus 上的次數不對
#   once      再試一次還是不行，就不試了
#   leftover  都做完了，QEMU 卻關不掉               busy      說環境有問題
BOARD = r"""#!/usr/bin/env python3
import os, shutil, subprocess, sys
from pathlib import Path
here, bug, tool = Path(os.environ["FAKE_DIR"]), os.environ.get("FAKE_BUG", ""), Path(sys.argv[0]).name
args = sys.argv[1:]
state = here / "var/lib/boot-counter"
crash = (here / "crashing").exists()
use, callback = os.environ["FAKE_LINES"].split()

def read(name, default="0"):
    return (here / name).read_text() if (here / name).exists() else default
def write(name, value):
    (here / name).write_text(str(value))
def restart(service):
    write(service + ".pid", int(read(service + ".pid")) + 100)

def retry(): # 把沒存成的再存一次。什麼時候再試由指令決定，不看時間：等十五秒的時候一次，之後每次連進來一次
    if read("unsaved") == "1":
        if not (state / "count.tmp").exists() and not (state / "count").exists():
            (state / "count").write_text("1 boot-a\n")
        if not (state / "count.tmp").exists() or bug == "once":
            write("unsaved", 0)

if tool == "sleep":
    if args == ["15"]:
        retry()
    subprocess.run(["/bin/sleep", "0.05"])
elif tool == "sshpass":
    if bug == "down":
        sys.exit(255)
    retry()
    command = " ".join(args[args.index("root@127.0.0.1") + 1:])
    # sh 自己就有 kill，不會用 PATH 裡這一支，會真的去砍這台電腦上的那個編號
    command = command.replace("kill -9", "fake-kill").replace("/var/lib/", f"{here}/var/lib/").replace("/usr/lib/systemd/", f"{here}/usr/lib/systemd/")
    sys.exit(subprocess.run(["sh", "-c", command]).returncode)
elif tool == "fake-kill":
    starts = int(read("starts")) + 1
    write("starts", starts)
    if starts >= 3 and bug != "nolimit":
        write("failed", 1)
    else:
        restart("boot-counter")
elif tool == "busctl":
    if "Reset" in args:
        (state / "count").write_text("0 boot-a\n")
        if (crash and bug != "nocrash") or bug == "again":
            write("boot-counter.crashes", 1)
            write("cores", int(read("cores")) + 1)
            write("collecting", 2 if bug == "full" else 0)
            restart("boot-counter")
        if bug == "stale" and not crash:
            (state / "count").write_text("1 boot-a\n")
    else:
        print("t 7" if bug == ("counted" if crash else "wrong") else "t 0")
elif tool == "journalctl" and "Host@0" in args[-1]:
    if bug != "hostlog":
        print("  what():  sd_bus_call[noreply]: org.freedesktop.systemd1.NoSuchUnit: Unit phosphor-wait-power-off@0.service not found.")
elif tool == "journalctl":
    if read("boot-counter.crashes") != "0":
        print("Started Counts how many times this BMC has booted.")
        print("boot-counter.service: Main process exited, code=" + ("exited, status=1/FAILURE" if bug == "exited" else "dumped, status=11/SEGV"))
elif tool == "coredumpctl":
    for n in range(int(read("cores")) - (read("collecting") != "0")):
        stored = "none" if bug == "never" or (bug == "full" and n == 0) else "missing"
        print(f"Thu 2026-12-24 21:22:0{n} UTC 22{n} 0 0 SIGSEGV {stored} /usr/bin/boot-counter -")
    if bug == "other":
        print("Thu 2026-12-24 21:22:05 UTC 227 0 0 SIGSEGV missing /usr/bin/bmcweb -")
elif tool == "obmcutil":
    if not list((here / "usr/lib/systemd/system").iterdir()) and bug != "hostok":
        write("xyz.openbmc_project.State.Host@0.crashes", 1)
elif tool == "systemctl":
    words = [word for word in args if not word.startswith("-")]
    if "--failed" in args:
        if bug == "sick":
            print("xyz.service loaded failed failed Something")
        sys.exit(255 if bug == "asked" and crash else 0)
    elif words[0] == "list-units":
        if read("collecting") != "0":
            write("collecting", int(read("collecting")) - 1)
            print("systemd-coredump@0-222-0.service loaded active running Process Core Dump")
    elif words[0] == "show":
        service, what = words[1], words[2]
        if what == "ActiveState":
            print("failed" if read("failed") == "1" or (bug == "dead" and crash) else "active")
        elif what == "Result":
            print("start-limit-hit" if read("failed") == "1" else "success")
        elif what == "MainPID":
            print(read(service + ".pid"))
        elif what == "NRestarts":
            print(read(service + ".crashes"))
    elif words[0] == "restart":
        restart("boot-counter")
        write("starts", 1)
        # 存不進去的時候記下來，之後可以寫入了再補存
        if (state / "count.tmp").exists() and bug != "nosave":
            write("unsaved", 1)
    elif words[0] == "reset-failed":
        write("failed", 0)
        write("starts", 0)
    elif words[0] == "start":
        if read("failed") == "1" or (bug == "stuck" and (here / "tried").exists()):
            write("tried", 1)
            write("failed", 1)
            sys.exit(1)
elif tool == "crash-trace":
    print(args, file=sys.stderr)
    if bug == "down":
        sys.exit(2)
    host = read("xyz.openbmc_project.State.Host@0.crashes") != "0" and bug != "hostold"
    if not host and (bug == "never" or (bug == "full" and read("cores") == "1")):
        sys.exit(2)
    if not host and bug == "nolines":
        print("core：images/obmcdump_1_2.tar.xz")
        sys.exit(1)
    name = "/usr/libexec/phosphor-state-manager/phosphor-host-state-manager" if host or bug == "program" else "/usr/bin/boot-counter"
    print(f"core：images/obmcdump_1_2.tar.xz\n程式：{name}，" + ("core 裡沒有 build ID" if bug == ("hostcheck" if host else "unchecked") else "build ID 123456789abc，和除錯資訊相同"))
    print("原因：SIGABRT" if host and bug != "hostsignal" else "原因：SIGSEGV，想碰的位址是 0x4e9")
    print("\ngdb 的 backtrace：\n#0  x () at counter.cpp:1\n")
    if host:
        if bug != "hostline":
            print("例外往外傳的時候碰到 noexcept 才結束的，中間經過的那幾層已經收掉了")
        print("\nstack 上還沒被蓋掉的，可能是當時經過的地方，從裡到外：")
        if bug != "hostleft":
            print("  host_state_manager.cpp:161  phosphor::state::manager::Host::executeTransition(Transition)\n      throw;")
        print("  host_state_manager.cpp:391  phosphor::state::manager::Host::requestedHostTransition(Transition)\n      {")
        sys.exit(1)
    else:
        print("自己的程式，從當掉的地方往回：")
        print("  src/counter.cpp:80  bootcounter::Counter::save\n      if (damaged)")
        print(f"  src/counter.cpp:{use}  bootcounter::Counter::Retry::run\n      counter.save(counter.state);")
        if bug != "caller":
            print(f"  src/counter.cpp:{int(callback) + (bug == 'line')}  bootcounter::Counter::Retry::schedule()::{{lambda()#1}}::operator()() const\n      counter.later(wait, [this] {{ run(); }});")
        print("  src/main.cpp:188  main\n      loop.run(bus);")
else:
    with open(here / "boots", "a") as log:
        print(*args[:args.index("--")], file=log)
    if bug == "busy":
        sys.exit(2)
    for name in ("var", "usr/lib/systemd"):
        shutil.rmtree(here / name, ignore_errors=True)
    for old in (*here.glob("*.crashes"), *here.glob("cores"), *here.glob("unsaved")):
        old.unlink()
    state.mkdir(parents=True)
    (state / "count").write_text("1 boot-a\n")
    (here / "var/lib/systemd/coredump").mkdir(parents=True)
    if bug == "stays":
        (here / "var/lib/systemd/coredump/core.boot-counter.0.zst").touch()
    (here / "usr/lib/systemd/system").mkdir(parents=True)
    (here / "usr/lib/systemd/system/phosphor-wait-power-off@.service").touch()
    (here / "crashing").unlink(missing_ok=True)
    if any("learn-board-crash" in arg for arg in args):
        (here / "crashing").touch()
    failed = subprocess.run(args[args.index("--") + 1:]).returncode
    sys.exit(1 if failed or bug == "leftover" else 0)
"""

BAD = ["等著再存的時候呼叫 Reset", "當掉之後，從外面看", "gdb 指到的檔案和行號", "core 檔案去了哪裡", "連續結束兩次之後", "別人的程式當掉",
       "有 bug 的 image"]
GOOD = ["修好的，同樣的步驟", "再試一次也存不進去，之後又可以了", "修好的，這次開機", "沒有 bug 的 image"]
RED = {
    "nocrash": [BAD[0]],
    "exited": [BAD[0]],
    "dead": [BAD[1], BAD[4]],
    "counted": [BAD[1]],
    "sick": [BAD[1], GOOD[2]],
    "line": [BAD[2]],
    "caller": [BAD[2]],
    "nolines": [BAD[2]],
    "never": [BAD[2], BAD[3]],
    "program": [BAD[2]],
    "unchecked": [BAD[2]],
    "stays": [BAD[3]],
    "nolimit": [BAD[4]],
    "stuck": [BAD[4]],
    "hostok": [BAD[5]],
    "hostline": [BAD[5]],
    "hostold": [BAD[5]],
    "hostsignal": [BAD[5]],
    "hostlog": [BAD[5]],
    "hostleft": [BAD[5]],
    "hostcheck": [BAD[5]],
    "asked": [BAD[1]],
    "wrong": [GOOD[0]],
    "again": [GOOD[0], GOOD[2]],
    "stale": [GOOD[0]],
    "once": [GOOD[1]],
    "nosave": [GOOD[1]],
    "other": [GOOD[2]],
    "leftover": [BAD[6], GOOD[3]],
}


def lines():
    """真的把 patch 套上去，看答案在第幾行"""
    with tempfile.TemporaryDirectory() as folder:
        shutil.copytree(ROOT / "boot-counter/src", f"{folder}/src")
        subprocess.run(["git", "apply", ROOT / "image/learn-board-crash.patch"], cwd=folder, check=True)
        text = Path(folder, "src/counter.cpp").read_text().splitlines()
    return " ".join(str(next(n for n, line in enumerate(text, 1) if part in line))
                    for part in ("counter.save(counter.state);", "[this] { run(); }"))


LINES = lines()


class Run:
    def __init__(self, bug="", *args, files=FILES, without=""):
        with tempfile.TemporaryDirectory() as folder:
            here = Path(folder)
            for name in ("scripts/boot-bmc.sh", "tools/crash-trace",
                         *(f"bin/{tool}" for tool in ("sshpass", "fake-kill", "busctl", "journalctl", "coredumpctl", "obmcutil", "systemctl", "sleep"))):
                path = here / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(BOARD)
                path.chmod(0o755)
            for tool in ("gdb-multiarch", "zstd"):
                (here / "bin" / tool).write_text("#!/bin/sh\n")
                (here / "bin" / tool).chmod(0o755)
            path = os.environ["PATH"]
            if without:  # 這台電腦可能真的有裝，所以另外做一個沒有它的 /usr/bin
                (here / "bin" / without).unlink()
                path = here / "usr-bin"
                path.mkdir()
                for tool in Path("/usr/bin").iterdir():
                    if tool.name != without:
                        (path / tool.name).symlink_to(tool)
            shutil.copy(ROOT / "scripts/accept-step16.sh", here / "scripts")
            shutil.copytree(ROOT / "boot-counter", here / "boot-counter")
            (here / "image").mkdir()
            shutil.copy(ROOT / "image/learn-board-crash.patch", here / "image")
            (here / "images").mkdir()
            (here / "tmp").mkdir()
            for name in files:
                (here / "images" / name).touch()
            done = subprocess.run([here / "scripts/accept-step16.sh", *(args or ("my-qemu", "images"))], text=True,
                                  capture_output=True, timeout=120, cwd=here,
                                  env=dict(os.environ, PATH=f"{here}/bin:{path}", FAKE_BUG=bug, FAKE_DIR=folder, FAKE_LINES=LINES,
                                           TMPDIR=f"{here}/tmp"))
            self.code, self.out, self.err = done.returncode, done.stdout, done.stderr
            self.left = list((here / "tmp").iterdir())
            boots = here / "boots"
            self.boots = boots.read_text().splitlines() if boots.exists() else []
        self.rows = [line for line in self.out.splitlines() if line.endswith(("| ✅ |", "| ❌ |"))]
        self.red = [line.split(" | ")[0][2:] for line in self.rows if line.endswith("| ❌ |")]


class AcceptStep16(unittest.TestCase):
    def test_everything_fine(self):
        run = Run()
        self.assertEqual(run.code, 0, run.out + run.err)
        self.assertEqual([row.split(" | ")[0][2:] for row in run.rows], BAD + GOOD)
        self.assertEqual(run.red, [])
        self.assertEqual(run.left, [], "暫存檔沒有清掉")
        self.assertEqual(run.boots, [f"-M ast2600-evb -q my-qemu images/{name}.static.mtd" for name in ("learn-board-crash", "learn-board")])
        self.assertIn("images/learn-board-crash.debug.tar.zst", run.err)

    def test_every_kind_of_wrong(self):
        # 不能用 thread：一條在寫假的腳本時，另一條剛好開了新的程式，寫到一半的檔案會跟著過去，
        # 接著執行那支腳本，就可能說 Text file busy。GitHub 上碰到過
        with ProcessPoolExecutor(os.cpu_count()) as pool:
            runs = dict(zip(RED, pool.map(Run, RED)))
        for bug, names in RED.items():
            with self.subTest(bug):
                self.assertEqual(runs[bug].red, names, runs[bug].out + runs[bug].err)
                self.assertEqual(runs[bug].code, 1)
                self.assertEqual(len(runs[bug].rows), len(BAD + GOOD))

    def test_core_that_was_too_big(self):
        run = Run("full")
        self.assertEqual((run.code, run.red), (0, []), run.out + run.err)
        self.assertIn("前 1 次的 core 太大", run.out)

    def test_no_connection_is_never_good(self):
        run = Run("down")
        self.assertEqual(run.code, 1)
        self.assertEqual(run.red, [name for name in BAD + GOOD if not name.endswith("的 image")], run.out)

    def test_environment(self):
        self.assertEqual(Run("busy").code, 2)
        for name in FILES:
            run = Run(files=[other for other in FILES if other != name])
            self.assertEqual((run.code, run.boots), (2, []))
            self.assertIn(name, run.err)
        run = Run(without="gdb-multiarch")
        self.assertEqual((run.code, run.boots), (2, []))
        self.assertIn("gdb-multiarch", run.err)

    def test_usage(self):
        for args in (["my-qemu"], ["my-qemu", "images", "x"], []):
            run = Run("", *(args or ["-z"]))
            self.assertEqual((run.code, run.boots), (2, []))
            self.assertIn("accept-step16.sh", run.err)


if __name__ == "__main__":
    unittest.main()
