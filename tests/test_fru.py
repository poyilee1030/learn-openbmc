#!/usr/bin/env python3
"""tools/fru 的測試：產生的 byte 對不對，壞掉的看不看得出來。不需要 BMC，幾秒跑完。

在 repo 根目錄執行：python3 tests/test_fru.py
BMC 讀不讀得懂，由 scripts/accept-step10.sh 驗收。
"""
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOOL = ROOT / "tools/fru"


def checksum(data):
    """規格的算法：這個 byte 加上前面全部，最低的 8 個 bit 要是 0"""
    return bytes([-sum(data) & 0xFF])


# 照 IPMI Platform Management FRU Information Storage Definition 手算的，不是從 tools/fru 印出來的。
# 每個數字都查得到出處，工具算錯時，兩邊才不會一起錯
BOARD = bytes([
    0x01,              # 這一區的格式版本
    4,                 # 這一區有幾個 8 byte：28 個 byte，加上 checksum 是 29，要用 4 個
    25,                # 語言，25 是英文
    0xC0, 0xC6, 0xF0,  # 製造日期，見 test_date
    0xC4, *b"ACME",    # 0xC0 是「8-bit ASCII」，加上長度 4
    0xC5, *b"Board",
    0xC4, *b"SN01",
    0xC3, *b"PN1",
    0xC0,              # FRU file ID，空的
    0xC1,              # 沒有欄位了
])
BOARD = BOARD.ljust(4 * 8 - 1, b"\0")
BOARD += checksum(BOARD)
PRODUCT = bytes([
    0x01, 4, 25,
    0xC4, *b"ACME",
    0xC6, *b"Server",
    0xC3, *b"PN2",
    0xC2, *b"v1",
    0xC4, *b"SN02",
    0xC0, 0xC0,        # asset tag 和 FRU file ID，空的
    0xC1,
]).ljust(4 * 8 - 1, b"\0")
PRODUCT += checksum(PRODUCT)
# 開頭：版本 1，然後是 internal、chassis、board、product、multirecord 各從第幾個 8 byte 開始（0 是沒有），再補一個 0
HEADER = bytes([1, 0, 0, 1, 1 + 4, 0, 0])
HEADER += checksum(HEADER)
GOOD = (HEADER + BOARD + PRODUCT).ljust(256, b"\0")
FIELDS = {
    "BOARD_MANUFACTURE_DATE": "20260101T000000Z", "BOARD_MANUFACTURER": "ACME", "BOARD_PRODUCT_NAME": "Board",
    "BOARD_SERIAL_NUMBER": "SN01", "BOARD_PART_NUMBER": "PN1",
    "PRODUCT_MANUFACTURER": "ACME", "PRODUCT_PRODUCT_NAME": "Server", "PRODUCT_PART_NUMBER": "PN2",
    "PRODUCT_VERSION": "v1", "PRODUCT_SERIAL_NUMBER": "SN02",
}


def fixed(data, start, end):
    """改了 start 到 end 這一區之後，把 checksum 重算成對的：要測的是別的錯誤，不要讓 checksum 先擋下來"""
    return data[:end - 1] + checksum(data[start:end - 1]) + data[end:]


def put(data, at, *values):
    return data[:at] + bytes(values) + data[at + len(values):]


class Fru(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir)
        self.file = self.dir / "fru.bin"

    def tool(self, *args, data=None):
        done = subprocess.run([TOOL, *map(str, args)], input=data, capture_output=True, timeout=30)
        self.out, self.err = done.stdout.decode(), done.stderr.decode()
        return done.returncode

    def make(self, *args):
        self.assertEqual(self.tool("-o", self.file, *args), 0, self.err)
        return self.file.read_bytes()

    def read(self, data):
        """讀一份 FRU，回傳結束碼和它說的欄位"""
        self.file.write_bytes(data)
        code = self.tool(self.file)
        self.fields = dict(line.split(maxsplit=1) for line in self.out.splitlines())
        return code

    def bad(self, data, *words):
        self.assertEqual(self.read(data), 1, self.out)
        for word in words:
            self.assertIn(word, self.err)
        self.assertNotIn("Traceback", self.err)


class Make(Fru):
    def test_same_bytes_as_the_specification(self):
        self.assertEqual(self.make(*(f"{key}={value}" for key, value in FIELDS.items())), GOOD)

    def test_as_big_as_the_eeprom(self):
        # 後面補 0 到滿，才蓋得掉 EEPROM 裡原本比較長的內容
        self.assertEqual(len(self.make()), 256)

    def test_without_arguments_it_is_this_board(self):
        self.make()
        self.assertEqual(self.tool(self.file), 0, self.err)
        self.assertRegex(self.out, r"(?m)^BOARD_PRODUCT_NAME +QEMU Learn Board$")

    def test_always_the_same_bytes(self):
        # 用現在的時間當製造日期的話，每次都不同，BMC 每次都會當成換了一塊板子
        self.assertEqual(self.make(), self.make())

    def test_change_one_field(self):
        before = self.make()
        self.assertEqual(self.read(self.make("BOARD_PRODUCT_NAME=Other")), 0)
        changed = self.fields
        self.assertEqual(self.read(before), 0)
        self.assertEqual({key for key in changed if changed[key] != self.fields.get(key)}, {"BOARD_PRODUCT_NAME"})

    def test_a_field_can_be_left_empty(self):
        self.assertEqual(self.read(self.make("BOARD_SERIAL_NUMBER=")), 0)
        self.assertNotIn("BOARD_SERIAL_NUMBER", self.fields)

    def test_every_length_of_a_field(self):
        # 補 0 補到 8 的倍數，剛好滿的時候要多一格放 checksum。每一種餘數都要走過
        for length in range(2, 64):
            with self.subTest(length=length):
                self.assertEqual(self.read(self.make(f"BOARD_PRODUCT_NAME={'x' * length}")), 0, self.err)
                self.assertEqual(self.fields["BOARD_PRODUCT_NAME"], "x" * length)

    def refused(self, *args, word=""):
        self.assertEqual(self.tool("-o", self.file, *args), 2, self.out)
        self.assertIn(word, self.err)
        self.assertNotIn("Traceback", self.err)
        self.assertFalse(self.file.exists(), "不要留下寫到一半的檔案")

    def test_one_letter_looks_like_the_end(self):
        # 長度 1 的 ASCII 欄位，開頭是 0xC1，和「沒有欄位了」一模一樣。寫進去的話，後面的欄位全部不見
        self.refused("PRODUCT_VERSION=1", word="PRODUCT_VERSION")

    def test_too_long(self):
        self.refused(f"BOARD_PRODUCT_NAME={'x' * 64}", word="63")  # 長度只有 6 個 bit
        self.refused(*(f"{key}={'x' * 60}" for key in FIELDS if "DATE" not in key), word="256")

    def test_only_ascii(self):
        self.refused("BOARD_PRODUCT_NAME=板子", word="ASCII")
        self.refused("BOARD_PRODUCT_NAME=a\tb", word="ASCII")

    def test_spaces_at_the_end_disappear_on_the_bmc(self):
        # fru-device 會拿掉結尾的空白，兩邊就不一樣了
        self.refused("BOARD_PRODUCT_NAME=Board ", word="空白")

    def test_unknown_field(self):
        self.refused("BOARD_NAME=x", word="BOARD_NAME")
        self.refused("Other board", word="Other board")

    def test_date(self):
        # 從 1996-01-01 起算幾分鐘，3 個 byte，低的在前。2026-01-01 是第 15779520 分鐘
        self.assertEqual(int.from_bytes(GOOD[8 + 3:8 + 6], "little"), 15_779_520)
        self.assertEqual(self.make("BOARD_MANUFACTURE_DATE=20260101T000100Z")[8 + 3:8 + 6],
                         (15_779_521).to_bytes(3, "little"))

    def test_date_that_does_not_fit(self):
        # 3 個 byte 到 2027 年 11 月就用完，之後從 0 開始。fru-device 把 2006 年以前的數字當成用完之後的
        for date in ("20271124T201600Z", "20271125T000000Z", "20371123T201500Z", "20060101T000000Z"):
            with self.subTest(date=date):
                self.assertEqual(self.read(self.make(f"BOARD_MANUFACTURE_DATE={date}")), 0, self.err)
                self.assertEqual(self.fields["BOARD_MANUFACTURE_DATE"], date)
        for date in ("20051231T235900Z", "20371124T201600Z", "yesterday", "20260230T000000Z", "20260101T000030Z"):
            with self.subTest(date=date):
                self.file.unlink(missing_ok=True)
                self.refused(f"BOARD_MANUFACTURE_DATE={date}", word="BOARD_MANUFACTURE_DATE")

    def test_cannot_write(self):
        self.assertEqual(self.tool("-o", self.dir / "no/such/fru.bin"), 2)
        self.assertNotIn("Traceback", self.err)


class Read(Fru):
    def test_fields(self):
        self.assertEqual(self.read(GOOD), 0, self.err)
        self.assertEqual(self.fields, FIELDS)

    def test_standard_input(self):
        # 從 BMC 上 cat 回來的，不用先存成檔案
        self.assertEqual(self.tool("-", data=GOOD), 0, self.err)
        self.assertIn("Server", self.out)

    def test_bigger_eeprom(self):
        self.assertEqual(self.read(GOOD + b"\xff" * 768), 0, self.err)

    def test_no_file(self):
        self.assertEqual(self.tool(self.dir / "missing"), 2)
        self.assertNotIn("Traceback", self.err)

    def test_blank(self):
        # 全新的 EEPROM 是 0xFF，QEMU 的是 0
        for blank in (b"\0" * 256, b"\xff" * 256, b""):
            with self.subTest(blank=blank[:1]):
                self.bad(blank, "空的")

    # --- checksum ---

    def test_any_wrong_byte_is_found(self):
        # checksum 就是為了這個：改掉任何一個 byte，都不能還說是好的
        used = 8 + len(BOARD) + len(PRODUCT)
        for at in range(used):
            with self.subTest(at=at):
                self.bad(put(GOOD, at, GOOD[at] ^ 0x10))

    def test_header_checksum(self):
        self.bad(put(GOOD, 7, GOOD[7] ^ 1), "開頭", "checksum")

    def test_area_checksum(self):
        # 說得出是哪一區，和該是多少。欄位照樣列出來，BMC 也會
        end = 8 + len(BOARD)
        self.bad(put(GOOD, end - 1, GOOD[end - 1] ^ 1), "BOARD", "checksum", f"0x{GOOD[end - 1]:02x}")
        self.assertEqual(self.fields, FIELDS)
        self.bad(put(GOOD, end + 5, ord("x")), "PRODUCT", "checksum")

    # --- 長度 ---

    def test_cut_off(self):
        for size in (1, 7, 8, 9, 8 + len(BOARD) - 1, 8 + len(BOARD), 8 + len(BOARD) + 1, 8 + len(BOARD) + len(PRODUCT) - 1):
            with self.subTest(size=size):
                self.bad(GOOD[:size])

    def test_area_length_is_zero(self):
        self.bad(put(GOOD, 9, 0), "BOARD", "長度")

    def test_area_longer_than_the_eeprom(self):
        self.bad(put(GOOD, 8 + len(BOARD) + 1, 0xFF), "PRODUCT", "長度")

    def test_area_runs_into_the_next(self):
        self.bad(put(GOOD, 9, 5), "BOARD", "PRODUCT")

    def test_area_starts_after_the_end(self):
        data = put(GOOD, 4, 0xFF)
        self.bad(fixed(data, 0, 8), "PRODUCT")

    def test_areas_in_the_wrong_order(self):
        # fru-device 遇到順序不對的，整份不要
        header = bytes([1, 0, 0, 1 + 4, 1, 0, 0])
        self.bad((header + checksum(header) + PRODUCT + BOARD).ljust(256, b"\0"), "順序")

    def test_field_longer_than_the_area(self):
        # 第一個欄位的長度改成 63，checksum 是對的
        end = 8 + len(BOARD)
        self.bad(fixed(put(GOOD, 14, 0xFF), 8, end), "BOARD_MANUFACTURER", "長度")

    def test_no_end_mark(self):
        start, end = 8, 8 + len(BOARD)
        at = GOOD.index(0xC1, start)
        self.bad(fixed(put(GOOD, at, 0), start, end), "BOARD", "0xC1")

    def test_end_mark_too_early(self):
        # 一個字的欄位寫進去，就是這個樣子
        start = 8 + len(BOARD)
        at = start + PRODUCT.index(b"\xc2v1")
        self.bad(fixed(put(GOOD, at, 0xC1), start, start + len(PRODUCT)), "PRODUCT_VERSION")

    def test_leftovers_after_the_end_mark(self):
        end = 8 + len(BOARD)
        self.assertEqual(GOOD[end - 2], 0, "這裡本來是補的 0")
        self.bad(fixed(put(GOOD, end - 2, ord("x")), 8, end), "BOARD", "還有東西")

    def test_header_without_anything_to_read(self):
        # 開頭每一個都對，但一區都沒有。說「沒有問題」的話，會以為是 BMC 的錯
        header = bytes([1, 0, 0, 0, 0, 0, 0])
        self.bad((header + checksum(header)).ljust(256, b"\0"), "沒有")

    def test_byte_that_must_be_zero(self):
        self.bad(fixed(put(GOOD, 6, 3), 0, 8), "開頭", "0x03")

    def test_fields_the_vendor_added(self):
        # 規定的欄位後面可以再加自己的。名稱照 fru-device 的 fru_utils.cpp，從 1 開始數
        mark = BOARD.rindex(0xC1)
        board = (BOARD[:mark] + b"\xc2hi" + b"\xc1").ljust(5 * 8 - 1, b"\0")
        board = put(board, 1, 5)
        header = bytes([1, 0, 0, 1, 1 + 5, 0, 0])
        self.assertEqual(self.read(header + checksum(header) + board + checksum(board) + PRODUCT), 0, self.err)
        self.assertEqual(self.fields, {**FIELDS, "BOARD_INFO_AM1": "hi"})

    def test_padding_inside_a_field(self):
        # 有些工具用空白或 0 補滿固定的長度。fru-device 會拿掉，這裡也要，兩邊的名稱才會相同
        for padded in (b"SN1 ", b"SN1\0"):
            with self.subTest(padded=padded):
                data = GOOD.replace(b"SN01", padded)
                self.assertEqual(self.read(fixed(data, 8, 8 + len(BOARD))), 0, self.err)
                self.assertEqual(self.fields["BOARD_SERIAL_NUMBER"], "SN1")

    # --- 看不懂的版本和編碼 ---

    def test_versions(self):
        self.bad(fixed(put(GOOD, 0, 2), 0, 8), "版本")
        self.bad(fixed(put(GOOD, 8, 2), 8, 8 + len(BOARD)), "BOARD", "版本")

    def test_other_languages(self):
        # 不是英文的話，規格說要用 2 個 byte 的 Unicode。fru-device 看不懂，整份不要
        for at, area in ((8, "BOARD"), (8 + len(BOARD), "PRODUCT")):
            with self.subTest(area=area):
                size = len(BOARD) if area == "BOARD" else len(PRODUCT)
                self.bad(fixed(put(GOOD, at + 2, 1), at, at + size), area, "語言")
                self.assertEqual(self.read(fixed(put(GOOD, at + 2, 0), at, at + size)), 0, "0 也是英文")

    def test_areas_that_are_not_read(self):
        # 不看內容，但至少要在檔案裡，也要說沒有看過，不能讓人以為檢查過了
        for index, area in ((1, "INTERNAL"), (5, "MULTIRECORD")):
            with self.subTest(area=area):
                data = GOOD[:8] + bytes(8) + GOOD[8:-8]
                data = put(data, 3, 2, 2 + 4)
                start = 1 if area == "INTERNAL" else 2 + 4 + 4
                self.assertEqual(self.read(fixed(put(data, index, start), 0, 8)), 0, self.err)
                self.assertIn(f"{area} 沒有檢查", self.err)
        self.bad(fixed(put(GOOD, 5, 0xFF), 0, 8), "MULTIRECORD", "2040")

    def test_other_encodings(self):
        # 這支工具只寫 ASCII，但別人的 FRU 會用另外三種。前兩個字和規格第 13 節的例子相同
        cases = {(0x04, 0x12, 0x34, 0xAB, 0xCD): "1234abcd",  # binary
                 (0x44, 0x12, 0x34, 0xAB, 0xCD): "1234 -.X",  # BCD plus。D 以上沒有定義，fru-device 印 X
                 (0x83, 0x29, 0xDC, 0xA6): "IPMI"}            # 6-bit ASCII
        rest = BOARD.index(b"\xc5Board")
        for field, text in cases.items():
            with self.subTest(text=text):
                board = (BOARD[:6] + bytes(field) + BOARD[rest:-1]).ljust(len(BOARD) - 1, b"\0")
                self.assertEqual(self.read(HEADER + board + checksum(board) + PRODUCT), 0, self.err)
                self.assertEqual(self.fields, {**FIELDS, "BOARD_MANUFACTURER": text})


class Usage(Fru):
    def test_usage(self):
        self.file.write_bytes(GOOD)
        for args in ([], ["-x"], [self.file, "extra"], ["-o"]):
            with self.subTest(args=args):
                self.assertEqual(self.tool(*args), 2)


if __name__ == "__main__":
    unittest.main()
