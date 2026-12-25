#!/usr/bin/env python3
"""tools/crash-trace 的測試：真的編一支會當掉的小程式，真的留下 core，真的用 gdb 看，約半分鐘。不用開 BMC。

core 和執行檔是這台電腦的，不是 ARM 的，讀法一樣。需要 g++、gdb、zstd、binutils。
在 repo 根目錄執行：python3 tests/test_crash_trace.py
"""
import io
import json
import os
import re
import shutil
import subprocess
import tarfile
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOOL = ROOT / "tools/crash-trace"

# 和 Step 16 的一樣：物件刪掉了，callback 還記得它。reader() 那一行就是答案
SOURCE = """\
#include <functional>
#include <memory>
#include <string>
#include "../include/own.hpp"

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
std::size_t event_loop(std::function<std::size_t()>& todo); // in the library
struct Cleanup
{
    [[gnu::noinline]] ~Cleanup()
    {
        later = nullptr;
    }
};
[[gnu::noinline]] void transition()
{
    Cleanup cleanup;
    volatile char room[4096]; // 離得遠一點，後來的函式才不會蓋到
    room[0] = 0;
    throw std::string("stopped by noexcept"); // the gone throw
}
[[gnu::noinline]] void job()
{
    Cleanup cleanup;
    transition();
}
[[gnu::noinline]] void callback() noexcept
{
    Cleanup cleanup;
    job();
}
int main(int argc, char**)
{
    if (argc > 3)
    {
        callback();
    }
    if (argc > 2)
    {
        return read_register(nullptr);
    }
    Config config;
    auto sensor = std::make_unique<Sensor>(config);
    later = [raw = sensor.get()] { return raw->reader() + 1; }; // the caller
    if (argc > 1)
    {
        throw std::string("nobody catches this"); // the throw
    }
    sensor.reset();
    return static_cast<int>(event_loop(later)); // the start
}
"""
# 函式庫也有除錯資訊，和 BMC 的一樣，但它不是「自己的程式」
# 自己的標頭檔也叫 include/，不能和 /usr/include 的一起跳過
HEADER = """\
[[gnu::noinline]] inline int read_register(const volatile int* address)
{
    return *address;
}
"""
LIBRARY = """\
#include <functional>
std::size_t event_loop(std::function<std::size_t()>& todo)
{
    return todo() + 1;
}
"""
line_of = {text: next(n for n, line in enumerate(SOURCE.splitlines(), 1) if f"// {text}" in line)
           for text in ("the crash", "the caller", "the throw", "the start", "the gone throw")}


def run(*args, cwd=None):
    return subprocess.run(args, cwd=cwd, check=True, capture_output=True, text=True)


def build(where, source, out):
    """編成和 bitbake 一樣：除錯資訊拆到旁邊的 .debug，原始碼的路徑改寫成 /usr/src/debug 底下"""
    src = where / "src"
    src.mkdir(parents=True)
    (src / "sensor.cpp").write_text(source)
    (where / "include").mkdir()
    (where / "include/own.hpp").write_text(HEADER)
    program = out / "usr/bin/sensor-daemon"
    debug = program.parent / ".debug/sensor-daemon"
    debug.parent.mkdir(parents=True)
    (out / "usr/src/debug/sensor/1.0").mkdir(parents=True)
    shutil.copytree(src, out / "usr/src/debug/sensor/1.0/src")
    shutil.copytree(where / "include", out / "usr/src/debug/sensor/1.0/include")
    # 同名的檔案，不是要找的那一個
    (out / "usr/src/debug/another/1.0/src").mkdir(parents=True)
    (out / "usr/src/debug/another/1.0/src/sensor.cpp").write_text("wrong file\n" * 100)
    (where / "loop.cpp").write_text(LIBRARY)
    run("g++", "-std=c++20", "-O2", "-g", "-shared", "-fPIC", str(where / "loop.cpp"), "-o", where / "libloop.so")
    run("g++", "-std=c++20", "-O2", "-g", f"-ffile-prefix-map={where}=/usr/src/debug/sensor/1.0", "-Wl,--build-id",
        str(src / "sensor.cpp"), where / "libloop.so", f"-Wl,-rpath,{where}", "-o", program)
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
        for name, args in (("segv", []), ("abort", ["x"]), ("header", ["x", "x"]), ("noexcept", ["x", "x", "x"])):
            core = cls.dir / f"core.{name}"
            # 這台電腦的 core 可能被別的程式收走，所以請 gdb 在當掉的時候寫一份
            run("gdb", "-nx", "-batch", "-ex", "run", "-ex", f"gcore {core}", "--args", program, *args)
            # 在 BMC 上，它就在 /usr/bin。把前面的目錄換成一樣長的斜線，好幾個斜線和一個是同一個意思
            core.write_bytes(core.read_bytes().replace(bytes(cls.root), b"/" * len(bytes(cls.root))))
            cls.cores[name] = core
        # AST2600 的 kernel 不把執行檔的第一頁放進 core，所以裡面沒有 build ID。把每個檔頭都擦掉就一樣了
        cls.bare = cls.dir / "core.bare"
        data = cls.cores["segv"].read_bytes()
        cls.bare.write_bytes(data[:4] + data[4:].replace(b"\x7fELF", bytes(4)))
        shutil.rmtree(cls.dir / "work")  # 函式庫只剩除錯資訊裡的那一份。這台電腦上的不能拿來用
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
        done = subprocess.run([TOOL, *args], capture_output=True, text=True, timeout=120, stdin=subprocess.DEVNULL, start_new_session=True,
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
        self.assertEqual(places[-1], ("src/sensor.cpp", line_of["the start"]), "要走得過函式庫那一層")
        self.assertIn("Sensor::reader", self.ours()[0][2])
        self.assertIn("return config.name.at(0); // the crash", self.out)
        self.assertNotIn("loop", "".join(name for name, *_ in self.ours()), "函式庫的不算")
        self.assertTrue(self.root.is_dir(), "解開的留著，下次就不用等")
        self.assertEqual(self.trace("-d", self.tar, self.cores["segv"]), 0)
        self.assertNotIn("解開", self.err)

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
        self.assertNotIn("位址", self.out, "SIGABRT 沒有想碰哪個位址")
        self.assertEqual(int(self.ours()[0][1]), line_of["the throw"])

    def test_crash_in_a_header_of_the_program(self):
        self.assertEqual(self.trace("-d", self.tar, self.cores["header"]), 0, self.out + self.err)
        self.assertEqual(self.ours()[0][:2], ("include/own.hpp", "3"))
        self.assertIn("return *address;", self.out)

    def test_exception_stopped_by_noexcept(self):
        # 丟出來的那一層已經收掉了，不能讓人以為剩下的那一層就是答案
        self.trace("-d", self.tar, self.cores["noexcept"])
        self.assertIn("noexcept", self.out)
        self.assertIn("terminate called", self.out)
        # 但它的回傳位址常常還留在 stack 上
        left = re.findall(r"^  (\S+):(\d+) +(.*)$", self.out.split("沒被蓋掉的", 1)[1].split("自己的程式", 1)[0], re.M)
        self.assertIn(("src/sensor.cpp", str(line_of["the gone throw"])), [row[:2] for row in left], self.out)
        self.assertEqual(self.trace("-d", self.tar, self.cores["abort"]), 0)
        self.assertNotIn("noexcept", self.out)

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

    def test_another_archive_is_unpacked_again(self):
        self.assertEqual(self.trace("-d", self.tar, self.cores["segv"]), 0)
        (self.root / "usr/bin/sensor-daemon").write_text("old")
        # 換成另一份，就算它比較早編
        os.utime(self.tar, (1, 1))
        self.assertEqual(self.trace("-d", self.tar, self.cores["segv"]), 0, self.err)

    def test_not_a_core(self):
        text = self.tmp / "core.txt"
        text.write_text("hello")
        for path in (text, self.dump(None), self.cores["segv"].with_name("nothing")):
            with self.subTest(path=path.name):
                self.assertEqual(self.trace("-d", self.tar, path), 2)
                self.assertNotIn("Traceback", self.err)

    def bmc(self, *dumps, last="", loose=None, lost=False):
        """假的 BMC：目錄是真的，指令真的由 sh 執行。last 是 journal 記得的最後一個 core，loose 是還沒收進 dump 的，lost 是有當掉但沒有存到 core"""
        (self.tmp / "bin").mkdir()
        store = self.tmp / "dumps"
        store.mkdir()
        (self.tmp / "coredump").mkdir()
        if loose:
            shutil.copy(loose, self.tmp / "coredump" / last)
        for number, dump in enumerate(dumps, 1):
            (store / str(number)).mkdir()
            path = store / str(number) / f"obmcdump_{number}_{1766600000 + number}.tar.xz"
            shutil.move(dump, path)
            os.utime(path, (1766600000 + number,) * 2)
        entry = {"COREDUMP_EXE": "/usr/bin/sensor-daemon"}
        if last:
            entry["COREDUMP_FILENAME"] = f"/var/lib/systemd/coredump/{last}"
        fakes = {"sshpass": f"""#!/bin/sh
[ "$FAKE_PASSWORD" != wrong ] || exit 5
[ "$FAKE_DOWN" != 1 ] || {{ echo "Connection refused" >&2; exit 255; }}
for last; do :; done
case "$FAKE_HALF$last" in 1cat*) [ -e {self.tmp}/half ] || {{ touch {self.tmp}/half; exec head -c 2000 {store}/1/*; }} ;; esac
sh -c "$(echo "$last" | sed 's|/var/lib/phosphor-debug-collector/dumps|{store}|g; s|/var/lib/systemd/coredump/|{self.tmp}/coredump/|g; s|/usr/bin/sensor-daemon|{self.tmp}/on-the-bmc|g')"
""",
                 "systemctl": f"""#!/bin/sh
[ ! -e {self.tmp}/collecting ] || {{ rm {self.tmp}/collecting; echo "systemd-coredump@1-2-3.service loaded active running Process Core Dump"; }}
""",
                 "journalctl": f"""#!/bin/sh
[ ! -e {self.tmp}/collecting ] || exit # 還在收，沒有新的紀錄
case "$*" in *"-t systemd-coredump"*) echo "Cannot store coredump of 9 (sensor-daemon): No space left on device"; exit ;; esac
case "$*" in *MESSAGE_ID=fc2e22bc6ee647b6b90729ab34a250b1*) ;; *) exit 1 ;; esac
[ -z "{last}" ] && [ {lost} = False ] || echo '{json.dumps(entry)}'
"""}
        for name, text in fakes.items():
            (self.tmp / "bin" / name).write_text(text)
            (self.tmp / "bin" / name).chmod(0o755)
        return {"PATH": f"{self.tmp}/bin:{os.environ['PATH']}"}

    def dumps(self):
        """依序：以前當掉的、剛剛當掉的、不是當掉才收的"""
        return (self.dump(self.cores["abort"], "core.sensor-daemon.0.123.44.600.zst").rename(self.tmp / "1"),
                self.dump(self.cores["segv"]).rename(self.tmp / "2"), self.dump(None).rename(self.tmp / "3"))

    def test_takes_the_last_crash_from_the_bmc(self):
        # 最新的那一份 dump 不一定是當掉的，手動收的也在同一個地方。journal 記得最後當掉的是哪一個
        env = self.bmc(*self.dumps(), last="core.sensor-daemon.0.123.45.678.zst")
        self.assertEqual(self.trace("-d", self.tar, **env), 0, self.out + self.err)
        self.assertIn("SIGSEGV", self.out)
        kept = self.tar.parent / "obmcdump_2_1766600002.tar.xz"
        self.assertIn(str(kept), self.out)
        self.assertTrue(kept.exists(), "BMC 關掉就沒有了，要留一份")
        kept.unlink()
        self.assertEqual(list(self.tar.parent.glob("obmcdump_*")), [], "看過不要的不用留")

    def test_core_without_build_id(self):
        # 從 BMC 拿的時候，看 BMC 上的執行檔。手上的 dump 沒有東西可以比，照樣做，但要說清楚
        self.assertEqual(self.trace("-d", self.tar, self.dump(self.bare)), 0, self.out + self.err)
        self.assertIn("core 裡沒有 build ID", self.out)
        self.assertEqual(int(self.ours()[0][1]), line_of["the crash"])
        env = self.bmc(self.dump(self.bare).rename(self.tmp / "1"), last="core.sensor-daemon.0.123.45.678.zst")
        shutil.copy(self.root / "usr/bin/sensor-daemon", self.tmp / "on-the-bmc")
        self.assertEqual(self.trace("-d", self.tar, **env), 0, self.out + self.err)
        self.assertIn("和除錯資訊相同", self.out)
        shutil.copy(self.other / "usr/bin/sensor-daemon", self.tmp / "on-the-bmc")
        self.assertEqual(self.trace("-d", self.tar, **env), 2, self.out)
        self.assertIn("build ID 不同", self.err)
        (self.tar.parent / "obmcdump_1_1766600001.tar.xz").unlink()

    def test_does_not_take_an_older_crash_while_the_bmc_is_still_collecting(self):
        env = self.bmc(self.dumps()[0], last="core.sensor-daemon.0.123.45.678.zst")
        self.assertEqual(self.trace("-d", self.tar, "-w", "1", **env), 2, self.out)
        self.assertIn("core.sensor-daemon.0.123.45.678.zst", self.err)

    def test_keeps_what_an_earlier_run_saved(self):
        # 新的還在收，BMC 上只有舊的那一份。以前留下來的不能跟著刪掉
        env = self.bmc(self.dumps()[0], last="core.sensor-daemon.0.123.45.678.zst")
        kept = self.tar.parent / "obmcdump_1_1766600001.tar.xz"
        kept.write_text("saved by an earlier run")
        self.assertEqual(self.trace("-d", self.tar, "-w", "1", **env), 2, self.out)
        self.assertEqual(kept.read_text(), "saved by an earlier run")
        kept.unlink()
        self.assertEqual(list(self.tar.parent.glob("*.part")), [])

    def test_waits_for_the_core_that_is_being_collected(self):
        env = self.bmc(self.dumps()[1], last="core.sensor-daemon.0.123.45.678.zst")
        (self.tmp / "collecting").touch()
        self.assertEqual(self.trace("-d", self.tar, **env), 0, self.out + self.err)
        (self.tar.parent / "obmcdump_1_1766600001.tar.xz").unlink()

    def test_dump_that_is_still_being_written(self):
        # BMC 正在寫的時候剛好拿到，只有前半。下一次就完整了
        env = self.bmc(self.dumps()[1], last="core.sensor-daemon.0.123.45.678.zst")
        self.assertEqual(self.trace("-d", self.tar, "-w", "20", FAKE_HALF="1", **env), 0, self.out + self.err)
        self.assertTrue((self.tmp / "half").exists())
        (self.tar.parent / "obmcdump_1_1766600001.tar.xz").unlink()

    def test_after_a_reboot_the_journal_is_gone(self):
        self.assertEqual(self.trace("-d", self.tar, **self.bmc(*self.dumps())), 0, self.out + self.err)
        self.assertIn("SIGSEGV", self.out)
        (self.tar.parent / "obmcdump_2_1766600002.tar.xz").unlink()

    def test_core_that_was_not_collected(self):
        # 太大的放不進 dump，BMC 會把它留在原來的地方
        name = "core.sensor-daemon.0.123.45.678.zst"
        packed = self.tmp / "packed"
        run("zstd", "-q", self.cores["segv"], "-o", packed)
        self.assertEqual(self.trace("-d", self.tar, "-w", "1", **self.bmc(last=name, loose=packed)), 0, self.out + self.err)
        self.assertIn("SIGSEGV", self.out)
        (self.tar.parent / name).unlink()

    def test_nothing_ever_crashed(self):
        started = time.monotonic()
        self.assertEqual(self.trace("-d", self.tar, **self.bmc()), 2)
        self.assertIn("沒有", self.err)
        self.assertLess(time.monotonic() - started, 30, "沒有東西好等的")

    def test_bmc_does_not_answer(self):
        self.assertEqual(self.trace("-d", self.tar, "-w", "1", FAKE_DOWN="1", **self.bmc()), 2)
        self.assertIn("Connection refused", self.err)

    def test_wrong_password_is_not_no_crash(self):
        # sshpass 用 5 說密碼不對，一個字都沒有印
        self.assertEqual(self.trace("-d", self.tar, FAKE_PASSWORD="wrong", **self.bmc(*self.dumps())), 2)
        self.assertIn("BMC_PASSWORD", self.err)

    def test_last_crash_left_no_core(self):
        # 最後一次當掉的沒有存到 core，不能拿更早的那一次來充數
        self.assertEqual(self.trace("-d", self.tar, **self.bmc(*self.dumps(), lost=True)), 2, self.out)
        self.assertIn("/usr/bin/sensor-daemon", self.err)
        self.assertIn("No space left on device", self.err)

    def test_missing_gdb(self):
        self.assertEqual(self.trace("-d", self.tar, self.cores["segv"], GDB="no-such-gdb"), 2)
        self.assertIn("gdb-multiarch", self.err)

    def test_gdb_that_fails(self):
        fake = self.tmp / "gdb"
        fake.write_text("#!/bin/sh\necho 'Python scripting is not supported' >&2\nexit 1\n")
        fake.chmod(0o755)
        self.assertEqual(self.trace("-d", self.tar, self.cores["segv"], GDB=str(fake)), 2)
        self.assertIn("Python scripting is not supported", self.err)

    def test_interactive(self):
        # -i 是開一個設定好的 gdb。標準輸入已經關了，它一開就會結束
        self.assertEqual(self.trace("-i", "-d", self.tar, self.cores["segv"]), 0, self.err)
        self.assertIn("SIGSEGV", self.out)
        self.assertNotIn("自己的程式", self.out)

    def test_ctrl_c_belongs_to_gdb(self):
        # 在 gdb 裡按 Ctrl+C 是要它停下手上的事，整組程式都會收到
        fake = self.tmp / "gdb"
        fake.write_text("#!/bin/sh\ntrap 'echo interrupted' INT\nkill -INT 0\nsleep 1\necho still here\n")
        fake.chmod(0o755)
        self.assertEqual(self.trace("-i", "-d", self.tar, self.cores["segv"], GDB=str(fake)), 0, self.err)
        self.assertIn("still here", self.out)

    def test_usage(self):
        for args in ((), (self.cores["segv"],), ("-d", self.tar, "a", "b"), ("-d", self.tmp / "nothing", self.cores["segv"])):
            self.assertEqual(self.trace(*args), 2, args)
            self.assertNotIn("Traceback", self.err)


if __name__ == "__main__":
    unittest.main()
