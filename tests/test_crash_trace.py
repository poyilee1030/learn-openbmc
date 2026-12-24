#!/usr/bin/env python3
"""tools/crash-trace 的測試：真的編一支會當掉的小程式，真的留下 core，真的用 gdb 看，約半分鐘。不用開 BMC。

core 和執行檔是這台電腦的，不是 ARM 的，讀法一樣。需要 g++、gdb、zstd、binutils。
在 repo 根目錄執行：python3 tests/test_crash_trace.py
"""
import io
import os
import re
import shutil
import subprocess
import tarfile
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOOL = ROOT / "tools/crash-trace"

# 和 Step 16 的一樣：物件刪掉了，callback 還記得它。reader() 那一行就是答案
SOURCE = """\
#include <functional>
#include <memory>
#include <string>

struct Config
{
    std::string name = "a name that does not fit inside the object";
};
struct Sensor
{
    Config& config;
    [[gnu::noinline]] std::size_t reader()
    {
        return config.name.at(0); // the crash
    }
};
std::function<std::size_t()> later;
int main(int argc, char**)
{
    Config config;
    auto sensor = std::make_unique<Sensor>(config);
    later = [raw = sensor.get()] { return raw->reader() + 1; }; // the caller
    if (argc > 1)
    {
        throw std::string("nobody catches this"); // the throw
    }
    sensor.reset();
    return static_cast<int>(later());
}
"""
line_of = {text: next(n for n, line in enumerate(SOURCE.splitlines(), 1) if f"// {text}" in line)
           for text in ("the crash", "the caller", "the throw")}


def run(*args, cwd=None):
    return subprocess.run(args, cwd=cwd, check=True, capture_output=True, text=True)


def build(where, source, out):
    """編成和 bitbake 一樣：除錯資訊拆到旁邊的 .debug，原始碼的路徑改寫成 /usr/src/debug 底下"""
    src = where / "src"
    src.mkdir(parents=True)
    (src / "sensor.cpp").write_text(source)
    program = out / "usr/bin/sensor-daemon"
    debug = program.parent / ".debug/sensor-daemon"
    debug.parent.mkdir(parents=True)
    (out / "usr/src/debug/sensor/1.0").mkdir(parents=True)
    shutil.copytree(src, out / "usr/src/debug/sensor/1.0/src")
    run("g++", "-std=c++20", "-O2", "-g", f"-ffile-prefix-map={where}=/usr/src/debug/sensor/1.0", "-Wl,--build-id",
        str(src / "sensor.cpp"), "-o", program)
    run("objcopy", "--only-keep-debug", program, debug)
    run("strip", program)
    run("objcopy", f"--add-gnu-debuglink={debug}", program)
    # 用到的函式庫也要在同一個目錄底下，和 BMC 的一樣。沒有它們，gdb 走不過 abort() 那幾層
    for library in re.findall(r"(/\S+) \(0x", run("ldd", program).stdout):
        copy = out / library.lstrip("/")
        copy.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(library, copy)
    return program


class CrashTrace(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = Path(tempfile.mkdtemp())
        cls.addClassCleanup(shutil.rmtree, cls.dir)
        cls.root = cls.dir / "crash.debug"
        program = build(cls.dir / "work", SOURCE, cls.root)
        cls.cores = {}
        for name, args in (("segv", []), ("abort", ["x"])):
            core = cls.dir / f"core.{name}"
            # 這台電腦的 core 可能被別的程式收走，所以請 gdb 在當掉的時候寫一份
            run("gdb", "-nx", "-batch", "-ex", "run", "-ex", f"gcore {core}", "--args", program, *args)
            # 在 BMC 上，它就在 /usr/bin。把前面的目錄換成一樣長的斜線，好幾個斜線和一個是同一個意思
            core.write_bytes(core.read_bytes().replace(bytes(cls.root), b"/" * len(bytes(cls.root))))
            cls.cores[name] = core
        cls.tar = cls.dir / "crash.debug.tar.zst"
        run("tar", "--zstd", "-cf", cls.tar, "-C", cls.root, ".")
        shutil.rmtree(cls.root)
        # 另一次編的：程式只差一行註解，行號就都不對了
        other = cls.dir / "other"
        build(cls.dir / "work2", "// one more line\n" + SOURCE.replace("a name", "A name"), other)
        cls.other = other

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)

    def trace(self, *args, **env):
        done = subprocess.run([TOOL, *args], capture_output=True, text=True, timeout=120, stdin=subprocess.DEVNULL,
                              env=dict(os.environ, **{"GDB": "gdb", "TMPDIR": str(self.tmp), **env}))
        self.out, self.err = done.stdout, done.stderr
        self.assertEqual(list(self.tmp.glob("tmp*")), [], "暫存檔沒有清掉")
        return done.returncode

    def dump(self, core, name="core.sensor-daemon.0.123.45.678.zst"):
        """和 BMC 收的一樣：xz 壓的 tar，裡面一個目錄，core 是 zstd 壓的"""
        path = self.tmp / "obmcdump_1_1766600000.tar.xz"
        with tarfile.open(path, "w:xz") as tar:
            files = {"summary.log": b"ID: 1\n"}
            if core:
                files[name] = subprocess.run(["zstd", "-qc", core], check=True, capture_output=True).stdout
            for file, data in files.items():
                info = tarfile.TarInfo(f"obmcdump_1_1766600000/{file}")
                info.size = len(data)
                tar.addfile(info, io.BytesIO(data))
        return path

    def ours(self):
        """最後那一段：自己的程式裡的每一層"""
        return re.findall(r"^  (\S+):(\d+) +(.*)$", self.out.split("自己的程式", 1)[1], re.M)

    def test_finds_the_line(self):
        self.assertEqual(self.trace("-d", self.tar, self.dump(self.cores["segv"])), 0, self.out + self.err)
        self.assertIn("/usr/bin/sensor-daemon", self.out)
        self.assertIn("SIGSEGV", self.out)
        places = [(name, int(line)) for name, line, _ in self.ours()]
        self.assertEqual(places[0], ("src/sensor.cpp", line_of["the crash"]))
        self.assertIn(("src/sensor.cpp", line_of["the caller"]), places)
        self.assertIn("Sensor::reader", self.ours()[0][2])
        self.assertIn("return config.name.at(0); // the crash", self.out)
        self.assertTrue(self.root.is_dir(), "解開的留著，下次就不用等")

    def test_every_shape_of_core(self):
        packed = self.tmp / "core.x.zst"
        run("zstd", "-q", self.cores["segv"], "-o", packed)
        for core in (self.cores["segv"], packed, self.dump(self.cores["segv"])):
            with self.subTest(core=core.name):
                self.assertEqual(self.trace("-d", self.root if self.root.is_dir() else self.tar, core), 0, self.err)
                self.assertEqual(int(self.ours()[0][1]), line_of["the crash"])

    def test_exception_nobody_caught(self):
        # 沒有人接的例外：最上面是 abort 那些，丟出來的地方在下面
        self.assertEqual(self.trace("-d", self.tar, self.cores["abort"]), 0, self.out + self.err)
        self.assertIn("SIGABRT", self.out)
        self.assertEqual(int(self.ours()[0][1]), line_of["the throw"])

    def test_debug_information_of_another_build(self):
        # 最容易騙到人的：gdb 照樣印得出檔名和行號，只是不對
        self.assertEqual(self.trace("-d", self.other, self.cores["segv"]), 2)
        self.assertIn("build ID", self.err)
        self.assertNotIn("自己的程式", self.out)

    def test_program_is_not_there(self):
        (self.tmp / "empty").mkdir()
        self.assertEqual(self.trace("-d", self.tmp / "empty", self.cores["segv"]), 2)
        self.assertIn("/usr/bin/sensor-daemon", self.err)

    def test_without_debug_information(self):
        # 執行檔對了，但沒有行號
        bare = self.tmp / "bare"
        if not self.root.is_dir():
            run("mkdir", self.root)
            run("tar", "--zstd", "-xf", self.tar, "-C", self.root)
        shutil.copytree(self.root, bare)
        shutil.rmtree(bare / "usr/bin/.debug")
        self.assertEqual(self.trace("-d", bare, self.cores["segv"]), 1, self.out)
        self.assertIn("沒有行號", self.err)

    def test_newer_archive_is_unpacked_again(self):
        self.assertEqual(self.trace("-d", self.tar, self.cores["segv"]), 0)
        (self.root / "usr/bin/sensor-daemon").write_text("old")
        os.utime(self.root, (1, 1))
        self.assertEqual(self.trace("-d", self.tar, self.cores["segv"]), 0, self.err)

    def test_not_a_core(self):
        text = self.tmp / "core.txt"
        text.write_text("hello")
        for path in (text, self.dump(None), self.cores["segv"].with_name("nothing")):
            with self.subTest(path=path.name):
                self.assertEqual(self.trace("-d", self.tar, path), 2)
                self.assertNotIn("Traceback", self.err)

    def bmc(self, *dumps):
        """假的 BMC：dump 的目錄是真的，指令真的由 sh 執行"""
        (self.tmp / "bin").mkdir()
        store = self.tmp / "dumps"
        store.mkdir()
        for number, dump in enumerate(dumps, 1):
            (store / str(number)).mkdir()
            path = store / str(number) / f"obmcdump_{number}_{1766600000 + number}.tar.xz"
            shutil.move(dump, path)
            os.utime(path, (1766600000 + number,) * 2)
        ssh = self.tmp / "bin/sshpass"
        ssh.write_text(f"""#!/bin/sh
[ "$FAKE_DOWN" != 1 ] || {{ echo "Connection refused" >&2; exit 255; }}
for last; do :; done
sh -c "$(echo "$last" | sed 's|/var/lib/phosphor-debug-collector/dumps|{store}|g')"
""")
        ssh.chmod(0o755)
        return {"PATH": f"{self.tmp}/bin:{os.environ['PATH']}"}

    def test_takes_the_newest_core_from_the_bmc(self):
        # 最新的那一份不一定是當掉的。手動收的 dump 裡沒有 core
        older = self.dump(self.cores["abort"])
        older = older.rename(self.tmp / "1")
        newer = self.dump(self.cores["segv"]).rename(self.tmp / "2")
        user = self.dump(None).rename(self.tmp / "3")
        env = self.bmc(older, newer, user)
        self.assertEqual(self.trace("-d", self.tar, **env), 0, self.out + self.err)
        self.assertIn("SIGSEGV", self.out)
        kept = self.tar.parent / "obmcdump_2_1766600002.tar.xz"
        self.assertIn(str(kept), self.out)
        self.assertTrue(kept.exists(), "BMC 關掉就沒有了，要留一份")
        kept.unlink()

    def test_bmc_has_no_core(self):
        self.assertEqual(self.trace("-d", self.tar, "-w", "1", **self.bmc()), 2)
        self.assertIn("沒有", self.err)

    def test_bmc_does_not_answer(self):
        self.assertEqual(self.trace("-d", self.tar, "-w", "1", FAKE_DOWN="1", **self.bmc()), 2)
        self.assertIn("Connection refused", self.err)

    def test_missing_gdb(self):
        self.assertEqual(self.trace("-d", self.tar, self.cores["segv"], GDB="no-such-gdb"), 2)
        self.assertIn("gdb-multiarch", self.err)

    def test_interactive(self):
        # -i 是開一個設定好的 gdb。標準輸入已經關了，它一開就會結束
        self.assertEqual(self.trace("-i", "-d", self.tar, self.cores["segv"]), 0, self.err)
        self.assertIn("SIGSEGV", self.out)
        self.assertNotIn("自己的程式", self.out)

    def test_usage(self):
        for args in ((), (self.cores["segv"],), ("-d", self.tar, "a", "b"), ("-d", self.tmp / "nothing", self.cores["segv"])):
            self.assertEqual(self.trace(*args), 2, args)
            self.assertNotIn("Traceback", self.err)


if __name__ == "__main__":
    unittest.main()
