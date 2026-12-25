#!/usr/bin/env python3
"""scripts/accept-step18.sh 的測試：驗收會不會放過不該放過的東西。上游是暫存目錄裡的假 repo，幾秒跑完。

在 repo 根目錄執行：python3 tests/test_accept_step18.py
"""
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FILE = "redfish-core/lib/systems.hpp"
BROKEN = "if (ec.value() != EBADR ||\n    ec.value() != boost::asio::error::host_unreachable)\n"
FIXED = BROKEN.replace("||", "&&")
ENV = {**os.environ, "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_SYSTEM": "/dev/null"}
BODY = "Why it is needed.\n\nTested: It boots.\n"

# 假的 docker-unit-test.sh：記下測了哪個 commit。FAKE_DOCKER 是標題裡有這幾個字的那一個會有的結束碼
DOCKER = r"""#!/bin/bash
title=$(git -C "$2" log -1 --format=%s)
echo "$title" >> "$FAKE_DIR/tested"
if [ -n "$FAKE_DOCKER" ] && [[ $title == *"${FAKE_DOCKER%=*}"* ]]; then exit "${FAKE_DOCKER#*=}"; fi
echo "結果: 全過"
"""
MIRROR = """#!/bin/bash
printf '%s\\n' "$@" > "$FAKE_DIR/mirror"
echo "鏡像最新的一筆：2026-12-24 19:42 UTC"
exit "${FAKE_MIRROR:-0}"
"""


class AcceptStep18(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir)
        self.repo = self.dir / "repo"
        for folder in ("scripts", "upstream/bmcweb"):
            (self.repo / folder).mkdir(parents=True)
        shutil.copy(ROOT / "scripts/accept-step18.sh", self.repo / "scripts")
        for name, text in {"scripts/docker-unit-test.sh": DOCKER, "upstream/gerrit-mirror": MIRROR}.items():
            (self.repo / name).write_text(text)
            (self.repo / name).chmod(0o755)
        self.up = self.dir / "up/bmcweb"
        self.up.mkdir(parents=True)
        self.git("init", "-q", "-b", "master")
        self.commit({FILE: "one\ntwo\nthree\n" + BROKEN + "four\nfive\nsix\nlast\n"}, "first")
        self.patches([({"test.cpp": "test\n"}, f"systems: Move it\n\n{BODY}"), ({FILE: self.text().replace(BROKEN, FIXED)}, f"systems: Fix it\n\n{BODY}")])

    def git(self, *args, where=None, who="Your Name"):
        return subprocess.run(["git", "-C", where or self.up, "-c", f"user.name={who}", "-c", "user.email=you@example.com", *args],
                              check=True, capture_output=True, text=True, env=ENV).stdout

    def text(self):
        return (self.up / FILE).read_text()

    def commit(self, files, message, who="Your Name", where=None):
        for name, text in files.items():
            path = (where or self.up) / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        self.git("add", "-A", where=where)
        self.git("commit", "-q", "--cleanup=verbatim", "-m", message, where=where, who=who)

    def patches(self, commits, who="Your Name", folder=None):
        """在另一份 clone 裡做出 commit，匯出成 patch"""
        work = self.dir / "work"
        shutil.rmtree(work, ignore_errors=True)
        self.git("clone", "-q", self.up, work)
        for files, message in commits:
            self.commit(files, message, who, work)
        folder = folder or self.repo / "upstream/bmcweb"
        shutil.rmtree(folder, ignore_errors=True)
        self.git("format-patch", "-q", "-o", folder, "origin/master", where=work)
        return folder

    def accept(self, *args, **env):
        done = subprocess.run([self.repo / "scripts/accept-step18.sh", *args, self.dir / "lab"], capture_output=True, text=True, timeout=60,
                              env={**ENV, "FAKE_DIR": str(self.dir), "OPENBMC_GIT": f"file://{self.dir / 'up'}", "GIT_ALLOW_PROTOCOL": "file", **env})
        self.out, self.err = done.stdout, done.stderr
        return done.returncode

    def rejected(self, row, *args, **env):
        self.assertEqual(self.accept(*args, **env), 1, self.out + self.err)
        red = [line for line in self.out.splitlines() if "❌" in line]
        self.assertEqual(len(red), 1, self.out)
        self.assertIn(row, red[0])

    def commits_tested(self):
        file = self.dir / "tested"
        return file.read_text().splitlines() if file.exists() else []

    def test_all_good(self):
        self.assertEqual(self.accept(), 0, self.out + self.err)
        self.assertNotIn("❌", self.out)
        self.assertEqual(self.commits_tested(), ["systems: Move it", "systems: Fix it"])  # 每一個 commit 都要單獨測過
        self.assertIn(self.git("rev-parse", "HEAD").strip()[:10], self.out)  # 是哪一天的 master

    def test_quick(self):
        self.assertEqual(self.accept("-q"), 0, self.out + self.err)
        self.assertEqual(self.commits_tested(), [])
        self.assertRegex(self.out, "沒跑")

    def test_signature_is_yours_to_add(self):
        # 還沒簽不算沒過，但要看得出來，不能默默當成好的
        self.accept("-q")
        self.assertRegex(self.out, r"Signed-off-by \| 0／2，.*⏳")

    def test_signed(self):
        signed = [({"test.cpp": "test\n"}, f"systems: Fix it\n\n{BODY}\nSigned-off-by: Ann Lee <ann@example.com>\n")]
        folder = self.patches(signed, "Ann Lee", self.dir / "signed")
        self.assertEqual(self.accept("-q", "-p", folder), 0, self.out + self.err)
        self.assertRegex(self.out, r"Signed-off-by \| 1／1.*✅")

    def test_signed_but_the_author_is_still_the_placeholder(self):
        signed = [({"test.cpp": "test\n"}, f"systems: Fix it\n\n{BODY}\nSigned-off-by: Ann Lee <ann@example.com>\n")]
        folder = self.patches(signed, "Your Name", self.dir / "signed")
        self.rejected("Your Name", "-q", "-p", folder)

    def test_only_one_is_signed(self):
        signed = f"systems: Move it\n\n{BODY}\nSigned-off-by: Ann Lee <ann@example.com>\n"
        folder = self.patches([({"a": "a"}, signed), ({"b": "b"}, f"systems: Fix it\n\n{BODY}")], "Ann Lee", self.dir / "signed")
        self.rejected("Signed-off-by", "-q", "-p", folder)

    def test_somebody_fixed_it_already(self):
        self.commit({FILE: self.text().replace(BROKEN, FIXED)}, "upstream fix")
        self.assertEqual(self.accept("-q"), 1)
        self.assertRegex(self.out, "還有這個問題.*❌")

    def test_does_not_apply_any_more(self):
        self.assertEqual(self.accept("-q"), 0, self.out + self.err)
        self.commit({FILE: self.text().replace("three", "THREE").replace("four", "FOUR")}, "upstream moved on")
        self.assertEqual(self.accept(), 1)  # 第二次也要用今天的 master，不是上次下載的
        self.assertRegex(self.out, "套得上.*0002.*❌")
        self.assertEqual(self.commits_tested(), [])
        self.commit({FILE: self.text().replace("THREE", "three").replace("FOUR", "four")}, "and back")
        self.assertEqual(self.accept("-q"), 0, self.out + self.err)  # 上次套到一半的，不能擋住這一次

    def test_somebody_is_working_on_it(self):
        self.rejected("別人", "-q", FAKE_MIRROR="1")

    def test_cannot_tell_whether_somebody_is_working_on_it(self):
        self.assertEqual(self.accept("-q", FAKE_MIRROR="2"), 2)
        self.assertRegex(self.out, "套得上今天的 master.*✅")  # 前面查到的還是要印
        self.assertRegex(self.out, "別人.*沒有問到")

    def test_official_checks_fail(self):
        self.rejected("Move it", FAKE_DOCKER="Move=1")
        self.assertEqual(self.commits_tested(), ["systems: Move it", "systems: Fix it"])

    def test_official_checks_did_not_run(self):
        self.assertEqual(self.accept(FAKE_DOCKER="Fix=2"), 2)
        self.assertRegex(self.out, "官方的 Docker 流程.*Move it.*✅")  # 前一個跑了好幾個小時，結果不能不見
        self.assertRegex(self.out, "官方的 Docker 流程.*Fix it.*沒有跑成")

    def test_only_the_first_patches(self):
        # GitHub 上一個 commit 一台機器：套前幾個，只測最後那一個
        self.assertEqual(self.accept("-n", "1"), 0, self.out + self.err)
        self.assertEqual(self.commits_tested(), ["systems: Move it"])
        self.assertEqual(self.accept("-n", "2"), 0, self.out + self.err)
        self.assertEqual(self.commits_tested()[1:], ["systems: Fix it"])
        for wrong in ("0", "3", "x"):
            self.assertEqual(self.accept("-n", wrong), 2)

    def test_messages(self):
        good = f"systems: Fix it\n\n{BODY}"
        for name, message in {
            "50": "systems: " + "x" * 42 + f"\n\n{BODY}",
            "72": good.replace("Why", "y" * 60),
            "Tested": "systems: Fix it\n\nWhy.\n",
            "標題": "systems: Fix it\n" + BODY.replace("needed.\n", "needed, in a few more words"),  # 少一行空的，git 會把下面整段接到標題
            "TODO": good.replace("It boots", "TODO"),
            "說明": "systems: Fix it\n\nTested: It boots.\n",
        }.items():
            with self.subTest(name=name):
                self.patches([({"test.cpp": "test\n"}, message)])
                self.rejected("commit 訊息", "-q")
                self.assertIn(name, self.out)

    def test_long_links_are_fine(self):
        self.patches([({"a": "a"}, f"systems: Fix it\n\nSee [1].\n\nTested: It boots.\n\n[1]: https://example.com/{'x' * 80}\n")])
        self.assertEqual(self.accept("-q"), 0, self.out + self.err)

    def test_no_patches(self):
        self.assertEqual(self.accept("-q", "-p", self.dir / "nothing"), 2)

    def test_no_network(self):
        self.assertEqual(self.accept("-q", OPENBMC_GIT="file:///nothing"), 2)

    def test_real_patches(self):
        # 真的 patch 的訊息也照同樣的規定
        shutil.rmtree(self.repo / "upstream/bmcweb")
        shutil.copytree(ROOT / "upstream/bmcweb", self.repo / "upstream/bmcweb")
        self.accept("-q")
        self.assertNotRegex(self.out, "commit 訊息.*❌")
        for patch in (ROOT / "upstream/bmcweb").glob("*.patch"):
            text = patch.read_text()
            self.assertIn("\nFrom: Your Name <you@example.com>\n", text)
            self.assertIsNone(re.search("(?m)^Signed-off-by:", text), "簽名是使用者自己的事")


if __name__ == "__main__":
    unittest.main(verbosity=2)
