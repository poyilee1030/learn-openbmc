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
#   FAKE_EMPTY   什麼都沒印，但是說成功       FAKE_ID     -v 說 bmcweb 問的是哪個韌體
#   FAKE_UPDATER  韌體歸哪個 daemon 管（別的板子是 Software.Manager）
# $FAKE_DIR/once 是只有第一次說「不同」的欄位
# $FAKE_DIR/late 是剛啟動、還沒把資料放上 D-Bus 的 daemon，問第三次才好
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
read -r late times 2> /dev/null < "$FAKE_DIR/late"
if [ -n "$late" ]; then
    if [ "$times" -gt 1 ]; then echo "$late $((times - 1))" > "$FAKE_DIR/late"; else rm "$FAKE_DIR/late"; fi
fi
[ ! -e "$FAKE_DIR/once" ] || { FAKE_DIFFER=$(cat "$FAKE_DIR/once"); rm "$FAKE_DIR/once"; }
code=0
while read -r field unit; do
    word=相符
    [ "$unit" = "$stopped" ] || [ "$unit" = "$late" ] || [ "$stopped" = User.Manager ] && { word=問不到; code=2; }
    [ "$field" = "$FAKE_DIFFER" ] && { word=不同; code=1; }
    echo "$word  $field  x"
    [ "$1" = -v ] && [ "$unit" = ${FAKE_UPDATER-Software.BMC.Updater} ] &&
        printf '    busctl get-property %s \\\n' "xyz.openbmc_project.$unit /xyz/openbmc_project/software/${FAKE_ID-3f02c098}"
done << END
Systems.PowerState State.Host@0
Chassis.PowerState State.Chassis@0
Managers.LastResetTime State.BMC
Systems.PowerRestorePolicy Settings
AccountService.MinPasswordLength User.Manager
EthernetInterfaces.MACAddress Network
FirmwareInventory.Version ${FAKE_UPDATER-Software.BMC.Updater}
END
exit $code
"""

# 假的 sshpass：BMC 上的 systemctl、set-property 和 monitor
#   FAKE_STUCK    這個 daemon 停不掉      FAKE_DEAD  這個 daemon 啟動不回來      FAKE_SLOW  啟動了，但要一陣子才好
#   FAKE_SIGNALS  monitor 錄到的狀態，依序
SSHPASS = r"""#!/bin/bash
command=${!#}
unit=$(grep -o 'project\.[A-Za-z.]*\(@0\)\?\.service' <<< "$command" | head -1)
unit=${unit#project.}
unit=${unit%.service}
case $command in
    *"systemctl stop"*) [ "$unit" = "$FAKE_STUCK" ] || echo "$unit" > "$FAKE_DIR/stopped" ;;
    *"systemctl start"*)
        [ "$unit" = "$FAKE_DEAD" ] || rm -f "$FAKE_DIR/stopped"
        [ "$unit" != "$FAKE_SLOW" ] || echo "$unit 2" > "$FAKE_DIR/late" ;;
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
#   FAKE_STATE   停掉 daemon 之後的 Status.State，蓋過真的錄到的
#   FAKE_CHASSIS  機殼叫什麼（別的板子由 entity-manager 取名），清單裡也只有它
# 假的 timeout：記下限時幾秒、執行什麼
TIMEOUT = r"""#!/bin/bash
shift # --foreground
command=${!#}
echo "$1 ${command//$'\n'/ }" >> "$FAKE_DIR/timeouts"
shift
exec "$@"
"""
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
case $url in *Chassis/${FAKE_CHASSIS-chassis}) state=StandbyOffline ;; *Chassis/*) code=404 ;; *FirmwareInventory/nothere) code=404 ;; esac # 沒有這個韌體，本來就是 404
case $stopped in
    Settings | User.Manager) code=500 ;;
    Network) code=404 ;;
    Software.BMC.Updater | Software.Manager) case $url in *FirmwareInventory/aaaa1111) ;; *) code=404 ;; esac ;; # aaaa1111 是別的 daemon 管的
    State.Host@0 | State.Chassis@0) state=${FAKE_STATE:-Enabled} ;;
esac
[ -n "$stopped" ] && code=${FAKE_CODE:-$code}
# 和真的一樣分成很多行，而且先出現的 @odata.id 是這一頁自己。清單的第一個韌體不是 BMC 的
at=/redfish/v1/UpdateService/FirmwareInventory
if [[ $url = */redfish/v1/Chassis ]]; then
    printf '{\n  "@odata.id": "/redfish/v1/Chassis",\n  "Members": [\n    {\n      "@odata.id": "/redfish/v1/Chassis/%s"\n    }\n  ]\n}\n200' "${FAKE_CHASSIS-chassis}"
    exit 0
fi
printf '{\n  "@odata.id": "%s",\n  "Members": [\n    {\n      "@odata.id": "%s"\n    },\n    {\n      "@odata.id": "%s"\n    }\n  ],\n' $at $at/aaaa1111 $at/3f02c098
printf '  "PowerRestorePolicy": "%s",\n  "Status": {\n    "State": "%s"\n  }\n}\n%s' "${policy:-AlwaysOff}" "$state" "$code"
"""

SOURCE = 'a\\nx "Version" y\\nz "CurrentHostState" w\\n'


class AcceptStep04(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir)
        for name, text in (("scripts/boot-bmc.sh", BOOT), ("tools/redfish-trace", TRACE), ("bin/sshpass", SSHPASS), ("bin/curl", CURL),
                           ("bin/timeout", TIMEOUT), ("bin/sleep", "#!/bin/sh\n")):
            path = self.dir / name
            path.parent.mkdir(exist_ok=True)
            path.write_text(text)
            path.chmod(0o755)
        shutil.copy(ROOT / "scripts/accept-step04.sh", self.dir / "scripts")

    def accept(self, *args, late="", once="", **env):
        for name in ("stopped", "policy", "late", "once", "timeouts"):
            (self.dir / name).unlink(missing_ok=True)
        if late:
            (self.dir / "late").write_text(late)
        if once:
            (self.dir / "once").write_text(once)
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

    def test_other_board(self):
        # Step 15。機殼和管韌體的 daemon，名稱都不同。停掉的、問的，要是這塊板子的
        self.assertEqual(self.accept(FAKE_CHASSIS="QEMU_Board", FAKE_UPDATER="Software.Manager"), 0, self.out + self.err)
        self.assertIn("| State.Chassis@0 | Chassis/QEMU_Board | 200", self.out)
        self.assertIn("| Software.Manager | UpdateService/FirmwareInventory/3f02c098 | 404 |", self.out)
        self.assertEqual(self.out.count("✅"), 12)

    def test_the_board_is_found_a_little_late(self):
        # 用 entity-manager 的板子，剛到 Ready 時還沒有機殼
        self.assertEqual(self.accept(late="State.Chassis@0 2"), 0, self.out + self.err)
        self.assertEqual(self.accept(late="State.Chassis@0 1000"), 1)
        self.assertRegex(self.out, r"\| 追蹤表 \|.*❌")

    def test_a_difference_is_not_asked_again(self):
        # 等的是「問不到」。值不同就是不對，再問一次變對了也不算
        self.rejected("追蹤表", once="Chassis.PowerState")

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

    def test_asks_for_the_firmware_that_bmcweb_asked_about(self):
        # 清單的第一個韌體歸別的 daemon 管，停掉 Software.BMC.Updater 不會影響它
        self.assertEqual(self.accept(), 0, self.out)
        self.assertIn("| UpdateService/FirmwareInventory/3f02c098 | 404 |", self.out)

    def test_page_that_was_already_broken_proves_nothing(self):
        # 第一次在真的 BMC 上跑時發生過：編號取錯，那一頁本來就是 404，卻算成停掉 daemon 的效果
        self.rejected("停掉 Software.BMC.Updater", FAKE_ID="nothere")

    def test_status_must_turn_into_the_default(self):
        # 少了 PowerState，剩下的 Status.State 會變成 Enabled。沒有變，教學頁寫的就不對
        self.rejected("停掉 State.Host@0", "停掉 State.Chassis@0", FAKE_STATE="Disabled")

    def test_status_that_was_already_the_default_proves_nothing(self):
        curl = self.dir / "bin/curl"
        curl.write_text(CURL.replace("state=Disabled", "state=Enabled").replace("state=StandbyOffline", "state=Enabled"))
        self.rejected("停掉 State.Host@0", "停掉 State.Chassis@0")

    def test_daemon_that_takes_a_while_to_come_back(self):
        # 還沒回來就停下一個，會算到下一個頭上
        for unit in ("State.Host@0", "Settings"):
            with self.subTest(unit=unit):
                self.assertEqual(self.accept(FAKE_SLOW=unit), 0, self.out)

    def test_long_recording_is_not_cut_off(self):
        for wanted in ("0", "09", "300"):
            self.assertEqual(self.accept("-s", wanted, "qemu", "image"), 0, self.out)
            limit, = [int(line.split()[0]) for line in (self.dir / "timeouts").read_text().splitlines() if "monitor" in line]
            self.assertGreaterEqual(limit, int(wanted) + 30)  # 登入和 obmcutil 也要時間

    def test_daemon_that_does_not_come_back(self):
        self.assertEqual(self.accept(FAKE_DEAD="Software.BMC.Updater"), 1)
        self.assertRegex(self.out, r"\| 全部啟動回來 \|.*❌")

    def test_usage(self):
        for args in (["qemu"], ["-s", "x", "qemu", "image"], ["-z"]):
            with self.subTest(args=args):
                self.assertEqual(self.accept(*args), 2)


if __name__ == "__main__":
    unittest.main()
