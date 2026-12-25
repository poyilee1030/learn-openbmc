#!/usr/bin/env python3
"""scripts/build-image.sh 的測試：用一個假的 openbmc repo 和假的 bitbake，約半分鐘跑完，不連網路。

在 repo 根目錄執行：python3 tests/test_build_image.py
"""
import os
import re
import shutil
import signal
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RECIPE = "phosphor-state-manager"

# 假的 setup。和真的一樣要用 source 執行、會 cd 到編譯目錄，也會讀沒設定的變數（ZSH_NAME）
SETUP = """
if [ -z "$ZSH_NAME" ] && { [ "$1" = romulus ] || [ "$1" = evb-ast2600 ]; }; then
    export PATH="$PWD/bin:$PATH"
    mkdir -p "build/$1/conf"
    [ -e "build/$1/conf/bblayers.conf" ] || cp bblayers.sample "build/$1/conf/bblayers.conf"
    cd "build/$1"
fi
"""

# 假的 oe-init-build-env。setup 最後也是交給它，自己的 machine 則直接找它。和真的一樣：範本的目錄由 TEMPLATECONF 給，
# 設定檔已經有了就不動
INIT = """
[ -r "$TEMPLATECONF/bblayers.conf.sample" ] || return 1
[ -d "${1%/*}" ] || { echo "Error: the directory ${1%/*} does not exist?" >&2; return 1; } # 上一層要先在，setup 會先建
mkdir -p "$1/conf"
[ -e "$1/conf/bblayers.conf" ] || sed "s|##OEROOT##|$PWD|g" "$TEMPLATECONF/bblayers.conf.sample" > "$1/conf/bblayers.conf"
[ -e "$1/conf/local.conf" ] || cp "$TEMPLATECONF/local.conf.sample" "$1/conf/local.conf"
export PATH="$PWD/bin:$PATH"
cd "$1"
"""

# 和 meta-romulus 的 bblayers.conf.sample 一樣，一行一個 layer
BBLAYERS = """BBLAYERS ?= " \\
  /x/meta \\
  /x/meta-phosphor \\
  "
"""

# 假的 bitbake。FAKE_BITBAKE：
#   ok       產生 image，內容是這次用到的原始碼    fail    印出 ERROR，結束碼 1
#   userns   和 Ubuntu 24.04 擋下來時說的一樣     nothing 說成功，但沒有 image
#   hang     一直跑，收到 INT 才停
BITBAKE = r"""#!/bin/bash
echo "$*" >> "$FAKE_DIR/bitbake.args"
cp conf/auto.conf conf/bblayers.conf "$FAKE_DIR/"
echo "NOTE: Sstate summary: Wanted 3000 Local 2900 Mirrors 0 Missed 100 Current 0 (96% match, 0% complete)"
echo "NOTE: Running task 41 of 6000 (/x/quilt.bb:do_compile)"
case $FAKE_BITBAKE in
    ok | nothing) ;;
    fail) echo "ERROR: Task (/x/zlib.bb:do_fetch) failed with exit code '1'"; exit 1 ;;
    userns) echo "ERROR: User namespaces are not usable by BitBake, possibly due to AppArmor."; exit 1 ;;
    hang) trap 'echo stopped > "$FAKE_DIR/stopped"; exit 1' INT; echo $$ > "$FAKE_DIR/running"
        while true; do sleep 0.1; done ;;
esac
machine=${PWD##*/}
DTS=arch/arm/boot/dts/aspeed/aspeed-
[ "$machine" = learn-board ] && DTS+=bmc-learn-board.dts || DTS+=ast2600-evb.dts
out=tmp/deploy/images/$machine
mkdir -p $out
inputs=$(cat ../../version workspace/sources/*/main.cpp workspace/sources/*/src/counter.cpp workspace/sources/*/$DTS 2> /dev/null; grep -o '/[^ "]*/meta-learn' conf/bblayers.conf)
# 和真的一樣：材料沒變就什麼都不做，不會去看上次的 image 還在不在
if [ "$FAKE_BITBAKE" = ok ] && [ "$inputs" != "$(cat tmp/stamp 2> /dev/null)" ]; then
    echo "$inputs" > $out/obmc-phosphor-image-$machine.static.mtd
    echo "$inputs" > tmp/stamp
fi
# 附除錯資訊的那一份，有要求才有。真的 bitbake 也是放一個連結，名稱固定
if [ "$FAKE_BITBAKE" = ok ] && grep -q '^IMAGE_GEN_DEBUGFS = "1"$' conf/auto.conf; then
    echo "symbols of $inputs" > $out/real
    [ "$FAKE_SYMBOLS" = none ] || ln -sf real $out/obmc-phosphor-image-$machine-dbg.tar.zst
fi
exit 0
"""

# 假的 devtool：modify 拿出原始碼，reset 收掉。和真的一樣，已經拿出來過就不肯再拿一次
DEVTOOL = r"""#!/bin/bash
echo "$*" >> "$FAKE_DIR/devtool.args"
case $1 in
    modify)
        [ "$2" != -O ] || { all=1; shift; }
        [ ! -e "workspace/sources/$2" ] || exit 1
        [ "$FAKE_MODIFY" != fail ] || exit 1
        # 真的是先放好原始碼，最後才寫 bbappend。停在兩個中間的話，reset 會說沒有這個 recipe
        [ "$FAKE_MODIFY" != half ] || { mkdir -p "workspace/sources/$2"; exit 1; }
        # 它自己會先跑 bitbake，所以被擋下來時也是它先說
        [ "$FAKE_BITBAKE" != userns ] || { echo "ERROR: User namespaces are not usable by BitBake"; exit 1; }
        mkdir -p "workspace/sources/$2" workspace/appends
        touch "workspace/appends/$2_git.bbappend"
        cd "workspace/sources/$2" && git init -q || exit 1
        if [ "$2" = linux-aspeed ]; then
            mkdir -p arch/arm/boot/dts/aspeed
            # 自己的 machine，device tree 是 layer 裡的 patch 加進去的。那個 patch 寫了 :learn-board，
            # 真的 devtool 看到這種，會另開一個分支放它，拿出來的是沒有套的。給 -O 才會照現在的設定全部套好
            [ "${OLDPWD##*/}" != learn-board ] || [ -z "$all" ] ||
                git apply --include='*.dts' "$OLDPWD"/../../meta-learn-openbmc/meta-learn-board/recipes-kernel/linux/linux-aspeed/*.patch || exit 1
            printf '\n&i2c8 {\n\tstatus = "okay";\n\n\tlm75@4d {\n\t\tcompatible = "national,lm75";\n%s' \
                $'\t\treg = <0x4d>;\n\t};\n};\n\n&i2c9 {\n' > arch/arm/boot/dts/aspeed/aspeed-ast2600-evb.dts
        elif [ "$2" = boot-counter ]; then
            cp -r "$FAKE_COUNTER" src
        else
            printf 'one\ntwo\nthree\n' > main.cpp
        fi ;;
    reset)
        # 沒有 -r 的話，原始碼只是搬到 attic，不會刪掉。kernel 的一份有好幾 GB
        name=${*: -1}
        [ -e "workspace/appends/${name}_git.bbappend" ] || exit 1
        [ "$2" = -r ] || { mkdir -p workspace/attic && cp -r "workspace/sources/$name" workspace/attic/; }
        rm -rf "workspace/sources/$name" "workspace/appends/${name}_git.bbappend" ;;
esac
"""

PATCH = """diff --git a/main.cpp b/main.cpp
--- a/main.cpp
+++ b/main.cpp
@@ -1,3 +1,4 @@
 one
+Hello World
 two
 three
"""


def git(where, *args):
    env = dict(os.environ, GIT_CONFIG_GLOBAL="/dev/null")
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=where, env=env,
                          check=True, capture_output=True, text=True).stdout.strip()


class BuildImage(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir)
        repo = self.dir / "repo"
        (repo / "scripts").mkdir(parents=True)
        (repo / "image").mkdir()
        (repo / "meta-learn/conf").mkdir(parents=True)
        (repo / "meta-learn/conf/layer.conf").write_text("")
        shutil.copy(ROOT / "scripts/build-image.sh", repo / "scripts")
        (repo / "image/hello.patch").write_text(PATCH)
        shutil.copytree(ROOT / "meta-learn-board", repo / "meta-learn-board")
        for patch in [*(ROOT / "image").glob("evb-*.patch"), *(ROOT / "image").glob("learn-board-*.patch")]:
            shutil.copy(patch, repo / "image")  # 用真的，順便看套不套得上去
        self.repo = repo
        self.script = repo / "scripts/build-image.sh"
        self.upstream = self.dir / "upstream"
        (self.upstream / "bin").mkdir(parents=True)
        (self.upstream / "setup").write_text(SETUP)
        (self.upstream / "oe-init-build-env").write_text(INIT)
        (self.upstream / "bblayers.sample").write_text(BBLAYERS)
        for name, text in (("bitbake", BITBAKE), ("devtool", DEVTOOL)):
            (self.upstream / "bin" / name).write_text(text)
            (self.upstream / "bin" / name).chmod(0o755)
        (self.upstream / "version").write_text("pinned\n")
        (self.upstream / ".gitignore").write_text("build\n")
        git(self.upstream, "init", "-q")
        git(self.upstream, "add", "-A")
        git(self.upstream, "commit", "-qm", "pinned")
        git(self.upstream, "tag", "-am", "x", "3.2.0-dev")
        self.pin = git(self.upstream, "rev-parse", "HEAD")
        (repo / "image/openbmc.commit").write_text(self.pin + "\n")
        # 上游之後又往前走了，不能編到新的
        (self.upstream / "version").write_text("newer\n")
        git(self.upstream, "commit", "-qam", "newer")
        self.work = self.dir / "work"
        self.env = dict(os.environ, FAKE_DIR=str(self.dir), FAKE_COUNTER=str(ROOT / "boot-counter/src"), FAKE_BITBAKE="ok",
                        OPENBMC_URL=f"file://{self.upstream}")  # 只給路徑的話，git 會不理 --depth
        self.env.pop("ZSH_NAME", None)

    def run_script(self, *args, **env):
        done = subprocess.run([self.script, *args], env=dict(self.env, **env), capture_output=True, text=True,
                              timeout=60)
        self.out, self.err = done.stdout, done.stderr
        return done.returncode

    def log(self, name):
        path = self.dir / name
        return path.read_text() if path.exists() else ""

    def field(self, name):
        return next(line.split(": ", 1)[1] for line in self.out.splitlines() if line.startswith(name + ": "))

    def test_builds_the_pinned_commit(self):
        self.assertEqual(self.run_script(self.work), 0, self.err)
        self.assertEqual((self.work / "romulus.static.mtd").read_text(), "pinned\n")
        self.assertEqual(self.field("commit"), self.pin)
        self.assertEqual(self.log("bitbake.args"), "obmc-phosphor-image\n")
        self.assertEqual(self.log("devtool.args"), "")

    def test_keeps_the_tags_for_the_version_number(self):
        # image 的 VERSION_ID 由 git describe 算，少了 tag 就變成只有 commit 編號
        self.assertEqual(self.run_script(self.work), 0, self.err)
        self.assertTrue(self.field("版本").startswith("3.2.0-dev"), self.out)

    def test_reports_time_cores_and_disk(self):
        self.assertEqual(self.run_script(self.work), 0, self.err)
        self.assertRegex(self.field("CPU"), rf"{os.cpu_count()} 核心")
        self.assertRegex(self.field("時間"), r"^\d+ 分鐘$")
        self.assertRegex(self.field("磁碟"), r"\d+ GB")
        self.assertRegex(self.field("沿用的快取"), r"2900 .*3000")
        self.assertRegex(self.field("SHA-256"), r"^[0-9a-f]{64}$")
        self.assertEqual((self.work / "romulus.txt").read_text(), self.out)

    def test_keeps_downloads_and_cache_outside_the_build_directory(self):
        self.assertEqual(self.run_script(self.work), 0, self.err)
        conf = self.log("auto.conf")
        self.assertIn(f'DL_DIR = "{self.work}/downloads"', conf)
        self.assertIn(f'SSTATE_DIR = "{self.work}/sstate"', conf)
        self.assertIn('INHERIT += "rm_work"', conf)

    def test_relative_directory(self):
        done = subprocess.run([self.script, "work"], cwd=self.dir, env=self.env, capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn(f'DL_DIR = "{self.work}/downloads"', self.log("auto.conf"))

    def test_second_run_needs_no_network(self):
        self.assertEqual(self.run_script(self.work), 0, self.err)
        self.assertEqual(self.run_script(self.work, OPENBMC_URL="/nowhere"), 0, self.err)
        self.assertEqual((self.work / "romulus.static.mtd").read_text(), "pinned\n")

    def test_clone_fails(self):
        self.assertEqual(self.run_script(self.work, OPENBMC_URL="/nowhere"), 2)
        # 下載到一半的不能留著，不然下次會被當成已經有了
        self.assertFalse((self.work / "openbmc").exists())

    def test_other_commit_is_checked_out(self):
        self.assertEqual(self.run_script(self.work), 0, self.err)
        git(self.work / "openbmc", "checkout", "-q", "HEAD~0")
        git(self.work / "openbmc", "commit", "-q", "--allow-empty", "-m", "mine")
        mine = git(self.work / "openbmc", "rev-parse", "HEAD")
        self.assertEqual(self.run_script(self.work), 2)
        self.assertIn(self.pin[:10], self.err)
        self.assertEqual(git(self.work / "openbmc", "rev-parse", "HEAD"), mine)

    def test_local_changes(self):
        self.assertEqual(self.run_script(self.work), 0, self.err)
        (self.work / "openbmc/version").write_text("mine\n")
        self.assertEqual(self.run_script(self.work), 2)
        self.assertEqual((self.work / "openbmc/version").read_text(), "mine\n")

    def test_build_fails(self):
        self.assertEqual(self.run_script(self.work, FAKE_BITBAKE="fail"), 1)
        self.assertIn("zlib.bb:do_fetch", self.err)
        self.assertFalse((self.work / "romulus.static.mtd").exists())

    def test_old_image_does_not_survive_a_failed_build(self):
        self.assertEqual(self.run_script(self.work), 0, self.err)
        self.assertEqual(self.run_script(self.work, FAKE_BITBAKE="fail"), 1)
        self.assertFalse((self.work / "romulus.static.mtd").exists())

    def test_success_without_an_image(self):
        self.assertEqual(self.run_script(self.work, FAKE_BITBAKE="nothing"), 1)

    def test_user_namespaces_are_blocked(self):
        # 是電腦的設定，不是編譯失敗。要說有哪些選擇，不能自己去改
        self.assertEqual(self.run_script(self.work, FAKE_BITBAKE="userns"), 2)
        self.assertIn("AppArmor", self.err)
        self.assertIn("step06.html", self.err)
        self.assertEqual(self.run_script("-H", self.work, FAKE_BITBAKE="userns"), 2)
        self.assertIn("AppArmor", self.err)

    def test_hello(self):
        self.assertEqual(self.run_script("-H", self.work), 0, self.err)
        self.assertEqual((self.work / "romulus-hello.static.mtd").read_text(),
                         "pinned\none\nHello World\ntwo\nthree\n")
        self.assertFalse((self.work / "romulus.static.mtd").exists())

    def test_plain_build_after_hello_is_plain(self):
        self.assertEqual(self.run_script("-H", self.work), 0, self.err)
        self.assertEqual(self.run_script(self.work), 0, self.err)
        self.assertEqual((self.work / "romulus.static.mtd").read_text(), "pinned\n")
        self.assertIn("Hello World", (self.work / "romulus-hello.static.mtd").read_text())

    def test_hello_twice(self):
        self.assertEqual(self.run_script("-H", self.work), 0, self.err)
        self.assertEqual(self.run_script("-H", self.work), 0, self.err)

    def test_hello_cleans_up_after_a_failed_build(self):
        self.assertEqual(self.run_script("-H", self.work, FAKE_BITBAKE="fail"), 1)
        self.assertEqual(self.run_script(self.work), 0, self.err)
        self.assertEqual((self.work / "romulus.static.mtd").read_text(), "pinned\n")

    def test_layer(self):
        self.assertEqual(self.run_script("-L", self.work), 0, self.err)
        self.assertEqual((self.work / "romulus-learn.static.mtd").read_text(), f"pinned\n{self.repo}/meta-learn\n")
        self.assertEqual((self.work / "romulus-learn.txt").read_text(), self.out)
        self.assertFalse((self.work / "romulus.static.mtd").exists())
        self.assertEqual(self.log("devtool.args"), "")

    def test_plain_build_after_the_layer_is_plain(self):
        self.assertEqual(self.run_script("-L", self.work), 0, self.err)
        self.assertEqual(self.run_script(self.work), 0, self.err)
        self.assertEqual((self.work / "romulus.static.mtd").read_text(), "pinned\n")
        # 不只結果要相同，設定檔也要回到原來的樣子
        self.assertEqual(self.log("bblayers.conf"), BBLAYERS)
        self.assertEqual(self.run_script("-H", self.work), 0, self.err)
        self.assertNotIn("meta-learn", (self.work / "romulus-hello.static.mtd").read_text())

    def test_layer_twice(self):
        # 同一個 layer 加兩次，bitbake 會說它重複了
        self.assertEqual(self.run_script("-L", self.work), 0, self.err)
        self.assertEqual(self.run_script("-L", self.work), 0, self.err)
        self.assertEqual(self.log("bblayers.conf").count("/meta-learn"), 1)

    def test_layer_from_a_repo_that_moved(self):
        # 舊的位置還在設定檔裡的話，bitbake 會停在找不到那個 layer
        self.assertEqual(self.run_script("-L", self.work), 0, self.err)
        moved = self.dir / "moved"
        self.repo.rename(moved)
        self.script = moved / "scripts/build-image.sh"
        self.assertEqual(self.run_script("-L", self.work), 0, self.err)
        self.assertEqual((self.work / "romulus-learn.static.mtd").read_text(), f"pinned\n{moved}/meta-learn\n")
        self.assertEqual(self.log("bblayers.conf").count("/meta-learn"), 1)

    def test_layer_added_by_hand(self):
        # bitbake-layers add-layer 會照別的 layer 的樣子加一行
        self.assertEqual(self.run_script(self.work), 0, self.err)
        conf = self.work / "openbmc/build/romulus/conf/bblayers.conf"
        for path in (f"{self.repo}/meta-learn", f"{self.repo}/meta-learn/"):
            conf.write_text(conf.read_text().replace('  "\n', f'  {path} \\\n  "\n'))
            self.assertEqual(self.run_script("-L", self.work), 0, self.err)
            self.assertEqual(self.log("bblayers.conf").count("/meta-learn"), 1)
            self.assertEqual(self.run_script(self.work), 0, self.err)
            self.assertEqual(self.log("bblayers.conf"), BBLAYERS)

    def test_other_layers_stay(self):
        self.assertEqual(self.run_script(self.work), 0, self.err)
        conf = self.work / "openbmc/build/romulus/conf/bblayers.conf"
        conf.write_text(conf.read_text().replace('  "\n', '  /mine/meta-learning \\\n  "\n'))
        for args in (("-L",), ()):
            self.assertEqual(self.run_script(*args, self.work), 0, self.err)
            self.assertIn("  /mine/meta-learning \\\n", self.log("bblayers.conf"))

    def key(self):
        return re.search(r'^SIGNING_KEY = "(.*)"$', self.log("auto.conf"), re.M)[1]

    def test_evb(self):
        self.assertEqual(self.run_script("-E", self.work), 0, self.err)
        self.assertEqual((self.work / "evb-learn.static.mtd").read_text(), f"pinned\n{self.repo}/meta-learn\n")
        self.assertEqual((self.work / "evb-learn.txt").read_text(), self.out)
        self.assertFalse((self.work / "romulus.static.mtd").exists())
        # 沒有這兩行的話，image 裡是舊的 phosphor-hwmon 和 phosphor-inventory-manager，看不懂 JSON
        conf = self.log("auto.conf")
        self.assertIn('VIRTUAL-RUNTIME_obmc-sensors-hwmon = "dbus-sensors"', conf)
        self.assertIn('VIRTUAL-RUNTIME_obmc-inventory-manager = "entity-manager"', conf)

    def test_evb_signing_key(self):
        # 私鑰只有自己讀得到，下次用同一把
        self.assertEqual(self.run_script("-E", self.work), 0, self.err)
        first = Path(self.key())
        self.assertIn("PRIVATE KEY", first.read_text())
        self.assertEqual(first.stat().st_mode & 0o777, 0o600)
        self.assertEqual(first.parent.stat().st_mode & 0o777, 0o700)
        self.assertEqual(self.run_script("-E", self.work), 0, self.err)
        self.assertEqual(self.key(), str(first))
        self.assertEqual(list(first.parent.iterdir()), [first])
        # bitbake 用檔名分辨是不是同一把。快取搬到別台、那裡另外產生一把時，名稱要不同，
        # 不然會拿到舊的公鑰，和簽出來的對不起來
        other = self.dir / "other"
        self.assertEqual(self.run_script("-E", other), 0, self.err)
        self.assertNotEqual(Path(self.key()).name, first.name)

    def test_evb_without_openssl(self):
        bin_dir = self.dir / "bin"
        bin_dir.mkdir()
        (bin_dir / "openssl").write_text('#!/bin/bash\necho "-----BEGIN" > "$3"\nexit 1\n')  # 寫到一半
        (bin_dir / "openssl").chmod(0o755)
        self.assertEqual(self.run_script("-E", self.work, PATH=f"{bin_dir}:{os.environ['PATH']}"), 2)
        self.assertIn("openssl", self.err)
        self.assertEqual(self.log("bitbake.args"), "")
        # 產生到一半的不能留下來，不然下次會被當成好的
        self.assertEqual(self.run_script("-E", self.work), 0, self.err)
        self.assertIn("PRIVATE KEY", Path(self.key()).read_text())

    def test_evb_and_romulus_do_not_mix(self):
        self.assertEqual(self.run_script("-E", self.work), 0, self.err)
        self.assertEqual(self.run_script(self.work), 0, self.err)
        self.assertEqual((self.work / "romulus.static.mtd").read_text(), "pinned\n")
        for word in ("SIGNING_KEY", "VIRTUAL-RUNTIME"):
            self.assertNotIn(word, self.log("auto.conf"))
        self.assertTrue((self.work / "evb-learn.static.mtd").exists())

    def test_device_tree(self):
        # 兩個 patch 各編一次。內容要是改過的 device tree，meta-learn 和簽章也都要在
        for name, there in (("no-lm75", None), ("tmp105", 'compatible = "ti,tmp105";')):
            with self.subTest(name=name):
                self.assertEqual(self.run_script("-D", name, self.work), 0, self.err)
                image = (self.work / f"evb-{name}.static.mtd").read_text()
                self.assertIn('&i2c8 {\n\tstatus = "okay";\n', image)
                self.assertNotIn("national,lm75", image)
                self.assertEqual("reg = <0x4d>;" in image, there is not None)
                self.assertIn(there or "&i2c9", image)
                self.assertIn(f"{self.repo}/meta-learn", image)
                self.assertEqual((self.work / f"evb-{name}.txt").read_text(), self.out)
                self.assertIn("SIGNING_KEY", self.log("auto.conf"))
        self.assertEqual(self.log("devtool.args").splitlines(),
                         ["modify -O linux-aspeed", "reset -r linux-aspeed"] * 2)
        self.assertFalse((self.work / "openbmc/build/evb-ast2600/workspace/attic").exists())

    def test_device_tree_does_not_stay(self):
        # 編完要收掉。留著的話，下一次編 evb-learn 也會是改過的
        self.assertEqual(self.run_script("-D", "no-lm75", self.work), 0, self.err)
        self.assertEqual(self.run_script("-E", self.work), 0, self.err)
        self.assertEqual((self.work / "evb-learn.static.mtd").read_text(), f"pinned\n{self.repo}/meta-learn\n")
        self.assertTrue((self.work / "evb-no-lm75.static.mtd").exists())
        self.assertEqual(self.run_script("-D", "tmp105", self.work, FAKE_BITBAKE="fail"), 1)
        self.assertIn("reset -r linux-aspeed", self.log("devtool.args").splitlines()[-1])
        self.assertEqual(self.run_script("-E", self.work), 0, self.err)

    def test_device_tree_that_is_not_there(self):
        # 名稱打錯時，要說有哪些可以選，而且什麼都還沒開始做
        for name in ("lm75", "", "../hello", "learn"):
            with self.subTest(name=name):
                self.assertEqual(self.run_script("-D", name, self.work), 2)
                self.assertIn("no-lm75", self.err)
                self.assertIn("tmp105", self.err)
                self.assertFalse(self.work.exists())

    def test_device_tree_patch_does_not_apply(self):
        patch = self.repo / "image/evb-no-lm75.patch"
        patch.write_text(patch.read_text().replace("national,lm75", "national,lm76"))
        self.assertEqual(self.run_script("-D", "no-lm75", self.work), 1)
        self.assertIn("evb-no-lm75.patch", self.err)
        self.assertEqual(self.log("bitbake.args"), "")

    def layers(self):
        """這次編譯的設定檔裡，自己的 layer 真的在哪裡"""
        return [str(Path(path).resolve()) for path in re.findall(r"\S*/meta-learn\S*", self.log("bblayers.conf"))]

    def test_board(self):
        # 自己的 machine：設定檔從自己的範本來，兩個 layer 都要在，也要用自己的私鑰簽
        for _ in range(2):  # 第二次時連結已經在了。它不能被當成「有改過的檔案」
            self.assertEqual(self.run_script("-B", self.work), 0, self.err)
            self.assertTrue((self.work / "learn-board.static.mtd").read_text().startswith("pinned\n"))
            self.assertEqual((self.work / "learn-board.txt").read_text(), self.out)
            self.assertEqual(self.layers(), [f"{self.repo}/meta-learn", f"{self.repo}/meta-learn-board"])
            self.assertIn("PRIVATE KEY", Path(self.key()).read_text())
        self.assertIn('MACHINE ??= "learn-board"',
                      (self.work / "openbmc/build/learn-board/conf/local.conf").read_text())
        self.assertEqual(self.log("devtool.args"), "")

    def test_board_from_a_repo_that_moved(self):
        self.assertEqual(self.run_script("-B", self.work), 0, self.err)
        moved = self.dir / "moved"
        self.repo.rename(moved)
        self.script = moved / "scripts/build-image.sh"
        self.assertEqual(self.run_script("-B", self.work), 0, self.err)
        self.assertEqual(self.layers(), [f"{moved}/meta-learn", f"{moved}/meta-learn-board"])

    def test_board_when_the_template_got_a_new_layer(self):
        # 編譯目錄只在第一次抄範本。之後範本多了一個 layer，編得過，卻沒有它
        self.assertEqual(self.run_script("-B", self.work), 0, self.err)
        sample = self.repo / "meta-learn-board/conf/templates/default/bblayers.conf.sample"
        sample.write_text(sample.read_text().replace("  ##OEROOT##/meta-aspeed", "  ##OEROOT##/meta-new \\\n  ##OEROOT##/meta-aspeed"))
        self.assertEqual(self.run_script("-B", self.work), 2)
        self.assertIn("meta-new", self.err)
        (self.work / "openbmc/build/learn-board/conf/bblayers.conf").unlink()  # 照它說的做就好了
        self.assertEqual(self.run_script("-B", self.work), 0, self.err)

    def test_board_does_not_touch_the_others(self):
        self.assertEqual(self.run_script("-B", self.work), 0, self.err)
        first = self.key()
        self.assertEqual(self.run_script("-E", self.work), 0, self.err)
        self.assertEqual((self.work / "evb-learn.static.mtd").read_text(), f"pinned\n{self.repo}/meta-learn\n")
        self.assertEqual(self.key(), first)  # 兩個 machine 用同一把
        self.assertEqual(self.run_script(self.work), 0, self.err)
        self.assertEqual((self.work / "romulus.static.mtd").read_text(), "pinned\n")

    def test_board_when_the_repo_was_cloned_there(self):
        # 照 meta-learn-board/README.md 自己放了一份：不能在它裡面放連結，也不能當成沒看到
        self.assertEqual(self.run_script(self.work), 0, self.err)
        mine = self.work / "openbmc/meta-learn-openbmc"
        mine.mkdir()
        (mine / "mine").touch()
        (self.work / "openbmc/.git/info/exclude").write_text("/meta-learn-openbmc\n")
        self.assertEqual(self.run_script("-B", self.work), 2)
        self.assertIn("meta-learn-openbmc", self.err)
        self.assertEqual([path.name for path in mine.iterdir()], ["mine"])

    def test_board_device_tree(self):
        # 改的要是自己的 device tree，不是 EVB 的
        for name, there in (("lm75", '"national,lm75"'), ("tmp105", '"ti,tmp105"'), ("no-lm75", None)):
            with self.subTest(name=name):
                self.assertEqual(self.run_script("-B", "-D", name, self.work), 0, self.err)
                image = (self.work / f"learn-board-{name}.static.mtd").read_text()
                self.assertIn("Learn Board BMC", image)
                self.assertNotIn("poyilee1030,learn-lm75", image)
                self.assertEqual("reg = <0x4d>;" in image, there is not None)
                self.assertIn(there or "&i2c8", image)
        self.assertEqual(self.log("devtool.args").splitlines(),
                         ["modify -O linux-aspeed", "reset -r linux-aspeed"] * 3)

    def test_board_device_tree_that_is_not_there(self):
        # 兩塊板子可以選的不一樣，要說對的那一份
        self.assertEqual(self.run_script("-B", "-D", "learn-lm75", self.work), 2)
        self.assertIn("可以選的有：crash lm75 no-lm75 tmp105\n", self.err)
        self.assertEqual(self.run_script("-D", "lm75", self.work), 2)
        self.assertIn("可以選的有：learn-lm75 no-lm75 tmp105\n", self.err)

    def test_board_with_the_crash(self):
        # 改的是開機計數器，不是 kernel。編完一樣要收掉
        self.assertEqual(self.run_script("-B", "-D", "crash", self.work), 0, self.err)
        image = (self.work / "learn-board-crash.static.mtd").read_text()
        self.assertIn("[this] { run(); }", image)
        self.assertNotIn("weak_from_this", image)
        self.assertEqual(self.log("devtool.args").splitlines(), ["modify -O boot-counter", "reset -r boot-counter"])
        self.assertEqual(self.run_script("-B", self.work), 0, self.err)
        self.assertNotIn("run();", (self.work / "learn-board.static.mtd").read_text())
        self.assertEqual(self.run_script("-D", "crash", self.work), 2)  # 只有自己的板子有

    def test_debug_information(self):
        # 執行檔和除錯資訊要是同一次編的。-g 可以和別的一起用，放哪裡都可以
        for args, name in ((["-g", "-B"], "learn-board"), (["-B", "-g", "-D", "crash"], "learn-board-crash"), (["-g"], "romulus")):
            with self.subTest(name=name):
                self.assertEqual(self.run_script(*args, self.work), 0, self.err)
                image = (self.work / f"{name}.static.mtd").read_text()
                symbols = self.work / f"{name}.debug.tar.zst"
                self.assertEqual(symbols.read_text(), f"symbols of {image}")
                self.assertFalse(symbols.is_symlink())
                self.assertIn(str(symbols), self.field("除錯資訊"))
                self.assertIn('IMAGE_CLASSES += "image-combined-dbg"', self.log("auto.conf"))

    def test_image_without_its_debug_information_is_not_kept(self):
        self.assertEqual(self.run_script("-g", "-B", self.work, FAKE_SYMBOLS="none"), 1)
        self.assertIn("除錯資訊", self.err)
        self.assertEqual([path.name for path in self.work.glob("learn-board.*") if path.suffix != ".log"], [])

    def test_debug_information_of_an_older_image_does_not_stay(self):
        # 留著的話，gdb 會拿舊的行號來對新的執行檔
        self.assertEqual(self.run_script("-g", "-B", self.work), 0, self.err)
        self.assertEqual(self.run_script("-B", self.work), 0, self.err)
        self.assertFalse((self.work / "learn-board.debug.tar.zst").exists())
        self.assertNotIn("DEBUGFS", self.log("auto.conf"))
        self.assertNotIn("除錯資訊", self.out)

    def test_devtool_fails(self):
        self.assertEqual(self.run_script("-H", self.work, FAKE_MODIFY="fail"), 1)
        self.assertIn("devtool modify", self.err)
        self.assertEqual(self.log("bitbake.args"), "")

    def test_devtool_stops_halfway(self):
        # 原始碼放好了，bbappend 還沒寫。留著的話，下一次 devtool modify 會說已經有了，之後每次都失敗
        for args in (("-H",), ("-D", "no-lm75")):
            with self.subTest(args=args):
                self.assertEqual(self.run_script(*args, self.work, FAKE_MODIFY="half"), 1)
                self.assertEqual(self.run_script(*args, self.work), 0, self.err)

    def test_your_own_source_is_not_deleted(self):
        # 只有原始碼、沒有 bbappend：不是這支腳本放的，不能刪，也不能等 devtool 說看不懂的話
        self.assertEqual(self.run_script("-E", self.work), 0, self.err)
        mine = self.work / "openbmc/build/evb-ast2600/workspace/sources/linux-aspeed/mine"
        mine.parent.mkdir(parents=True)
        mine.touch()
        self.assertEqual(self.run_script("-D", "no-lm75", self.work), 2)
        self.assertIn("sources/linux-aspeed", self.err)
        self.assertTrue(mine.exists())
        self.assertEqual(self.run_script("-E", self.work), 0, self.err)

    def test_patch_does_not_apply(self):
        (self.repo / "image/hello.patch").write_text(PATCH.replace(" two", " 2"))
        self.assertEqual(self.run_script("-H", self.work), 1)
        self.assertEqual(self.log("bitbake.args"), "")

    def test_your_own_devtool_work_is_not_touched(self):
        # 還有自己改到一半的 recipe 時，編出來的就不是官方的原始碼，也不能替人收掉
        self.assertEqual(self.run_script(self.work), 0, self.err)
        workspace = self.work / "openbmc/build/romulus/workspace"
        for args in ((), ("-H",), ("-L",)):
            (workspace / "appends").mkdir(parents=True, exist_ok=True)
            (workspace / "appends/bmcweb_git.bbappend").write_text("mine")
            (workspace / "sources/bmcweb").mkdir(parents=True, exist_ok=True)
            self.assertEqual(self.run_script(*args, self.work), 2)
            self.assertIn("bmcweb", self.err)
            self.assertTrue((workspace / "appends/bmcweb_git.bbappend").exists())
        self.assertNotIn("reset", self.log("devtool.args"))

    def test_your_own_devtool_work_on_the_evb(self):
        # 每個 machine 有自己的編譯目錄，要看對那一個
        self.assertEqual(self.run_script("-E", self.work), 0, self.err)
        appends = self.work / "openbmc/build/evb-ast2600/workspace/appends"
        appends.mkdir(parents=True)
        (appends / "bmcweb_git.bbappend").write_text("mine")
        self.assertEqual(self.run_script("-E", self.work), 2)
        self.assertIn("bmcweb", self.err)
        self.assertEqual(self.run_script(self.work), 0, self.err)

    def interrupt(self, which, *args):
        process = subprocess.Popen([self.script, *args, self.work], env=dict(self.env, FAKE_BITBAKE="hang"),
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.addCleanup(process.kill)
        for _ in range(200):
            if self.log("running"):
                break
            time.sleep(0.05)
        process.send_signal(which)
        process.communicate(timeout=15)
        self.assertEqual(self.log("stopped"), "stopped\n")
        with self.assertRaises(ProcessLookupError):
            os.kill(int(self.log("running")), 0)
        return process.returncode

    def test_ctrl_c_stops_bitbake(self):
        self.assertEqual(self.interrupt(signal.SIGINT), 130)

    def test_terminate_stops_bitbake(self):
        self.assertEqual(self.interrupt(signal.SIGTERM), 143)

    def test_ctrl_c_cleans_up_hello(self):
        self.assertEqual(self.interrupt(signal.SIGINT, "-H"), 130)
        self.assertIn(f"reset {RECIPE}", self.log("devtool.args"))

    def test_terminate_between_two_commands(self):
        # 這時候沒有在跑的 bitbake 可以停。不能記下來就算了，接著再編好幾個小時
        bin_dir = self.dir / "bin"
        bin_dir.mkdir()
        (bin_dir / "git").write_text(f"""#!/bin/bash
[[ " $* " != *" apply "* ]] || {{ echo $PPID > "$FAKE_DIR/applying"; sleep 1; }}
exec {shutil.which("git")} "$@"
""")
        (bin_dir / "git").chmod(0o755)
        process = subprocess.Popen([self.script, "-H", self.work], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                   env=dict(self.env, PATH=f"{bin_dir}:{self.env.get('PATH', os.environ['PATH'])}"))
        self.addCleanup(process.kill)
        for _ in range(200):
            if self.log("applying"):
                break
            time.sleep(0.05)
        process.send_signal(signal.SIGTERM)
        process.communicate(timeout=30)
        self.assertEqual(process.returncode, 143)
        self.assertEqual(self.log("bitbake.args"), "")
        self.assertIn(f"reset {RECIPE}", self.log("devtool.args"))

    def test_usage(self):
        for args in ((), ("-x", self.work), (self.work, "extra"), ("-H", "-L", self.work), ("-L", "-H", self.work),
                     ("-E", "-H", self.work), ("-L", "-E", self.work), ("-D",), ("-D", "no-lm75"),
                     ("-E", "-D", "no-lm75", self.work), ("-D", "no-lm75", "-E", self.work),
                     ("-B", "-E", self.work), ("-E", "-B", self.work), ("-B", "-B", self.work), ("-B", "-L", self.work),
                     ("-D", "no-lm75", "-B", self.work), ("-B", "-D", "lm75", "-D", "tmp105", self.work)):
            self.assertEqual(self.run_script(*args), 2, args)
            self.assertIn("build-image.sh", self.err)


class RealFiles(unittest.TestCase):
    """repo 裡真的那兩個檔案"""

    def test_commit_is_a_full_hash(self):
        # 短的編號和分支名稱都可能在之後指到別的地方
        self.assertRegex((ROOT / "image/openbmc.commit").read_text(), r"\A[0-9a-f]{40}\n\Z")

    def test_patch_prints_hello_world(self):
        added = [line for line in (ROOT / "image/hello.patch").read_text().splitlines() if line.startswith("+")]
        self.assertTrue(any("Hello World" in line for line in added))

    def changes(self, name):
        lines = (ROOT / f"image/evb-{name}.patch").read_text().splitlines()
        self.assertEqual([line for line in lines if line.startswith("+++")],
                         ["+++ b/arch/arm/boot/dts/aspeed/aspeed-ast2600-evb.dts"])
        return ["".join(line.split()) for line in lines if re.match(r"[-+](?![-+])", line)]

    def test_device_tree_patches(self):
        # 一個只刪掉整個節點，一個只換型號。多動到別的，兩個 image 的差別就說不清楚了
        self.assertEqual(self.changes("no-lm75"),
                         ["-", "-lm75@4d{", '-compatible="national,lm75";', "-reg=<0x4d>;", "-};"])
        self.assertEqual(self.changes("tmp105"), ['-compatible="national,lm75";', '+compatible="ti,tmp105";'])


if __name__ == "__main__":
    unittest.main()
