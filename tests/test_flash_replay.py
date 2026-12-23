#!/usr/bin/env python3
"""tools/flash-replay 的測試，用自己組的紀錄檔，不到一秒，不需要 QEMU。

在 repo 根目錄執行：python3 tests/test_flash_replay.py
格式照 QEMU 的 block/blklogwrites.c 和 Linux 的 drivers/md/dm-log-writes.c。
"""
import shutil
import struct
import subprocess
import tempfile
import unittest
from pathlib import Path

TOOL = Path(__file__).resolve().parent.parent / "tools/flash-replay"
MAGIC = 0x6A736677736872
SECTOR = 512
FLUSH, DISCARD = 1, 4


def superblock(entries, magic=MAGIC, version=1):
    return struct.pack("<QQQI", magic, version, entries, SECTOR).ljust(SECTOR, b"\0")


def entry(sector, data=b"", flags=0, count=None):
    count = len(data) // SECTOR if count is None else count
    return struct.pack("<QQQQ", sector, count, flags, 0).ljust(SECTOR, b"\0") + data


class FlashReplay(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir)
        self.image = self.dir / "image"
        self.image.write_bytes(b"." * SECTOR * 8)
        self.log = self.dir / "log"
        self.out = self.dir / "out"
        self.writes = [entry(1, b"a" * SECTOR), entry(3, b"b" * SECTOR * 2), entry(1, b"c" * SECTOR)]
        # 紀錄開頭寫的筆數不可靠：QEMU 每隔一陣子才更新它，被砍掉時會比實際的少
        self.log.write_bytes(superblock(0) + self.writes[0] + entry(0, flags=FLUSH) + self.writes[1] + self.writes[2])

    def run_tool(self, *args):
        done = subprocess.run([TOOL, *map(str, args)], capture_output=True, text=True)
        self.stdout, self.stderr = done.stdout, done.stderr
        return done.returncode

    def replayed(self, count):
        self.assertEqual(self.run_tool(self.log, self.image, count, self.out), 0, self.stderr)
        data = self.out.read_bytes()
        self.assertEqual(len(data), SECTOR * 8)
        return "".join(chr(data[i]) for i in range(0, len(data), SECTOR))

    def test_counts_writes_only(self):
        # flush 不會改到內容，在它前後斷電沒有差別
        self.assertEqual(self.run_tool(self.log), 0, self.stderr)
        self.assertEqual(self.stdout, "3\n")

    def test_stops_after_the_given_write(self):
        self.assertEqual(self.replayed(0), "........")
        self.assertEqual(self.replayed(1), ".a......")
        self.assertEqual(self.replayed(2), ".a.bb...")
        self.assertEqual(self.replayed(3), ".c.bb...")
        self.assertEqual(self.image.read_bytes(), b"." * SECTOR * 8)

    def test_more_than_there_are(self):
        self.assertEqual(self.run_tool(self.log, self.image, 4, self.out), 2)
        self.assertFalse(self.out.exists())

    def test_last_write_cut_off(self):
        # QEMU 寫紀錄寫到一半被砍掉。後半段是什麼不知道，不能拿來還原
        self.log.write_bytes(self.log.read_bytes()[:-1])
        self.assertEqual(self.run_tool(self.log), 0, self.stderr)
        self.assertEqual(self.stdout, "2\n")

    def test_zeros_after_the_last_write(self):
        self.log.write_bytes(self.log.read_bytes() + b"\0" * SECTOR * 4)
        self.assertEqual(self.run_tool(self.log), 0, self.stderr)
        self.assertEqual(self.stdout, "3\n")

    def test_unknown_kind_of_write(self):
        # 看不懂就停，跳過它的話，還原出來的 flash 是錯的
        self.log.write_bytes(self.log.read_bytes() + entry(1, flags=DISCARD, count=1))
        self.assertEqual(self.run_tool(self.log), 2)

    def test_outside_the_image(self):
        self.log.write_bytes(superblock(1) + entry(8, b"x" * SECTOR))
        self.assertEqual(self.run_tool(self.log, self.image, 1, self.out), 2)

    def test_not_a_log(self):
        for data in (b"", b"x" * SECTOR * 2, superblock(0, magic=1), superblock(0, version=2)):
            self.log.write_bytes(data)
            self.assertEqual(self.run_tool(self.log), 2)
            self.assertNotIn("Traceback", self.stderr)

    def test_usage(self):
        for args in ((), (self.log, self.image), (self.log, self.image, "x", self.out),
                     (self.log, self.image, -1, self.out), (self.dir / "none",)):
            self.assertEqual(self.run_tool(*args), 2, args)
            self.assertNotIn("Traceback", self.stderr)


if __name__ == "__main__":
    unittest.main()
