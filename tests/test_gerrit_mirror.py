#!/usr/bin/env python3
"""upstream/gerrit-mirror 的測試。鏡像是用真的 git 在暫存目錄做出來的，幾秒跑完，不用上網。

格式照 Gerrit 的 NoteDb：https://gerrit-review.googlesource.com/Documentation/note-db.html
在 repo 根目錄執行：python3 tests/test_gerrit_mirror.py
"""
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ENV = {**os.environ, "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_SYSTEM": "/dev/null",
       "GIT_AUTHOR_NAME": "A B", "GIT_AUTHOR_EMAIL": "a@example.com", "GIT_COMMITTER_NAME": "A B", "GIT_COMMITTER_EMAIL": "a@example.com",
       "GIT_AUTHOR_DATE": "2026-12-24T10:00:00Z", "GIT_COMMITTER_DATE": "2026-12-24T10:00:00Z"}


class GerritMirror(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir)
        self.up = self.dir / "up/bmcweb"
        self.up.mkdir(parents=True)
        self.git("init", "-q", "-b", "master")
        self.git("config", "uploadpack.allowFilter", "true")  # GitHub 有開
        self.git("config", "uploadpack.allowAnySHA1InWant", "true")
        self.base = self.commit({"lib/a.hpp": "one\nif (x || y)\nthree\n", "lib/b.hpp": "x || y\n"}, "first")

    def git(self, *args, stdin=None):
        return subprocess.run(["git", "-C", self.up, *args], check=True, capture_output=True, text=True, input=stdin, env=ENV).stdout.strip()

    def commit(self, files, message, parent=None):
        """不動工作目錄，直接做出一個 commit"""
        self.git("read-tree", *([parent] if parent else ["--empty"]))
        for name, text in files.items():
            blob = self.git("hash-object", "-w", "--stdin", stdin=text)
            self.git("update-index", "--add", "--cacheinfo", f"100644,{blob},{name}")
        return self.git("commit-tree", self.git("write-tree"), "-m", message, *(["-p", parent] if parent else []))

    def change(self, number, status, patch_sets, comments=(), notes=()):
        """一個改動：每一個 patch set 一個 ref，另外有一串 meta，記著狀態和留言"""
        short = f"refs/changes/{number % 100:02}/{number}"
        meta = None
        for index, files in enumerate(patch_sets, 1):
            made = self.commit(files, f"Change {number}", self.base)
            self.git("update-ref", f"{short}/{index}", made)
            first = "Subject: Change %d\n" % number + ("Status: new\n" if index == 1 else "")
            meta = self.commit({}, f"Create patch set {index}\n\nPatch-set: {index}\n{first}Commit: {made}", meta)
        for text in notes:
            meta = self.commit({}, text, meta)
        if comments:
            blob = {"comments": [{"key": {"uuid": str(i), "filename": where, "patchSetId": 1}, "lineNbr": line, "author": {"id": 7},
                                  "writtenOn": f"2026-12-0{i + 1}T00:00:00Z", "message": text}
                                 for i, (where, line, text) in enumerate(comments)]}
            meta = self.commit({made: json.dumps(blob)}, "Update patch set 1\n\nPatch Set 1: Code-Review+1\n\nPatch-set: 1", meta)
        if status != "new":
            meta = self.commit({}, f"Update patch set 1\n\nPatch-set: 1\nStatus: {status}", meta)
        # 狀態之後還會有別的紀錄，不能只看最後一筆
        meta = self.commit({}, "Update patch set 1\n\nPatch-set: 1\nReviewer: Gerrit User 7 <7@x>", meta)
        self.git("update-ref", f"{short}/meta", meta)

    def run_tool(self, *args, **env):
        done = subprocess.run([ROOT / "upstream/gerrit-mirror", "-d", self.dir / "cache", *args], capture_output=True, text=True, timeout=60,
                              env={**ENV, "OPENBMC_GIT": f"file://{self.dir / 'up'}", "GIT_ALLOW_PROTOCOL": "file", **env})
        self.out, self.err = done.stdout, done.stderr
        return done.returncode

    FIXED = {"lib/a.hpp": "one\nif (x && y)\nthree\n"}

    def test_somebody_is_already_fixing_it(self):
        self.change(101, "new", [self.FIXED])
        self.assertEqual(self.run_tool("open", "bmcweb", "lib/a.hpp", r"x \|\| y"), 1, self.err)
        self.assertIn("101", self.out)
        self.assertIn("Change 101", self.out)

    def test_colors_in_your_git_settings(self):
        # 差異的每一行前面多了顏色的代碼，就認不出來，會說成沒有人在改
        self.change(101, "new", [self.FIXED])
        self.assertEqual(self.run_tool("open", "bmcweb", "lib/a.hpp", r"x \|\| y", GIT_CONFIG_COUNT="1",
                                       GIT_CONFIG_KEY_0="color.ui", GIT_CONFIG_VALUE_0="always"), 1, self.out + self.err)

    def test_what_a_reviewer_writes_is_not_the_status(self):
        self.change(101, "new", [self.FIXED], notes=["Update patch set 1\n\nThe other one says:\nStatus: merged\nSubject: Other\n\nPatch-set: 1"])
        self.assertEqual(self.run_tool("open", "bmcweb", "lib/a.hpp", r"x \|\| y"), 1, self.out + self.err)
        self.assertIn("Change 101", self.out)

    def test_cannot_write_is_not_somebody_is_working_on_it(self):
        # 沒接住的例外，結束碼也是 1
        (self.dir / "cache").write_text("")
        self.assertEqual(self.run_tool("open", "bmcweb", "lib/a.hpp", "x"), 2)

    def test_merged_and_abandoned_do_not_count(self):
        self.change(101, "merged", [self.FIXED])
        self.change(102, "abandoned", [self.FIXED])
        self.change(103, "new", [{"lib/b.hpp": "other\n"}])
        self.assertEqual(self.run_tool("open", "bmcweb", "lib/a.hpp", r"x \|\| y"), 0, self.out + self.err)
        self.assertRegex(self.out, "還開著的有 1 個")

    def test_only_lines_that_change_count(self):
        # 改的是隔壁那一行，我們要的那一行只是出現在旁邊
        self.change(101, "new", [{"lib/a.hpp": "ONE\nif (x || y)\nthree\n"}])
        self.assertEqual(self.run_tool("open", "bmcweb", "lib/a.hpp", r"x \|\| y"), 0, self.out)
        self.assertIn("改到 lib/a.hpp 的有 1 個", self.out)

    def test_the_newest_patch_set_counts(self):
        # 第十版已經不改那一行了。10 要排在 9 後面，不是 1 後面
        self.change(101, "new", [self.FIXED] * 9 + [{"lib/a.hpp": "one\nif (x || y)\nfour\n"}])
        self.assertEqual(self.run_tool("open", "bmcweb", "lib/a.hpp", r"x \|\| y"), 0, self.out)

    def test_second_time_sees_what_is_new(self):
        self.change(101, "new", [{"lib/b.hpp": "other\n"}])
        self.assertEqual(self.run_tool("open", "bmcweb", "lib/a.hpp", r"x \|\| y"), 0, self.err)
        self.change(102, "new", [self.FIXED])
        self.assertEqual(self.run_tool("open", "bmcweb", "lib/a.hpp", r"x \|\| y"), 1, self.err)

    def test_says_how_fresh_the_mirror_is(self):
        self.change(101, "merged", [self.FIXED])
        self.run_tool("open", "bmcweb", "lib/a.hpp", "x")
        self.assertIn("2026-12-24 10:00 UTC", self.out)

    def test_comments(self):
        self.change(101, "merged", [self.FIXED], [("/COMMIT_MSG", 9, "Why?"), ("lib/a.hpp", 2, "Is this\ntested?")])
        self.assertEqual(self.run_tool("comments", "bmcweb", "101"), 0, self.err)
        self.assertLess(self.out.index("Why?"), self.out.index("tested?"))
        self.assertIn("/COMMIT_MSG:9", self.out)
        self.assertRegex(self.out, r"101（merged，1 版）Change 101")

    def test_change_without_comments(self):
        self.change(101, "new", [self.FIXED])
        self.assertEqual(self.run_tool("comments", "bmcweb", "101"), 0, self.err)
        self.assertIn("沒有留言", self.out)

    def test_no_such_change(self):
        self.change(101, "new", [self.FIXED])
        self.assertEqual(self.run_tool("comments", "bmcweb", "999"), 2)
        self.assertIn("999", self.err)

    def test_no_reviews_in_the_mirror_is_not_nobody_is_working_on_it(self):
        # 哪天鏡像不再帶著審查紀錄，不能說成「沒有人在改」
        self.assertEqual(self.run_tool("open", "bmcweb", "lib/a.hpp", "x"), 2)
        self.assertNotIn("沒有人", self.out)

    def test_no_such_repository(self):
        self.assertEqual(self.run_tool("open", "nothing", "lib/a.hpp", "x"), 2)

    def test_usage(self):
        for args in ((), ("open", "bmcweb"), ("comments", "bmcweb"), ("comments", "bmcweb", "abc"), ("open", "bmcweb", "a", "(")):
            with self.subTest(args=args):
                self.assertEqual(self.run_tool(*args), 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
