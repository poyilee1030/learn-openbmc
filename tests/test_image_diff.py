#!/usr/bin/env python3
"""tools/image-diff 的測試：用 mksquashfs 做出小的 image 來比，約十秒。

需要：sudo apt install squashfs-tools
在 repo 根目錄執行：python3 tests/test_image_diff.py
"""
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOOL = ROOT / "tools/image-diff"
KIB = 1024
# 位置照 openbmc 的 image_types_phosphor.bbclass，FLASH_*_OFFSET，單位 KiB
LAYOUT = {"u-boot": 0, "kernel": 512, "rofs": 4864, "rwfs": 28672}
FIT = b"\xd0\x0d\xfe\xed"


class ImageDiff(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: subprocess.run(["rm", "-rf", self.dir], check=True))
        self.a, self.b = self.tree("a"), self.tree("b")
        self.known = self.dir / "known"
        self.known.write_text("")

    def tree(self, name):
        root = self.dir / name
        (root / "etc").mkdir(parents=True)
        (root / "usr/bin").mkdir(parents=True)
        (root / "etc/os-release").write_text("BUILD_ID=1\n")
        (root / "usr/bin/daemon").write_bytes(b"\x7fELF code")
        (root / "usr/bin/daemon").chmod(0o755)
        (root / "usr/bin/sh").symlink_to("daemon")
        (root / "etc/with space").write_text("x")
        return root

    def image(self, root, **parts):
        squash = self.dir / f"{root.name}.squashfs"
        squash.unlink(missing_ok=True)
        subprocess.run(["mksquashfs", root, squash, "-all-root", "-no-progress"], check=True, capture_output=True)
        flash = bytearray(b"\xff" * (32768 * KIB))
        content = {"u-boot": b"boot", "kernel": FIT + b"kernel", "rofs": squash.read_bytes(), "rwfs": b"jffs2", **parts}
        for name, data in content.items():
            start = LAYOUT[name] * KIB
            flash[start:start + len(data)] = data
        path = self.dir / f"{root.name}.mtd"
        path.write_bytes(flash)
        return path

    def diff(self, a=None, b=None, *options):
        done = subprocess.run([TOOL, "-k", self.known, *options, a or self.image(self.a), b or self.image(self.b)],
                              capture_output=True, text=True, timeout=60)
        self.out, self.err = done.stdout, done.stderr
        return done.returncode

    def lines(self, word):
        return [line for line in self.out.splitlines() if line.startswith(word)]

    def test_same(self):
        self.assertEqual(self.diff(), 0, self.err)
        self.assertEqual(self.lines("不同"), [])

    def test_counts_what_it_compared(self):
        # 什麼都沒比到，也會是「沒有不同」。所以要說比了幾個：3 個檔案、1 個連結、4 個目錄
        self.assertEqual(self.diff(), 0, self.err)
        self.assertRegex(self.out, r"檔案系統.*8 個.*8 個相同")

    def test_time_does_not_count(self):
        os.utime(self.b / "etc/os-release", (1, 1))
        self.assertEqual(self.diff(), 0, self.out)

    def test_content(self):
        (self.b / "usr/bin/daemon").write_bytes(b"\x7fELF c0de")
        self.assertEqual(self.diff(), 1)
        self.assertEqual(len(self.lines("不同")), 1)
        self.assertIn("/usr/bin/daemon", self.lines("不同")[0])

    def test_size_is_shown(self):
        (self.b / "usr/bin/daemon").write_bytes(b"\x7fELF longer code")
        self.assertEqual(self.diff(), 1)
        self.assertRegex(self.lines("不同")[0], r"9 .*16 byte")

    def test_mode(self):
        (self.b / "usr/bin/daemon").chmod(0o4755)
        self.assertEqual(self.diff(), 1)
        self.assertIn("rwsr-xr-x", self.lines("不同")[0])

    def test_link(self):
        (self.b / "usr/bin/sh").unlink()
        (self.b / "usr/bin/sh").symlink_to("other!")
        self.assertEqual(self.diff(), 1)
        self.assertIn("other!", self.lines("不同")[0])

    def test_only_on_one_side(self):
        (self.a / "etc/with space").unlink()
        (self.b / "usr/bin/sh").unlink()
        self.assertEqual(self.diff(), 1)
        self.assertIn("/usr/bin/sh", self.lines("只在前者")[0])
        self.assertIn("/etc/with space", self.lines("只在後者")[0])

    def test_kernel_and_boot_loader(self):
        for part, data in (("kernel", FIT + b"other!"), ("u-boot", b"b00t"), ("rwfs", b"other")):
            self.assertEqual(self.diff(b=self.image(self.b, **{part: data})), 1, part)
            self.assertIn(part, self.lines("不同")[0])

    def test_known_difference(self):
        self.known.write_text("# 註解\n/etc/os-release 編譯的時間\nkernel 也有時間\n")
        (self.b / "etc/os-release").write_text("BUILD_ID=2\n")
        self.assertEqual(self.diff(b=self.image(self.b, kernel=FIT + b"other!")), 0, self.out)
        self.assertIn("編譯的時間", self.out)
        self.assertEqual(len(self.lines("已知")), 2)
        self.assertNotIn("沒有用到", self.out)

    def test_known_pattern_covers_only_what_it_says(self):
        self.known.write_text("/etc/* 設定\n")
        (self.b / "etc/os-release").write_text("BUILD_ID=2\n")
        (self.b / "usr/bin/daemon").write_bytes(b"\x7fELF c0de")
        self.assertEqual(self.diff(), 1)
        self.assertIn("/usr/bin/daemon", self.lines("不同")[0])

    def test_known_difference_needs_a_reason(self):
        self.known.write_text("/etc/os-release\n")
        self.assertEqual(self.diff(), 2)
        self.assertIn("/etc/os-release", self.err)

    def test_known_but_the_same(self):
        # 名單上的不一定每次都不同，例如剛好同一秒編的。要說出來，才知道名單可以刪
        self.known.write_text("/etc/os-release 編譯的時間\n")
        self.assertEqual(self.diff(), 0)
        self.assertIn("沒有用到", self.out)

    def test_not_an_image(self):
        junk = self.dir / "junk.mtd"
        for data in (b"", b"\0" * (32768 * KIB), b"<html>404</html>"):
            junk.write_bytes(data)
            self.assertEqual(self.diff(b=junk), 2, data[:10])
            self.assertIn("junk.mtd", self.err)

    def test_download_cut_short(self):
        # 前面都是好的，所以只看開頭看不出來
        image = self.image(self.b)
        image.write_bytes(image.read_bytes()[:-1])
        self.assertEqual(self.diff(b=image), 2)

    def test_missing_file(self):
        self.assertEqual(self.diff(b=self.dir / "nope.mtd"), 2)

    def test_damaged_file_system(self):
        image = self.image(self.b)
        data = bytearray(image.read_bytes())
        start = LAYOUT["rofs"] * KIB
        data[start + 4:start + 4096] = b"\0" * 4092
        image.write_bytes(data)
        self.assertEqual(self.diff(b=image), 2)

    def test_leaves_no_temporary_files(self):
        temp = self.dir / "tmp"
        temp.mkdir()
        os.environ["TMPDIR"] = str(temp)
        self.addCleanup(os.environ.pop, "TMPDIR")
        self.assertEqual(self.diff(), 0, self.err)
        self.assertEqual(list(temp.iterdir()), [])

    def test_no_unsquashfs(self):
        python = shutil.which("python3")
        done = subprocess.run([python, TOOL, self.image(self.a), self.image(self.b)], env={"PATH": "/nowhere"},
                              capture_output=True, text=True)
        self.assertEqual(done.returncode, 2)
        self.assertIn("squashfs-tools", done.stderr)


if __name__ == "__main__":
    unittest.main()
