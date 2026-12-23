#!/usr/bin/env python3
"""scripts/accept-step09.sh 的測試：驗收會不會放過不該放過的東西。不開機，要有 g++，約半分鐘。

在 repo 根目錄執行：python3 tests/test_accept_step09.py

BMC 是假的，但驗收腳本改設定用的 sed 真的會套在 image 的那份 JSON 上，印表格的也是真的 tools/alarm-trace，
所以格式或 JSON 改了，這裡就會紅。
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_threshold_replay import build  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
BOARD = "meta-learn/recipes-phosphor/configuration/entity-manager/qemu-ast2600-evb.json"

BOOT = r"""#!/bin/bash
echo "$*" > "$FAKE_DIR/boot.args"
while [ "$1" != -- ]; do shift; done
shift
BMC_QMP=/fake/qmp "$@" || exit 1
"""

# 假的 alarm-trace：真的那支，只換掉它問 BMC 的部分。dbus-sensors 的規則照它的原始碼寫
#   FAKE_OFF    門檻偷偷差幾度          FAKE_DEFAULT  沒寫 Hysteresis 時用幾度
#   FAKE_HEALTH Redfish 說的都是這個    FAKE_SLOW     Redfish 要幾秒，依序用，最後一個一直用
#   FAKE_SILENT 警告從來不變，兩邊都是    FAKE_ACCEPT 函式庫什麼設定都收
TRACE = r"""#!/usr/bin/env python3
import json, math, os, sys
from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_loader
from types import SimpleNamespace
sys.dont_write_bytecode = True
loader = SourceFileLoader("real", os.environ["REAL"])
real = module_from_spec(spec_from_loader("real", loader))
loader.exec_module(real)
if os.environ.get("BMC_PASSWORD") != "0penBmc" or os.environ.get("BMC_QMP") != "/fake/qmp":
    sys.exit(2)
with open(os.environ["FAKE_DIR"] + "/asked", "a") as log:
    log.write(" ".join(sys.argv[1:]) + "\n")
config = json.load(open(os.environ["FAKE_DIR"] + "/bmc/qemu-ast2600-evb.json"))["Exposes"][0].get("Thresholds", [])
silent = os.environ.get("FAKE_SILENT")
slow = [float(s) for s in os.environ.get("FAKE_SLOW", "0.5").split()]

class Clock:
    now = 0.0
    def monotonic(self): return self.now
    def sleep(self, seconds): self.now += seconds
real.time = clock = Clock()

class Board:
    def __init__(self, options, password):
        self.timeout, self.events, self.redfish = 1, SimpleNamespace(heard=[]), self
        self.alarms, self.value, self.health = {f"{l}Alarm{s}": False for l in ("Warning", "Critical") for s in ("High", "Low")}, 0, "OK"
    def reset(self): pass
    def catch_up(self, alarms): pass
    def set(self, degrees):
        self.value, self.changed, polls = math.floor(degrees * 2) / 2, clock.now, 1
        clock.now += 0.3
        return self.value
    def poll(self):
        for entry in config:
            if entry["Severity"] not in range(5):  # 看不懂的跳過
                continue
            limit, away = entry["Value"] + float(os.environ.get("FAKE_OFF", 0)), entry.get("Hysteresis", float(os.environ.get("FAKE_DEFAULT", 2.55)))
            name = real.LEVELS[entry["Severity"]] + "AlarmHigh"
            on = True if self.value >= limit else False if self.value < limit - away else self.alarms[name]
            if on != self.alarms[name] and not silent:
                self.alarms[name] = on
                self.events.heard.append((clock.now, name, "開始" if on else "解除"))
    def wait(self, reading):
        self.poll()
        old, self.health = self.health, os.environ.get("FAKE_HEALTH") or real.health(self.alarms)
        if old != self.health:
            clock.now = max(clock.now, self.changed + (slow.pop(0) if len(slow) > 1 else slow[0]))
        return dict(self.alarms)
    def page(self):
        return {"Reading": self.value, "Status": {"Health": self.health, "State": "Enabled"}}
real.Board = Board
real.HERE = real.Path(os.environ["FAKE_DIR"]) / "tools"  # 函式庫要用驗收腳本編的那一份
real.thresholds = lambda password, timeout: config
if silent:
    replay = real.replay
    real.replay = lambda *args: (lambda said: said and [[] for _ in said])(replay(*args))
if os.environ.get("FAKE_ACCEPT"):
    replay = real.replay
    real.replay = lambda program, configs, readings: replay(program, configs, readings) or [[] for _ in readings]
sys.exit(real.main())
"""

# 假的 sshpass：BMC 上的指令直接在這台跑，路徑換到暫存目錄，systemctl 和 busctl 換成假的
SSHPASS = r"""#!/bin/bash
[ -z "$FAKE_DOWN" ] || exit 255
command=${!#}
command=${command//\/usr\/share\/entity-manager\/configurations\/learn-openbmc/$FAKE_DIR/bmc}
command=${command//\/tmp\/original.json/$FAKE_DIR/bmc/original}
command=${command//\/var\/configuration/$FAKE_DIR/bmc}
systemctl() { echo "$*" >> "$FAKE_DIR/systemctl"; }
# 同一個警告設兩次時，真的 hwmontempsensor 會一直當掉。每看一次 log 多一次，最多 FAKE_CRASHES 次
journalctl() {
    for ((i = 0; i < ${FAKE_CRASHED:-0}; i++)); do echo "terminate called before"; done
    [ "$(grep -c '"Severity": 0' "$FAKE_DIR/bmc/qemu-ast2600-evb.json")" = 2 ] || return
    local n=$(($(wc -l < "$FAKE_DIR/crashes" 2> /dev/null || echo 0)))
    [ $n -ge "${FAKE_CRASHES:-9}" ] || echo "terminate called after throwing" >> "$FAKE_DIR/crashes"
    cat "$FAKE_DIR/crashes" 2> /dev/null
}
busctl() { case $* in *WarningHigh*) echo "d ${FAKE_WARNING:-80}" ;; *) echo "d 90" ;; esac; }
eval "$command"
"""

# FAKE_PAGE 是服務當掉之後，那一頁回什麼
CURL = r"""#!/bin/bash
[[ $* != *http_code* ]] || { printf %s "${FAKE_PAGE:-404}"; exit; }
printf '{\n "Thresholds": {\n  "LowerCaution": {\n "Reading": null\n },\n "UpperCaution": {\n "Reading": 80.0\n },\n'
printf ' "UpperCritical": {\n "Reading": %s\n }\n }\n}\n' "${FAKE_CRITICAL:-90.0}"
"""

SENSOR = r"""#!/bin/bash
n=$(($(cat "$FAKE_DIR/looks" 2> /dev/null || echo 0) + 1)); echo $n > "$FAKE_DIR/looks"
[ $n -gt "${FAKE_LATE:-0}" ] || exit 2
"""

MESON = r"""#!/bin/bash
echo "$1" >> "$FAKE_DIR/meson"
[ "$1" != "$FAKE_MESON" ] || exit 1
[ "$1" = setup ] && mkdir "$2" || cp "$PROGRAM" "$FAKE_DIR/build/threshold-replay"
"""

ROWS = ("感測器出現了", "門檻從 JSON 走到 Redfish", "警告和 Health 在該變的時候變", "隨機的溫度和函式庫相同",
        "改溫度後幾秒看得到（最快／中位數／最慢）", "沒寫 Hysteresis，差在解除的時候", "把 2.55 給函式庫，就沒有不同",
        "看不懂的 Severity", "同一個警告設兩次")
SENSOR_ROW, LAYERS, CURVE, RANDOM, SECONDS, MISSING, FILLED, UNKNOWN, TWICE = ROWS


class AcceptStep09(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.shared = tempfile.mkdtemp()
        cls.addClassCleanup(shutil.rmtree, cls.shared)
        cls.program = build(cls.shared)

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir)
        for name, text in (("scripts/boot-bmc.sh", BOOT), ("tools/alarm-trace", TRACE), ("tools/sensor-path", SENSOR),
                           ("bin/sshpass", SSHPASS), ("bin/curl", CURL), ("bin/meson", MESON), ("bin/sleep", "#!/bin/sh\n")):
            path = self.dir / name
            path.parent.mkdir(exist_ok=True)
            path.write_text(text)
            path.chmod(0o755)
        (self.dir / "bmc").mkdir()
        shutil.copy(ROOT / BOARD, self.dir / "bmc")
        shutil.copy(ROOT / "scripts/accept-step09.sh", self.dir / "scripts")

    def accept(self, *args, **env):
        for name in ("asked", "looks", "systemctl", "meson", "crashes"):
            (self.dir / name).unlink(missing_ok=True)
        shutil.copy(ROOT / BOARD, self.dir / "bmc")
        env = {**os.environ, "PATH": f"{self.dir / 'bin'}:{os.environ['PATH']}", "FAKE_DIR": str(self.dir),
               "REAL": str(ROOT / "tools/alarm-trace"), "PROGRAM": str(self.program), **env}
        done = subprocess.run([self.dir / "scripts/accept-step09.sh", *(args or ("qemu", "image"))],
                              env=env, text=True, capture_output=True, timeout=60)
        self.out, self.err = done.stdout, done.stderr
        return done.returncode

    def rejected(self, *rows, **env):
        self.assertEqual(self.accept(**env), 1, self.out + self.err)
        failed = [line.split(" | ")[0].strip("| ") for line in self.out.splitlines() if line.endswith("| ❌ |")]
        self.assertEqual(failed, list(rows), self.out)

    def test_everything_fine(self):
        self.assertEqual(self.accept(), 0, self.out + self.err)
        self.assertEqual(re.findall(r"^\| (.*?) \| .* \| ✅ \|$", self.out, re.M), list(ROWS))
        self.assertEqual(self.accept(LC_ALL="C"), 0, self.out + self.err)  # 不能靠 UTF-8 的 locale 認中文字
        self.assertEqual((self.dir / "boot.args").read_text().split()[:6],
                         ["-M", "ast2600-evb", "-q", "qemu", "image", "--"])

    def test_random_curve(self):
        self.assertEqual(self.accept("-n", "33", "qemu", "image"), 0, self.out)
        curve = (self.dir / "asked").read_text().splitlines()[1].split()
        self.assertEqual(len(curve), 33)
        self.assertTrue(all(74 <= float(t) < 96 for t in curve), curve)

    def test_configuration_is_read_again(self):
        # 沒刪掉存起來的那份的話，entity-manager 用的還是舊的設定
        (self.dir / "bmc/system.json").write_text("old")
        self.accept()
        self.assertFalse((self.dir / "bmc/system.json").exists())
        self.assertEqual([line.split()[0] for line in (self.dir / "systemctl").read_text().splitlines()],
                         ["stop", "reset-failed", "start"] * 3)

    def test_thresholds_in_every_layer(self):
        self.rejected(LAYERS, FAKE_WARNING="81")
        self.rejected(LAYERS, FAKE_CRITICAL="null")

    def test_sensor_that_takes_a_while(self):
        self.assertEqual(self.accept(FAKE_LATE="5"), 0, self.out)
        self.rejected(SENSOR_ROW, FAKE_LATE="41")

    def test_wrong_threshold(self):
        self.rejected(CURVE, RANDOM, MISSING, FILLED, FAKE_OFF="3")
        # 只差半度的，隨機的不一定碰得到，固定的那一段一定要抓到
        self.assertEqual(self.accept(FAKE_OFF="0.5"), 1)
        self.assertRegex(self.out, rf"(?m)^\| {CURVE} \|.*❌")

    def test_both_sides_silent(self):
        # 兩邊都沒有事件的話，工具會說「每一個都相同」
        self.rejected(CURVE, RANDOM, SECONDS, MISSING, UNKNOWN, FAKE_SILENT="1")

    def test_library_that_takes_anything(self):
        self.rejected(UNKNOWN, FAKE_ACCEPT="1")
        program = self.dir / "replay"
        program.write_text(f'#!/bin/bash\n[[ $1 != Severity=0*80 || $2 != Severity=0* ]] || exit 0\nexec {self.program} "$@"\n')
        program.chmod(0o755)
        shutil.rmtree(self.dir / "build", ignore_errors=True)
        self.rejected(TWICE, PROGRAM=str(program))

    def test_service_that_survives_a_bad_configuration(self):
        # 那樣的話，docs 裡寫的就過時了，要改的是文件，但驗收要先紅
        self.rejected(TWICE, FAKE_CRASHES="0")
        self.rejected(TWICE, FAKE_CRASHES="1")  # 重新啟動之後就好了
        self.rejected(TWICE, FAKE_CRASHES="1", FAKE_CRASHED="2")  # 換設定之前就當掉的不算
        self.rejected(TWICE, FAKE_PAGE="200")

    def test_service_that_is_still_restarting(self):
        # 慢的 QEMU 上 systemd 不會放棄，剛好在兩次之間問的話是 500
        self.assertEqual(self.accept(FAKE_PAGE="500"), 0, self.out)

    def test_redfish_that_does_not_follow(self):
        self.rejected(CURVE, RANDOM, FILLED, FAKE_HEALTH="OK")
        self.assertRegex(self.out, r"Redfish 有 \d+ 次和 D-Bus 不同")

    def test_another_default_hysteresis(self):
        self.rejected(MISSING, FILLED, FAKE_DEFAULT="1.4")

    def test_slow_redfish(self):
        limit = float(re.search(r"^LIMIT=([\d.]+)", (ROOT / "scripts/accept-step09.sh").read_text(), re.M)[1])
        self.assertEqual(self.accept(FAKE_SLOW=f"9 {limit}"), 0, self.out)
        self.assertIn(f"Redfish 的 Health {limit:.2f}／{limit:.2f}／9.00", self.out)
        self.rejected(SECONDS, FAKE_SLOW=f"0.3 {limit + 0.02}")

    def test_library_that_does_not_build(self):
        for step in ("setup", "compile"):
            with self.subTest(step=step):
                shutil.rmtree(self.dir / "build", ignore_errors=True)
                (self.dir / "boot.args").unlink(missing_ok=True)
                self.assertEqual(self.accept(FAKE_MESON=step), 2)
                self.assertFalse((self.dir / "boot.args").exists(), "編不過就不用開機")

    def test_build_directory_is_kept(self):
        self.accept()
        self.accept()
        self.assertEqual((self.dir / "meson").read_text().split(), ["compile"])

    def test_usage(self):
        for args in (["qemu"], ["-n", "29", "qemu", "image"], ["-n", "x", "qemu", "image"], ["-z"]):
            with self.subTest(args=args):
                self.assertEqual(self.accept(*args), 2)


if __name__ == "__main__":
    unittest.main()
