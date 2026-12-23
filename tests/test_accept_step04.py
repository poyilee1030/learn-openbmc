#!/usr/bin/env python3
"""scripts/accept-step04.sh 的測試：驗收會不會放過不該放過的東西。用假的 redfish-trace 和 BMC，約半分鐘跑完。

在 repo 根目錄執行：python3 tests/test_accept_step04.py
"""
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# 假的 boot-bmc.sh：不開機，記下參數，直接執行 -- 後面的指令
BOOT = r"""#!/bin/bash
echo "$*" > "$FAKE_DIR/boot.args"
while [ "$1" != -- ]; do shift; done
shift
"$@" || exit 1
"""

# 假的 redfish-trace：$FAKE_DIR/stopped 裡是目前停掉的 daemon，照真的錄到的樣子回答。
#   FAKE_DIFFER  這個欄位說成「不同」       FAKE_BLIND  停掉這個 daemon 也說全部相符
#   FAKE_EMPTY   什麼都沒印，但是說成功
TRACE = r"""#!/bin/bash
[ "$BMC_PASSWORD" = 0penBmc ] || exit 2
[ -n "$FAKE_EMPTY" ] && exit 0
if [ "$1" = --table ]; then
    echo "| 標題 |"
    echo "| \`PowerState\` | \`/p\` | \`s\` | \`o\` | \`i\` | \`CurrentHostState\` | 換算 | [systems.hpp:3](https://github.com/openbmc/bmcweb/blob/abc/redfish-core/lib/systems.hpp#L3) |"
    echo "| \`Version\` | \`/p\` | \`s\` | \`o\` | \`i\` | \`Version\` | 換算 | [update_service.hpp:2](https://github.com/openbmc/bmcweb/blob/abc/redfish-core/lib/update_service.hpp#L2) |"
    exit 0
fi
stopped=$(cat "$FAKE_DIR/stopped" 2> /dev/null)
[ "$stopped" = "$FAKE_BLIND" ] && stopped=
code=0
while read -r field unit; do
    word=相符
    [ "$unit" = "$stopped" ] || [ "$stopped" = User.Manager ] && { word=問不到; code=2; }
    [ "$field" = "$FAKE_DIFFER" ] && { word=不同; code=1; }
    echo "$word  $field  x"
done << END
Systems.PowerState State.Host@0
Chassis.PowerState State.Chassis@0
Managers.LastResetTime State.BMC
Systems.PowerRestorePolicy Settings
AccountService.MinPasswordLength User.Manager
EthernetInterfaces.MACAddress Network
FirmwareInventory.Version Software.BMC.Updater
END
exit $code
"""

# 假的 sshpass：BMC 上的 systemctl、set-property 和 monitor
#   FAKE_STUCK    這個 daemon 停不掉      FAKE_DEAD  這個 daemon 啟動不回來
#   FAKE_SIGNALS  monitor 錄到的狀態，依序
SSHPASS = r"""#!/bin/bash
command=${!#}
unit=$(grep -o 'project\.[A-Za-z.]*\(@0\)\?\.service' <<< "$command" | head -1)
unit=${unit#project.}
unit=${unit%.service}
case $command in
    *"systemctl stop"*) [ "$unit" = "$FAKE_STUCK" ] || echo "$unit" > "$FAKE_DIR/stopped" ;;
    *"systemctl start"*) [ "$unit" = "$FAKE_DEAD" ] || rm -f "$FAKE_DIR/stopped" ;;
    *monitor*)
        for state in $FAKE_SIGNALS; do
            echo '{"type":"signal","timestamp-realtime":1798015567281510,"path":"/xyz/openbmc_project/state/chassis0","member":"PropertiesChanged","payload":{"type":"sa{sv}as","data":["xyz.openbmc_project.State.Chassis",{"CurrentPowerState":{"type":"s","data":"xyz.openbmc_project.State.Chassis.PowerState.'"$state"'"}},[]]}}'
        done ;;
    *set-property*) echo "${command##*.}" > "$FAKE_DIR/policy" ;;
esac
"""

# 假的 curl：bmcweb 的原始碼，和 BMC 的頁面。頁面的最後一行是狀態碼
#   FAKE_SOURCE  原始碼的內容      FAKE_DEAF  D-Bus 改了，Redfish 還是舊的
#   FAKE_CODE    停掉 daemon 之後的狀態碼，蓋過真的錄到的
#   FAKE_ID      韌體的編號
CURL = r"""#!/bin/bash
url=${!#}
case $url in
    *githubusercontent*) [ "$FAKE_SOURCE" = offline ] && exit 6; printf '%b' "$FAKE_SOURCE"; exit 0 ;;
esac
stopped=$(cat "$FAKE_DIR/stopped" 2> /dev/null)
policy=$(cat "$FAKE_DIR/policy" 2> /dev/null)
[ "$policy" = Restore ] && [ -z "$FAKE_DEAF" ] && policy=LastState
code=200
state=Disabled
case $url in *FirmwareInventory/FirmwareInventory) code=404 ;; esac # 沒有這個韌體，本來就是 404
case $stopped in Settings | User.Manager) code=500 ;; Network | Software.BMC.Updater) code=404 ;; State.Host@0) state=Enabled ;; esac
[ -n "$stopped" ] && code=${FAKE_CODE:-$code}
# 和真的一樣分成很多行，而且先出現的 @odata.id 是這一頁自己
printf '{\n  "@odata.id": "/redfish/v1/UpdateService/FirmwareInventory",\n  "Members": [\n    {\n      "@odata.id": "/redfish/v1/UpdateService/FirmwareInventory/%s"\n    }\n  ],\n' "${FAKE_ID-3f02c098}"
printf '  "PowerRestorePolicy": "%s",\n  "Status": {\n    "State": "%s"\n  }\n}\n%s' "${policy:-AlwaysOff}" "$state" "$code"
"""

SOURCE = 'a\\nx "Version" y\\nz "CurrentHostState" w\\n'


class AcceptStep04(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir)
        for name, text in (("scripts/boot-bmc.sh", BOOT), ("tools/redfish-trace", TRACE), ("bin/sshpass", SSHPASS), ("bin/curl", CURL)):
            path = self.dir / name
            path.parent.mkdir(exist_ok=True)
            path.write_text(text)
            path.chmod(0o755)
        shutil.copy(ROOT / "scripts/accept-step04.sh", self.dir / "scripts")

    def accept(self, *args, **env):
        for name in ("stopped", "policy"):
            (self.dir / name).unlink(missing_ok=True)
        env = {**os.environ, "PATH": f"{self.dir / 'bin'}:{os.environ['PATH']}", "FAKE_DIR": str(self.dir),
               "FAKE_SIGNALS": "TransitioningToOn TransitioningToOff Off", "FAKE_SOURCE": SOURCE, **env}
        done = subprocess.run([self.dir / "scripts/accept-step04.sh", *(args or ("-s", "0", "qemu", "image"))],
                              env=env, text=True, capture_output=True, timeout=30)
        self.out, self.err = done.stdout, done.stderr
        return done.returncode

    def rejected(self, *rows, **env):
        self.assertEqual(self.accept(**env), 1, self.out)
        failed = [line.split(" | ")[0].strip("| ") for line in self.out.splitlines() if line.endswith("| ❌ |")]
        self.assertEqual(failed, list(rows), self.out)

    def test_everything_as_recorded(self):
        self.assertEqual(self.accept(), 0, self.out + self.err)
        self.assertNotIn("❌", self.out)
        self.assertEqual(self.out.count("✅"), 12)  # 五項，加上七個 daemon 各一項
        self.assertEqual((self.dir / "boot.args").read_text().split()[:4], ["-q", "qemu", "image", "--"])
        self.assertEqual((self.dir / "policy").read_text().strip(), "AlwaysOff")  # 改過的設定要改回來

    def test_one_field_differs(self):
        self.assertEqual(self.accept(FAKE_DIFFER="Chassis.PowerState"), 1)
        self.assertRegex(self.out, r"\| 追蹤表 \|.*❌")
        self.assertEqual(self.out.count("❌"), 9, self.out)  # 停掉別的 daemon 時，它也還是不對

    def test_tool_that_prints_nothing(self):
        self.assertEqual(self.accept(FAKE_EMPTY="1"), 1)
        self.assertRegex(self.out, r"\| 追蹤表 \|.*❌")
        self.assertRegex(self.out, r"\| 行號 \|.*❌")

    def test_password_in_the_shell_does_not_matter(self):
        self.assertEqual(self.accept(BMC_PASSWORD="another-bmc"), 0, self.out + self.err)

    def test_line_number_is_off_by_one(self):
        self.rejected("行號", FAKE_SOURCE="new line\\n" + SOURCE)

    def test_line_mentions_a_longer_name(self):
        self.rejected("行號", FAKE_SOURCE=SOURCE.replace('"Version"', '"VersionPurpose"'))

    def test_source_cannot_be_downloaded(self):
        self.rejected("行號", FAKE_SOURCE="offline")

    def test_redfish_does_not_follow_dbus(self):
        self.rejected("只改 D-Bus", FAKE_DEAF="1")

    def test_signal_must_show_the_change(self):
        self.rejected("狀態改變的 signal", FAKE_SIGNALS="")
        self.rejected("狀態改變的 signal", FAKE_SIGNALS="Off")

    def test_signal_ending_may_vary(self):
        # Step 3 量到機殼偶爾會停在 TransitioningToOff，不能寫死結局
        self.assertEqual(self.accept(FAKE_SIGNALS="TransitioningToOn TransitioningToOff"), 0, self.out)

    def test_stopping_a_daemon_must_change_something(self):
        self.rejected("停掉 State.BMC", FAKE_BLIND="State.BMC")

    def test_daemon_that_does_not_stop(self):
        self.rejected("停掉 Network", FAKE_STUCK="Network")

    def test_page_answers_with_another_code(self):
        self.assertEqual(self.accept(FAKE_CODE="503"), 1)
        self.assertEqual(self.out.count("❌"), 7, self.out)

    def test_asks_for_the_firmware_that_is_listed(self):
        self.accept()
        self.assertIn("| UpdateService/FirmwareInventory/3f02c098 | 404 |", self.out)

    def test_page_that_was_already_broken_proves_nothing(self):
        # 第一次在真的 BMC 上跑時發生過：編號取錯，那一頁本來就是 404，卻算成停掉 daemon 的效果
        self.rejected("停掉 Software.BMC.Updater", FAKE_ID="FirmwareInventory")

    def test_daemon_that_does_not_come_back(self):
        self.assertEqual(self.accept(FAKE_DEAD="Software.BMC.Updater"), 1)
        self.assertRegex(self.out, r"\| 全部啟動回來 \|.*❌")

    def test_usage(self):
        for args in (["qemu"], ["-s", "x", "qemu", "image"], ["-z"]):
            with self.subTest(args=args):
                self.assertEqual(self.accept(*args), 2)


if __name__ == "__main__":
    unittest.main()
