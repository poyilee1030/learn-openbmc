#!/usr/bin/env python3
"""scripts/accept-step01.sh 的測試：驗收會不會放過不該放過的東西。用假的 boot-bmc.sh，幾秒跑完。

在 repo 根目錄執行：python3 tests/test_accept_step01.py
"""
import os
import shutil
import signal
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class AcceptStep01(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir)
        # 驗收腳本會用同一個目錄裡的 boot-bmc.sh，所以把它和假的放在一起
        shutil.copy(ROOT / "scripts/accept-step01.sh", self.dir)
        shutil.copy(ROOT / "tests/fakes/boot-bmc.sh", self.dir)
        self.image = self.dir / "good.mtd"
        self.image.write_bytes(bytes(3 * 2**20))

    def start(self, boot="ok", reason="real", runs=2, **env):
        env = dict(os.environ, **env, FAKE_DIR=str(self.dir), FAKE_BOOT=boot, FAKE_REASON=reason)
        return subprocess.Popen([self.dir / "accept-step01.sh", "-n", str(runs), "no-such-qemu", self.image],
                                env=env, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                start_new_session=True)

    def run_script(self, **kwargs):
        proc = self.start(**kwargs)
        self.out, self.err = proc.communicate(timeout=30)
        return proc.returncode

    def boots(self):
        return (self.dir / "boots").read_text().split()

    def test_all_good(self):
        self.assertEqual(self.run_script(), 0, self.err)
        self.assertEqual(self.boots(), ["good.mtd"] * 2 + ["short.mtd", "blank.mtd", "kernel.mtd"])
        self.assertEqual(self.out.count("✅"), 5)
        self.assertIn("Ready 1.5~1.5", self.out)

    def test_kernel_is_broken_in_the_middle(self):
        # 要落在 kernel 裡面，而且不能是開頭：開頭壞了，U-Boot 連格式都認不出來，就沒有檢查到 hash。
        # Romulus 的 kernel 從 512 KiB 開始，AST2600 的兩塊板子從 1 MiB 開始，兩邊都有好幾 MB
        self.image.write_bytes(b"\xa5" * (3 * 2**20))
        self.assertEqual(self.run_script(), 0, self.err)
        broken = (self.dir / "broken-kernel").read_bytes()
        self.assertEqual(broken.count(0), 2**16)
        self.assertEqual(broken[2 * 2**20:2 * 2**20 + 2**16], bytes(2**16))

    def test_both_qemu_versions_count_as_size_error(self):
        for version in ("8", "11"):
            with self.subTest(qemu=version):
                self.assertEqual(self.run_script(FAKE_QEMU_VERSION=version), 0, self.out)

    def test_broken_image_must_fail_for_the_right_reason(self):
        # 例如磁碟滿了，kernel.mtd 沒複製完：一樣是結束碼 1，但沒有測到想測的東西
        self.assertEqual(self.run_script(reason="other"), 1)
        self.assertEqual(self.out.count("❌"), 3)

    def test_table_is_printed_even_when_no_boot_succeeds(self):
        self.assertEqual(self.run_script(boot="fail"), 1)
        self.assertEqual(self.out.count("❌"), 2)

    def test_ctrl_c_stops_everything(self):
        proc = self.start(boot="slow")
        for _ in range(50):
            if (self.dir / "boots").exists():
                break
            time.sleep(0.1)
        time.sleep(0.2)
        os.killpg(proc.pid, signal.SIGINT)  # Ctrl+C 會送給整組
        proc.communicate(timeout=30)
        self.assertEqual(proc.returncode, 130)
        self.assertEqual(self.boots(), ["good.mtd"], "被中斷之後不該再開下一台")

    def test_cannot_prepare_broken_images(self):
        fakes = self.dir / "bin"
        fakes.mkdir()
        (fakes / "dd").write_text("#!/bin/sh\necho 'No space left on device' >&2; exit 1\n")
        (fakes / "dd").chmod(0o755)
        self.assertEqual(self.run_script(PATH=f"{fakes}:{os.environ['PATH']}"), 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
