#!/usr/bin/env python3
"""scripts/accept-step11.sh 的測試：驗收會不會放過不該放過的東西。用假的 BMC，約半分鐘跑完。

在 repo 根目錄執行：python3 tests/test_accept_step11.py
"""
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# 假的 boot-bmc.sh：不開機，記下參數，印一行真的也會印的，再執行 -- 後面的指令
BOOT = r"""#!/bin/bash
echo "$*" >> "$FAKE_DIR/boot.args"
echo "Ready: 85.0 秒"
[ "$FAKE_BUG" != busy-port ] || exit 2
[ "$FAKE_BUG" != no-boot ] || exit 1
while [ "$1" != -- ]; do shift; done
shift
"$@" || exit 1
"""

STEP04 = r"""#!/bin/bash
echo "$*" > "$FAKE_DIR/step04.args"
echo "| 追蹤表 | 7 個欄位相符 | ✅ |"
case $FAKE_BUG in
    step04) echo "| 行號 | 不對 | ❌ |"; exit 1 ;;
    step04-tools) exit 2 ;;
esac
"""

# 假的 BMC：一支當 sshpass，一支當 curl。FAKE_BUG 是它哪裡不對：
#   old          舊的 bmcweb，沒有這個欄位     late         第一次開機時沒有，重開機之後才有
#   stale        第一次問到的次數一直記著         text         次數是文字，不是數字
#   zero         問不到時說 0                     half         問不到時留下只有 @odata.type 的一塊
#   500          問不到時整頁 500                 poor         問不到時別的欄位也少一個
#   500-full     問不到時 500，內容卻是完整的（Step 4 停掉 Settings 時就是這樣）
#   bad-code     內容都對，狀態碼一直是 500
#   error        問不到時回 200，內容卻多了 error
#   hides-zero   次數是 0 時不顯示                double       重開機一次加 2
#   away         其實沒有重開機                   stuck        重開機後一直是 NotReady
#   recount      服務重新啟動也算一次             no-reset     Reset 沒有作用
#   wont-stop    停不掉                           mute         busctl 什麼都沒說
#   two          第一次開機就是 2
#   no-schema    沒有 JSON schema                 other-schema 拿出來的是別的 schema
#   no-metadata  $metadata 裡沒有                 no-property  schema 裡沒有 BootCount
#   down         Redfish 連不上
#   board2、3、5 沒有不對，只是重開機之後問到第 2、3、5 次，板子才出現，Links 多一項
#   restless     Links 每次都不同
BMC = r"""#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
here, bug, command = Path(os.environ["FAKE_DIR"]), os.environ.get("FAKE_BUG"), sys.argv[-1]
words = " ".join(sys.argv[1:])
state_file = here / "state.json"
state = json.loads(state_file.read_text()) if state_file.exists() else {
    "count": 2 if bug == "two" else 1, "boot": 1, "running": True, "shown": None, "waiting": 0}
SCHEMA = "poyilee1030_github_io_BootCounter"

def save():
    state_file.write_text(json.dumps(state))

def manager():
    page = {"Id": "bmc", "DateTime": str(os.times().elapsed), "LastResetTime": "2026-12-22",
            "Oem": {"OpenBmc": {"@odata.type": "#OpenBMCManager.v1_1_0.Manager"}}}
    state["looks"] = state.get("looks", 0) + (state["boot"] == 2)
    save()
    if bug and bug.startswith("board") and state["looks"] >= int(bug[-1]) or bug == "restless":
        page["Links"] = {"ManagerForChassis": state["looks"] if bug == "restless" else 1}
    kind = {"@odata.type": f"#{SCHEMA}.v1_0_0.BootCounter"}
    if bug == "old" or bug == "late" and state["boot"] == 1:
        return 200, page
    if state["running"]:
        if state["shown"] is None or bug != "stale":
            state["shown"] = state["count"]
            save()
        if bug != "hides-zero" or state["shown"]:
            shown = state["shown"]
            page["Oem"]["poyilee1030_github_io"] = {**kind, "BootCount": str(shown) if bug == "text" else shown}
        return 200, page
    if bug == "500":
        return 500, {"error": {}}
    if bug == "500-full":
        return 500, page
    if bug == "poor":
        del page["LastResetTime"]
    if bug == "error":
        page["error"] = {}
    if bug == "zero":
        page["Oem"]["poyilee1030_github_io"] = {**kind, "BootCount": 0}
    if bug == "half":
        page["Oem"]["poyilee1030_github_io"] = kind
    return 200, page

def redfish(path):
    if path == "/redfish/v1/Managers/bmc":
        return manager()
    if path == "/redfish/v1/$metadata":
        return 200, "" if bug == "no-metadata" else f'<edmx:Include Namespace="{SCHEMA}.v1_0_0"/>'
    if bug != "no-schema" and path == f"/redfish/v1/JsonSchemas/{SCHEMA}":
        return 200, {"Location": [{"Uri": f"{path}/{SCHEMA}.v1_0_0.json"}]}
    if bug != "no-schema" and path == f"/redfish/v1/JsonSchemas/{SCHEMA}/{SCHEMA}.v1_0_0.json":
        return 200, {"title": "#Other.v1_0_0" if bug == "other-schema" else f"#{SCHEMA}.v1_0_0",
                     "definitions": {"BootCounter": {"properties": {} if bug == "no-property" else {"BootCount": {}}}}}
    return 404, {"error": {}}

if "curl" in sys.argv[0]:
    if bug == "down":
        print("\n000", end="")
        sys.exit(7)
    code, body = redfish(command.removeprefix("https://127.0.0.1:2443"))
    code = 500 if bug == "bad-code" else code
    print(body if isinstance(body, str) else json.dumps(body, indent=2), code, sep="\n", end="")
elif "get-property" in words:
    if not state["running"]:
        sys.exit("Failed to get property Count: The name is not activatable")
    if bug != "mute":
        print("t", state["count"])
elif words.endswith("Reset"):
    if bug != "no-reset":
        state["count"] = 0
elif "boot_id" in words:
    print("id", state["boot"])
    # 叫它重開之後，還要一下子才真的斷線。那時問它，回答的是舊的那一次開機
    state["waiting"] -= 1
    if state["waiting"] == 0:
        state["boot"] += 1
        state["count"] += 2 if bug == "double" else 1
elif command == "reboot":
    if bug != "away":
        state["waiting"] = 2
    save()
    sys.exit(255)
elif "obmcutil state" in words:
    print("CurrentBMCState     : xyz.openbmc_project.State.BMC.BMCState." + ("NotReady" if bug == "stuck" else "Ready"))
elif "systemctl stop" in words:
    state["running"] = bug == "wont-stop"
elif "systemctl start" in words:
    state["running"] = True
    state["count"] += bug == "recount"
else:
    sys.exit(f"假的 BMC 看不懂：{words}")
save()
"""

FIRST, DESCRIBED, REBOOT, STOPPED, BACK, ZERO = (
    "第一次開機", "說得出這個欄位是什麼", "重開機之後加 1", "停掉開機計數器", "啟動回來", "歸零之後")


class AcceptStep11(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir)
        for name, text in (("scripts/boot-bmc.sh", BOOT), ("scripts/accept-step04.sh", STEP04), ("bin/sshpass", BMC),
                           ("bin/curl", BMC), ("bin/sleep", "#!/bin/sh\n")):
            path = self.dir / name
            path.parent.mkdir(exist_ok=True)
            path.write_text(text)
            path.chmod(0o755)
        # 等不到的時候不要真的試 300 次
        script = (ROOT / "scripts/accept-step11.sh").read_text()
        for real, short in (("i < 300;", "i < 4;"), ("i < 40 && quiet < 10;", "i < 8 && quiet < 3;")):
            self.assertIn(real, script)
            script = script.replace(real, short)
        (self.dir / "scripts/accept-step11.sh").write_text(script)
        (self.dir / "scripts/accept-step11.sh").chmod(0o755)

    def accept(self, *args, bug=""):
        for name in ("state.json", "boot.args", "step04.args"):
            (self.dir / name).unlink(missing_ok=True)
        env = {**os.environ, "PATH": f"{self.dir / 'bin'}:{os.environ['PATH']}", "FAKE_DIR": str(self.dir), "FAKE_BUG": bug}
        done = subprocess.run([self.dir / "scripts/accept-step11.sh", *(args or ("qemu", "image"))],
                              env=env, text=True, capture_output=True, timeout=120)
        self.out, self.err = done.stdout, done.stderr
        return done.returncode

    def rejected(self, bug):
        self.assertEqual(self.accept(bug=bug), 1, self.out)
        self.assertEqual(self.out.count("❌") + self.out.count("✅"), 7, self.out)
        return [line.split(" | ")[0].strip("| ") for line in self.out.splitlines() if line.endswith("| ❌ |")]

    def test_everything_fine(self):
        self.assertEqual(self.accept(), 0, self.out + self.err)
        self.assertNotIn("❌", self.out)
        self.assertEqual(self.out.count("✅"), 7, self.out)
        self.assertIn("| Step 4 的驗收 | 1 項符合，0 項不符合 | ✅ |", self.out)
        self.assertIn("Ready: 85.0 秒", self.out)
        # 標題只印一次，而且緊接著表格，不然 GitHub 不會畫成表格
        self.assertIn("| 檢查 | 結果 | 符合 |\n| --- | --- | --- |\n| 第一次開機 |", self.out)
        self.assertEqual((self.dir / "boot.args").read_text().split()[:5], ["-M", "romulus-bmc", "-q", "qemu", "image"])
        self.assertEqual((self.dir / "step04.args").read_text(), "qemu image\n")

    def test_other_machine_has_no_step_4(self):
        self.assertEqual(self.accept("-M", "ast2600-evb", "qemu", "image"), 0, self.out + self.err)
        self.assertEqual(self.out.count("✅"), 6, self.out)
        self.assertFalse((self.dir / "step04.args").exists())
        self.assertEqual((self.dir / "boot.args").read_text().split()[:2], ["-M", "ast2600-evb"])

    def test_field_that_does_not_exist(self):
        self.assertEqual(self.rejected("old"), [FIRST, DESCRIBED, REBOOT, BACK, ZERO])

    def test_field_that_comes_late(self):
        # 之前的次數不是數字，算不出「加 1」，也要照樣印出每一列（自審發現）
        self.assertEqual(self.rejected("late"), [FIRST, DESCRIBED, REBOOT, BACK])

    def test_value_that_is_not_the_one_on_dbus(self):
        self.assertEqual(self.rejected("stale"), [REBOOT, BACK, ZERO])
        self.assertEqual(self.rejected("mute"), [FIRST, REBOOT, BACK, ZERO])
        self.assertEqual(self.rejected("text"), [FIRST, REBOOT, BACK, ZERO])
        self.assertEqual(self.rejected("two"), [FIRST])

    def test_misleading_leftovers_when_the_daemon_is_gone(self):
        for bug in ("zero", "half", "poor", "error", "500", "500-full", "wont-stop"):
            with self.subTest(bug=bug):
                self.assertEqual(self.rejected(bug), [STOPPED])

    def test_page_that_still_changes_by_itself(self):
        # 重開機後才出現的東西，不能算到停掉計數器頭上（在 evb-ast2600 上發生過）
        for bug in ("board2", "board3", "board5"):
            with self.subTest(bug=bug):
                self.assertEqual(self.accept(bug=bug), 0, self.out + self.err)
        self.assertEqual(self.rejected("restless"), [STOPPED])

    def test_zero_is_a_count(self):
        self.assertEqual(self.rejected("hides-zero"), [ZERO])
        self.assertEqual(self.rejected("no-reset"), [ZERO])

    def test_reboot(self):
        self.assertIn(REBOOT, self.rejected("double"))
        self.assertIn(REBOOT, self.rejected("away"))
        self.assertEqual(self.rejected("stuck"), [REBOOT])

    def test_starting_again_is_not_a_boot(self):
        self.assertEqual(self.rejected("recount"), [BACK])

    def test_schema(self):
        for bug in ("no-schema", "other-schema", "no-metadata", "no-property"):
            with self.subTest(bug=bug):
                self.assertEqual(self.rejected(bug), [DESCRIBED])

    def test_redfish_that_does_not_answer(self):
        self.assertEqual(self.rejected("down"), [FIRST, DESCRIBED, REBOOT, STOPPED, BACK, ZERO])
        self.assertEqual(self.rejected("bad-code"), [FIRST, DESCRIBED, REBOOT, STOPPED, BACK, ZERO])

    def test_step_4(self):
        self.assertEqual(self.rejected("step04"), ["Step 4 的驗收"])
        self.assertIn("1 項符合，1 項不符合", self.out)

    def test_bmc_that_never_gets_ready(self):
        # 表格裡只有 Step 4 那一列，而且是符合的，也不能算通過
        self.assertEqual(self.accept(bug="no-boot"), 1)
        self.assertNotIn("第一次開機", self.out)

    def test_environment(self):
        self.assertEqual(self.accept(bug="busy-port"), 2)
        self.assertFalse((self.dir / "step04.args").exists())
        self.assertEqual(self.accept(bug="step04-tools"), 2)
        for args in (["qemu"], ["-z"], ["qemu", "image", "extra"], ["-M"]):
            with self.subTest(args=args):
                self.assertEqual(self.accept(*args), 2)


if __name__ == "__main__":
    unittest.main()
