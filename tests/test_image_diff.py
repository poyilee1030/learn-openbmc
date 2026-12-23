#!/usr/bin/env python3
"""tools/image-diff 的測試：用 mksquashfs 做出小的 image 來比，約十秒。

需要：sudo apt install squashfs-tools
在 repo 根目錄執行：python3 tests/test_image_diff.py
"""
import lzma
import os
import shutil
import struct
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOOL = ROOT / "tools/image-diff"
KIB = 1024
# 位置照 openbmc 的 image_types_phosphor.bbclass，FLASH_*_OFFSET，單位 KiB
LAYOUT = {"u-boot": 0, "kernel": 512, "rofs": 4864, "rwfs": 28672}


def fit(hash_of=b"", **parts):
    """kernel 那一塊的格式（FIT，用 device tree 的格式裝著好幾個檔案），只放工具會看的部分"""
    parts = {"kernel-1": zimage(b"vmlinux"), "fdt-1": b"dtb", "ramdisk-1": b"cpio",
             **{name.replace("_", "-"): data for name, data in parts.items()}}
    pad = lambda data: data + b"\0" * (-len(data) % 4)
    prop = lambda data, name: struct.pack(">3I", 3, len(data), name) + pad(data)
    tree = struct.pack(">I", 1) + pad(b"\0") + prop(b"when\0", 5) + struct.pack(">I", 1) + pad(b"images\0")
    for name, data in parts.items():
        tree += struct.pack(">I", 1) + pad(name.encode() + b"\0") + prop(b"x\0", 5) + prop(data, 0)
        if name == "fdt-1":
            tree += struct.pack(">I", 1) + pad(b"hash-1\0") + prop(hash_of, 17) + struct.pack(">I", 2)
        tree += struct.pack(">I", 2)
    tree += struct.pack(">3I", 2, 2, 9)
    names = b"data\0description\0value\0"
    return struct.pack(">10I", 0xD00DFEED, 56 + len(tree) + len(names), 56, 56 + len(tree), 40, 17, 16, 0,
                       len(names), len(tree)) + b"\0" * 16 + tree + names


def zimage(kernel, loader=b"decompressor", tail=b"tail"):
    """zImage：前面是解壓縮的程式，後面是壓縮過的 kernel"""
    return loader + b" \xfd7zXZ\0 is the magic" + lzma.compress(kernel) + tail


def elf(text=b"code", build_id=b"\1" * 20, link=b"daemon.debug\0\0\0\0CRC1"):
    """32 位元 little-endian 的 ELF，只有這個工具會看的那幾個 section"""
    parts = [("", b""), (".text", text), (".note.gnu.build-id", b"GNU\0" + build_id), (".gnu_debuglink", link)]
    names = b"\0".join(name.encode() for name, _ in parts) + b"\0.shstrtab\0"
    parts.append((".shstrtab", names))
    body, headers, at = b"", b"", 52
    for name, data in parts:
        headers += struct.pack("<10I", names.index(name.encode() + b"\0"), 3, 0, 0, at, len(data), 0, 0, 1, 0)
        body += data
        at += len(data)
    ident = b"\x7fELF\1\1\1" + b"\0" * 9
    return ident + struct.pack("<HHIIIIIHHHHHH", 3, 40, 1, 0, 0, at, 0, 52, 0, 0, 40, len(parts), len(parts) - 1) \
        + body + headers


class ImageDiff(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: subprocess.run(["sh", "-c", 'chmod -R u+w "$0"; rm -rf "$0"', self.dir], check=True))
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
        content = {"u-boot": b"boot", "kernel": fit(), "rofs": squash.read_bytes(), "rwfs": b"jffs2", **parts}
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
        self.assertRegex(self.lines("不同")[0], r"大小 9 變成 16，")

    def put(self, a, b):
        (self.a / "usr/bin/daemon").write_bytes(a)
        (self.b / "usr/bin/daemon").write_bytes(b)

    def test_only_the_build_id(self):
        # 除錯資訊拿掉後，程式裡還留著它的編號。程式碼相同就不算不同，但要說有幾個
        self.put(elf(), elf(build_id=b"\2" * 20, link=b"daemon.debug\0\0\0\0CRC2"))
        self.assertEqual(self.diff(), 0, self.out)
        self.assertIn("/usr/bin/daemon", self.lines("只差編號")[0])
        self.assertRegex(self.out, r"檔案系統.*8 個.*7 個相同，1 個只差編號")

    def test_build_id_and_code(self):
        self.put(elf(), elf(b"c0de", build_id=b"\2" * 20))
        self.assertEqual(self.diff(), 1)
        self.assertIn("/usr/bin/daemon", self.lines("不同")[0])
        self.assertEqual(self.lines("只差編號"), [])

    def test_build_id_and_mode(self):
        self.put(elf(), elf(build_id=b"\2" * 20))
        (self.b / "usr/bin/daemon").chmod(0o700)
        self.assertEqual(self.diff(), 1)

    def test_same_bytes_in_another_section(self):
        # 不能只看「差的 byte 少」：一樣是 20 個 byte，在程式碼裡就是真的不同
        self.put(elf(b"\1" * 20), elf(b"\2" * 20))
        self.assertEqual(self.diff(), 1)

    def test_strange_elf(self):
        # 看不懂的 ELF 就當成普通檔案比，不能當掉，也不能當成相同
        good = elf()
        for junk in (good[:30], b"\x7fELF", good[:-8], good[:4] + b"\2" + good[5:]):
            self.put(junk, junk[:-1] + b"?")
            self.assertEqual(self.diff(), 1, junk)
            self.assertIn("/usr/bin/daemon", self.lines("不同")[0])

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
        for part, data in (("kernel", fit(fdt_1=b"DTB")), ("u-boot", b"b00t"), ("rwfs", b"other")):
            self.assertEqual(self.diff(b=self.image(self.b, **{part: data})), 1, part)
            self.assertIn(part, self.lines("不同")[0])

    def test_which_part_of_the_kernel(self):
        self.assertEqual(self.diff(b=self.image(self.b, kernel=fit(ramdisk_1=b"CPIo"))), 1)
        self.assertEqual(len(self.lines("不同")), 1)
        self.assertRegex(self.lines("不同")[0], r"kernel/ramdisk-1 .*3 個 byte")

    def test_kernel_is_compared_after_decompressing(self):
        # 壓縮過的東西，裡面差一個 byte，外面就幾乎全都不同，數字看起來會很嚇人
        kernel = bytes(range(256)) * 40
        other = kernel[:5000] + b"!" + kernel[5001:]
        self.assertEqual(self.diff(self.image(self.a, kernel=fit(kernel_1=zimage(kernel))),
                                   self.image(self.b, kernel=fit(kernel_1=zimage(other)))), 1)
        self.assertRegex(self.lines("不同")[0], r"kernel/kernel-1 .*1 個 byte")

    def test_only_the_label_of_the_kernel_block(self):
        # 裡面的檔案都一樣，但包裝不同，也要說
        self.assertEqual(self.diff(b=self.image(self.b, kernel=fit().replace(b"when", b"then"))), 1)
        self.assertIn("kernel/description ", self.lines("不同")[0])

    def test_kernel_and_its_label(self):
        # kernel 和官方的本來就差一點，在名單上。不能因為這樣，就不說包裝也不同
        self.known.write_text("kernel/kernel-1 32 編譯器的選擇不同\n")
        other = fit(kernel_1=zimage(b"vmlinuz")).replace(b"when", b"then")
        self.assertEqual(self.diff(b=self.image(self.b, kernel=other)), 1, self.out)
        self.assertRegex(self.lines("不同")[0], r"kernel/description .*1 個 byte")

    def test_code_around_the_compressed_kernel(self):
        # 解壓縮的程式也會執行。壓縮的內容相同時，不能說「差 0 個 byte」就算在名單上
        self.known.write_text("kernel/kernel-1 32 編譯器的選擇不同\n")
        for part in (zimage(b"vmlinux", loader=b"decompress0r"), zimage(b"vmlinux", tail=b"tale")):
            self.assertEqual(self.diff(b=self.image(self.b, kernel=fit(kernel_1=part))), 1, self.out)
            self.assertIn("kernel/kernel-1/", self.lines("不同")[0])

    def test_checksum_of_a_changed_part(self):
        # 內容不同，檢查碼一定跟著不同，不用說兩次。內容相同檢查碼卻不同，就要說
        with_hash = lambda value, **parts: fit(hash_of=value, **parts)
        self.known.write_text("kernel/fdt-1 3 測試\n")
        self.assertEqual(self.diff(self.image(self.a, kernel=with_hash(b"1")),
                                   self.image(self.b, kernel=with_hash(b"2", fdt_1=b"DTB"))), 0, self.out)
        self.assertEqual(self.diff(self.image(self.a, kernel=with_hash(b"1")),
                                   self.image(self.b, kernel=with_hash(b"2"))), 1)
        self.assertIn("kernel/images/fdt-1/hash-1/value", self.lines("不同")[0])

    def test_kernel_block_that_differs_somewhere_else(self):
        # 排法不同，或尾巴多了東西：說不出是哪裡，還是要說不同
        self.assertEqual(self.diff(b=self.image(self.b, kernel=fit() + b"more")), 1)
        self.assertIn("kernel ", self.lines("不同")[0])

    def test_kernel_with_another_part(self):
        self.assertEqual(self.diff(b=self.image(self.b, kernel=fit(extra=b"x"))), 1)
        self.assertIn("kernel/extra", self.lines("只在後者")[0])
        self.assertEqual(self.diff(self.image(self.a, kernel=fit(extra=b"x")), self.image(self.b)), 1)
        self.assertIn("kernel/extra", self.lines("只在前者")[0])

    def test_known_difference(self):
        self.known.write_text("# 註解\n/etc/os-release 1 編譯的時間\nkernel/fdt-1 3 也有時間\n")
        (self.b / "etc/os-release").write_text("BUILD_ID=2\n")
        self.assertEqual(self.diff(b=self.image(self.b, kernel=fit(fdt_1=b"DTB"))), 0, self.out)
        self.assertIn("編譯的時間", self.out)
        self.assertEqual(len(self.lines("已知")), 2)
        self.assertNotIn("沒有用到", self.out)

    def test_known_difference_has_a_limit(self):
        # 名單說的是「差這麼一點」，不是「這個檔案怎麼變都可以」
        self.known.write_text("/etc/os-release 1 編譯的時間\n")
        for text in ("BUILD_XY=2\n", "BUILD_ID=22\n", "BUILD_ID=1\nMORE\n"):
            (self.b / "etc/os-release").write_text(text)
            self.assertEqual(self.diff(), 1, text)
        self.assertIn("/etc/os-release", self.lines("不同")[0])

    def test_known_difference_without_a_limit(self):
        self.known.write_text("/etc/os-release - 順序不固定\n")
        (self.b / "etc/os-release").write_text("something else, and longer\n")
        self.assertEqual(self.diff(), 0, self.out)

    def test_known_difference_is_only_about_content(self):
        self.known.write_text("/usr/bin/* - 順序不固定\n")
        (self.b / "usr/bin/daemon").chmod(0o4755)
        self.assertEqual(self.diff(), 1)
        (self.b / "usr/bin/daemon").unlink()
        self.assertEqual(self.diff(), 1)
        self.assertIn("/usr/bin/daemon", self.lines("只在前者")[0])

    def test_limit_does_not_count_the_build_id(self):
        self.known.write_text("/usr/bin/daemon 1 暫存器\n")
        self.put(elf(), elf(b"c0de", build_id=b"\2" * 20))
        self.assertEqual(self.diff(), 0, self.out)

    def test_known_pattern_covers_only_what_it_says(self):
        self.known.write_text("/etc/* - 設定\n")
        (self.b / "etc/os-release").write_text("BUILD_ID=2\n")
        (self.b / "usr/bin/daemon").write_bytes(b"\x7fELF c0de")
        self.assertEqual(self.diff(), 1)
        self.assertIn("/usr/bin/daemon", self.lines("不同")[0])

    def test_known_difference_needs_a_reason(self):
        for line in ("/etc/os-release", "/etc/os-release 5", "/etc/os-release -", "/etc/os-release 編譯的時間"):
            self.known.write_text(line + "\n")
            self.assertEqual(self.diff(), 2, line)
            self.assertIn("/etc/os-release", self.err)

    def test_list_in_the_repo(self):
        # 不給 -k 就用 repo 裡的那一份，格式要對，而且相同的 image 還是相同
        self.known = ROOT / "image/known-differences"
        self.assertEqual(self.diff(), 0, self.err)
        done = subprocess.run([TOOL, self.image(self.a), self.image(self.b)], capture_output=True, text=True)
        self.assertEqual((done.returncode, done.stdout), (0, self.out))

    def test_known_but_the_same(self):
        # 名單上的不一定每次都不同，例如剛好同一秒編的。要說出來，才知道名單可以刪
        self.known.write_text("/etc/os-release 1 編譯的時間\n")
        self.assertEqual(self.diff(), 0)
        self.assertIn("沒有用到", self.out)

    def test_not_an_image(self):
        junk = self.dir / "junk.mtd"
        for data in (b"", b"\0" * (32768 * KIB), b"<html>404</html>"):
            junk.write_bytes(data)
            self.assertEqual(self.diff(b=junk), 2, data[:10])
            self.assertIn("junk.mtd", self.err)

    def test_same_junk_on_both_sides(self):
        # 兩邊壞得一樣，也不能說「相同」
        for name in ("kernel", "rofs"):
            images = []
            for root in (self.a, self.b):
                image = self.image(root)
                data = bytearray(image.read_bytes())
                data[LAYOUT[name] * KIB] ^= 1
                image.write_bytes(data)
                images.append(image)
            self.assertEqual(self.diff(*images), 2, name)
            self.assertIn(name, self.err)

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

    def test_extended_attributes(self):
        # 檔案的 capability 記在擴充屬性裡，會影響權限。清單上看不到，所以不能說「相同」
        image = self.image(self.b)
        data = bytearray(image.read_bytes())
        at = LAYOUT["rofs"] * KIB + 56  # superblock 裡，擴充屬性的表在哪裡。沒有的話全是 1
        self.assertEqual(data[at:at + 8], b"\xff" * 8)
        data[at:at + 8] = struct.pack("<Q", 4096)
        image.write_bytes(data)
        self.assertEqual(self.diff(b=image), 2)
        self.assertIn("擴充屬性", self.err)

    def test_leaves_no_temporary_files(self):
        temp = self.dir / "tmp"
        temp.mkdir()
        os.environ["TMPDIR"] = str(temp)
        self.addCleanup(os.environ.pop, "TMPDIR")
        for tree in (self.a, self.b):
            (tree / "etc").chmod(0o555)  # 不能寫的目錄，裡面的東西刪不掉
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
