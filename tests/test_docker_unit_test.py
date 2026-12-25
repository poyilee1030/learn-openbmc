#!/usr/bin/env python3
"""scripts/docker-unit-test.sh 的測試。docker 和官方的腳本都是假的，一秒跑完。

在 repo 根目錄執行：python3 tests/test_docker_unit_test.py
"""
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# 假的 git：只有 clone 和 pull 是假的，拿到的是一支會記下自己看到什麼的腳本。其他的照舊
GIT = r"""#!/bin/bash
case "$*" in *" pull "*) echo pull >> "$FAKE_DIR/log"; [ -z "$FAKE_OFFLINE" ]; exit ;; esac
if [ "$1" != clone ]; then exec "$REAL_GIT" "$@"; fi
[ -z "$FAKE_OFFLINE" ] || { echo "Could not resolve host: github.com" >&2; exit 128; }
echo clone >> "$FAKE_DIR/log"
mkdir -p "${@: -1}"
cd "${@: -1}" || exit 1
cat > run-unit-test-docker.sh << 'EOF'
#!/bin/bash
cd "$WORKSPACE/$UNIT_TEST_PKG" || exit 1
{ git log --format=%s; git status --short; ls -A; } > "$FAKE_DIR/seen"
[ -z "$FAKE_NO_IMAGE" ] || { echo "429 Too Many Requests" >&2; exit 1; }
echo "Executing docker image"
exit "${FAKE_RESULT:-0}"
EOF
chmod +x run-unit-test-docker.sh
"$REAL_GIT" init -q; "$REAL_GIT" add -A; "$REAL_GIT" -c user.name='A B' -c user.email=a@example.com commit -qm scripts
"""


class DockerUnitTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir)
        (self.dir / "bin").mkdir()
        self.fake("git", GIT)
        self.fake("docker", '#!/bin/sh\n[ -z "$FAKE_NO_DAEMON" ] || { echo "permission denied" >&2; exit 1; }\n')
        (self.dir / "sh.py").write_text("")  # 官方的腳本要用的 Python 套件
        self.work = self.dir / "work"

    def fake(self, name, text):
        (self.dir / "bin" / name).write_text(text)
        (self.dir / "bin" / name).chmod(0o755)

    def run_script(self, *args, **env):
        env = {**os.environ, "PATH": f"{self.dir / 'bin'}:{os.environ['PATH']}", "FAKE_DIR": str(self.dir),
               "REAL_GIT": shutil.which("git"), "PYTHONPATH": str(self.dir), **env}
        done = subprocess.run([ROOT / "scripts/docker-unit-test.sh", *(args or (self.work,))], cwd=self.dir, env=env, text=True,
                              capture_output=True, timeout=60)
        self.out, self.err = done.stdout, done.stderr
        return done.returncode

    def test_runs_the_official_script_on_a_repository_of_its_own(self):
        # 官方的流程一個套件一個 git repo，而且排版的設定要在最上面那一層
        self.assertEqual(self.run_script(), 0, self.err)
        seen = (self.dir / "seen").read_text()
        self.assertEqual(len(seen.split("\n.clang-format\n")[0].splitlines()), 1, "沒有沒 commit 的東西")
        for name in (".clang-format", ".git", "meson.build", "src", "tests"):
            self.assertIn(f"\n{name}\n", seen)
        self.assertNotIn("sdbusplus", seen)
        self.assertRegex(self.out, r"(?m)^openbmc-build-scripts: [0-9a-f]{40}")

    def test_relative_directory(self):
        self.assertEqual(self.run_script("work"), 0, self.err)

    def test_failure(self):
        self.assertEqual(self.run_script(FAKE_RESULT="3"), 1)

    def test_image_that_cannot_be_built_is_not_a_failure_of_the_code(self):
        # 真的碰過：放 Ubuntu 的那個網站說下載太多次了，測試一條都還沒有跑
        self.assertEqual(self.run_script(FAKE_NO_IMAGE="1"), 2)
        self.assertIn("429", self.err)
        self.assertNotIn("沒過", self.out)

    def test_second_time(self):
        self.assertEqual(self.run_script(), 0, self.err)
        (self.work / "boot-counter/left-over").write_text("")
        self.assertEqual(self.run_script(), 0, self.err)
        self.assertNotIn("left-over", (self.dir / "seen").read_text())
        self.assertEqual((self.dir / "log").read_text(), "clone\npull\n")  # 官方的腳本要換成最新的

    def test_scripts_directory_that_is_not_a_repository(self):
        # git 會往上找，找到的可能是你正在改的這個 repo
        (self.work / "openbmc-build-scripts").mkdir(parents=True)
        self.assertEqual(self.run_script(), 2)
        self.assertFalse((self.dir / "log").exists(), "不能去更新別的 repo")

    def test_offline_the_second_time(self):
        self.assertEqual(self.run_script(), 0, self.err)
        self.assertEqual(self.run_script(FAKE_OFFLINE="1"), 0, self.err)
        self.assertIn("用上次的", self.err)

    def test_does_not_delete_your_directory(self):
        (self.work / "boot-counter").mkdir(parents=True)
        (self.work / "boot-counter/yours").write_text("")
        self.assertEqual(self.run_script(), 2)
        self.assertTrue((self.work / "boot-counter/yours").exists())

    def test_environment(self):
        self.assertEqual(self.run_script(FAKE_NO_DAEMON="1"), 2)
        self.assertIn("permission denied", self.err)
        self.assertEqual(self.run_script(FAKE_OFFLINE="1"), 2)
        (self.dir / "sh.py").write_text("raise ModuleNotFoundError")
        self.assertEqual(self.run_script(), 2)
        self.assertIn("python3-sh", self.err)
        self.assertEqual(self.run_script("a", "b"), 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
