#!/usr/bin/env python3
"""scripts/cross-build.sh 的測試。用假的 meson，ARM 的編譯器用這台電腦的代替，幾秒跑完。

在 repo 根目錄執行：python3 tests/test_cross_build.py
編出來的能不能在 BMC 上跑，由 scripts/verify-boot.sh 檢查。
"""
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# 假的 meson：setup 留下 cross file 在說的 pkg-config 目錄，compile 真的去連結一支用到 libsystemd 的程式
MESON = r"""#!/bin/bash
echo "$*" >> "$FAKE_DIR/meson.args"
case $1 in
    setup)
        [ "$FAKE_MESON" != setup ] || { echo "Dependency nlohmann_json not found" >&2; exit 1; }
        mkdir -p "$2"; cp "${5}" "$FAKE_DIR/cross.ini"; touch "$2/build.ninja" ;;
    compile)
        [ "$FAKE_MESON" != compile ] || { echo "error: unused variable" >&2; exit 1; }
        dir=$(sed -n "s/^pkg_config_libdir = \['\([^']*\)'.*/\1/p" "$FAKE_DIR/cross.ini")
        flags=$(PKG_CONFIG_LIBDIR=$dir pkg-config --libs libsystemd) || exit 1
        [ -n "$FAKE_MAIN" ] || FAKE_MAIN="int $FAKE_CALL(void); int main(void) { return $FAKE_CALL() != 0; }"
        echo "$FAKE_MAIN" > "$FAKE_DIR/main.c"
        arm-linux-gnueabihf-gcc "$FAKE_DIR/main.c" $flags -o "$3/boot-counter" ;;
esac
"""


class CrossBuild(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir)
        for name in ("bin", "scripts", "boot-counter"):
            (self.dir / name).mkdir()
        (self.dir / "bin/meson").write_text(MESON)
        (self.dir / "bin/meson").chmod(0o755)
        for name in ("gcc", "g++", "ar", "strip"):
            (self.dir / f"bin/arm-linux-gnueabihf-{name}").symlink_to(shutil.which(name))
        shutil.copy(ROOT / "scripts/cross-build.sh", self.dir / "scripts")

    def build(self, *args, call="sd_bus_open_system", **env):
        env = {**os.environ, "PATH": f"{self.dir / 'bin'}:{os.environ['PATH']}", "FAKE_DIR": str(self.dir), "FAKE_CALL": call, **env}
        done = subprocess.run([self.dir / "scripts/cross-build.sh", *args], cwd=self.dir, env=env, text=True,
                              capture_output=True, timeout=60)
        self.out, self.err = done.stdout, done.stderr
        return done.returncode

    def test_builds(self):
        self.assertEqual(self.build(), 0, self.out + self.err)
        self.assertRegex(self.out, r"(?m)^執行檔: build-bmc/boot-counter$")
        said = re.search(r"(?m)^SHA-256: (\w{64})$", self.out)[1]
        self.assertEqual(said, subprocess.run(["sha256sum", self.dir / "build-bmc/boot-counter"], capture_output=True, text=True).stdout.split()[0])

    def test_symbols_have_the_version_the_bmc_knows(self):
        # 連結時只有名稱的空殼，在 BMC 上要找得到真的
        self.build()
        said = subprocess.run(["nm", "-D", self.dir / "build-bmc/boot-counter"], capture_output=True, text=True).stdout
        self.assertRegex(said, r" U sd_bus_open_system@LIBSYSTEMD_\d+")
        said = subprocess.run(["readelf", "-d", self.dir / "build-bmc/boot-counter"], capture_output=True, text=True).stdout
        self.assertIn("[libsystemd.so.0]", said)  # BMC 上沒有 libsystemd.so 這個檔名

    def test_the_one_name_that_is_not_a_function(self):
        # SD_BUS_VTABLE_START 會用到它的位址。少了它就連結不了，大小不對的話，執行時會讀到別的東西
        self.assertEqual(self.build(FAKE_MAIN="extern const unsigned sd_bus_object_vtable_format; "
                                    "const unsigned* p = &sd_bus_object_vtable_format; int main(void) { return *p; }"), 0, self.err)
        said = subprocess.run(["nm", "-DS", self.dir / "build-bmc/lib/libsystemd.so"], capture_output=True, text=True).stdout
        self.assertRegex(said, r" 0*4 R sd_bus_object_vtable_format@@LIBSYSTEMD_243")

    def test_name_that_libsystemd_does_not_have(self):
        self.assertEqual(self.build(call="sd_bus_no_such_thing"), 1)
        self.assertIn("sd_bus_no_such_thing", self.err)

    def test_no_tests_and_static(self):
        # BMC 上沒有 libsdbusplus.so 的這一版，也不需要 GoogleTest
        self.build()
        self.assertRegex((self.dir / "meson.args").read_text(), r"^setup .* -Dtests=disabled .*-Ddefault_library=static")

    def test_second_time_only_compiles(self):
        self.assertEqual(self.build("other"), 0, self.err)
        self.assertEqual(self.build("other"), 0, self.err)
        self.assertEqual([line.split()[0] for line in (self.dir / "meson.args").read_text().splitlines()],
                         ["setup", "compile", "compile"])

    def test_does_not_compile(self):
        self.assertEqual(self.build(FAKE_MESON="compile"), 1)
        self.assertIn("unused variable", self.err)

    def test_the_last_good_one_is_not_taken_for_this_one(self):
        self.build()
        self.assertEqual(self.build(FAKE_MESON="compile"), 1)
        self.assertNotIn("SHA-256", self.out)

    def test_missing_package_is_not_a_failure_of_the_code(self):
        self.assertEqual(self.build(FAKE_MESON="setup"), 2)
        (self.dir / "bin/arm-linux-gnueabihf-g++").unlink()
        self.assertEqual(self.build(), 2)
        self.assertIn("g++-arm-linux-gnueabihf", self.err)

    def test_usage(self):
        for args in (("a", "b"), ("-z",)):
            self.assertEqual(self.build(*args), 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
