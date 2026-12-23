#!/usr/bin/env python3
"""threshold-replay 的測試：一次給好幾個門檻，寫法和 entity-manager 的 JSON 一樣。要有 g++，約十秒。

在 repo 根目錄執行：python3 tests/test_threshold_replay.py
只給一個門檻的舊寫法由 scripts/accept-step02.sh 驗收。
"""
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WARNING = "Severity=0,Direction=greater than,Value=80,Hysteresis=2"
CRITICAL = "Severity=1,Direction=greater than,Value=90,Hysteresis=2"


def build(directory, *flags):
    """直接用 g++ 編，不用 meson：只要這一支，不要 GoogleTest。"""
    program = Path(directory) / "threshold-replay"
    subprocess.run(["g++", "-std=c++23", "-Wall", "-Wextra", "-Werror", *flags, "-I", ROOT / "threshold", "-o", program,
                    ROOT / "threshold/modern/threshold.cpp", ROOT / "threshold/examples/replay.cpp"], check=True)
    return program


class Replay(unittest.TestCase):
    FLAGS = ()

    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp()
        cls.addClassCleanup(shutil.rmtree, cls.dir)
        cls.program = build(cls.dir, *cls.FLAGS)

    def replay(self, thresholds, readings):
        done = subprocess.run([self.program, *thresholds], input="".join(f"{r}\n" for r in readings),
                              text=True, capture_output=True, timeout=10,
                              env={**os.environ, "UBSAN_OPTIONS": "halt_on_error=1"})
        self.out, self.err = done.stdout.splitlines(), done.stderr
        return done.returncode

    def test_two_thresholds(self):
        self.assertEqual(self.replay([WARNING, CRITICAL], [79, 95, 87, 70]), 0, self.err)
        self.assertEqual(self.out, ["    79", "    95  WarningAlarmHigh 開始  CriticalAlarmHigh 開始",
                                    "    87  CriticalAlarmHigh 解除", "    70  WarningAlarmHigh 解除", "共 4 個事件"])

    def test_one_threshold_the_old_way(self):
        self.assertEqual(self.replay(["80", "2"], [80, 78, 77]), 0, self.err)
        self.assertEqual(self.out[:3], ["    80  WarningAlarmHigh 開始", "    78", "    77  WarningAlarmHigh 解除"])

    def test_low_side_and_negative_numbers(self):
        # 負數在 entity-manager 裡是另一種型別（int64），一樣要讀得懂
        self.assertEqual(self.replay(["Severity=0,Direction=less than,Value=-5,Hysteresis=0.5"], [0, -5, -4.5, -4]), 0)
        self.assertEqual(self.out[1:4], ["    -5  WarningAlarmLow 開始", "  -4.5", "    -4  WarningAlarmLow 解除"])

    def test_no_hysteresis_means_zero(self):
        self.assertEqual(self.replay(["Severity=0,Direction=greater than,Value=80"], [80, 79.5]), 0)
        self.assertEqual(self.out[1], "  79.5  WarningAlarmHigh 解除")

    def test_number_that_no_integer_can_hold(self):
        self.assertEqual(self.replay(["Severity=0,Direction=greater than,Value=99999999999999999999"], [95]), 0, self.err)
        self.assertEqual(self.replay(["Severity=0,Direction=less than,Value=-99999999999999999999"], [95]), 0, self.err)

    def test_refused_configurations(self):
        # 結束碼 1：設定讀到了，是函式庫不收。和打錯字（2）分開，工具才知道這是「兩邊不同」
        for thresholds in ([WARNING, "Severity=1,Direction=greater than"],                      # 沒有 Value
                           [WARNING, "Severity=7,Direction=greater than,Value=90"],
                           [WARNING, "Severity=1,Direction=above,Value=90"],
                           [WARNING, "Severity=1,Direction=greater than,Value=hot"],
                           [WARNING, "Severity=1,Direction=greater than,Value=90,Hysteresis=-2"],
                           [WARNING, "Severity=0,Direction=greater than,Value=85"]):            # 同一個警告兩次
            with self.subTest(thresholds=thresholds):
                self.assertEqual(self.replay(thresholds, [95]), 1)
                self.assertEqual(self.out, [])
                self.assertIn("不收", self.err)

    def test_usage(self):
        for arguments in ([], ["80"], ["hot", "2"], ["80", "hot"], ["80", "2", "90"], [WARNING, "80"], ["Severity"], ["=0"]):
            with self.subTest(arguments=arguments):
                self.assertEqual(self.replay(arguments, [95]), 2)
        self.assertEqual(self.replay([WARNING], ["hot"]), 2)


class ReplaySanitized(Replay):
    """同樣的測試，開 ASan 和 UBSan 再跑一次。"""
    FLAGS = ("-fsanitize=address,undefined", "-g")


if __name__ == "__main__":
    unittest.main()
