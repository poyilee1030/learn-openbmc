#!/usr/bin/env python3
"""scripts/accept-step03.sh 的測試：驗收會不會放過不該放過的東西。用假的 bmc-status 和 BMC，約一分鐘跑完。

在 repo 根目錄執行：python3 tests/test_accept_step03.py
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
[ "$FAKE_BOOT" = fail ] && exit 2
while [ "$1" != -- ]; do shift; done
shift
"$@" || exit 1
"""

# 假的 bmc-status：照 $FAKE_DIR/answers 依序回答，用完就一直回答最後一行。
# 一行是「主機 機殼 IPMI 結束碼」。密碼不對時回答 FAKE_DENIED 指定的結束碼
STATUS = r"""#!/bin/bash
echo "$*" >> "$FAKE_DIR/status.args"
[ -z "$FAKE_SLOW" ] || /bin/sleep "$FAKE_SLOW"
if [ "$BMC_PASSWORD" != 0penBmc ]; then
    [ "$FAKE_DENIED" = 10 ] && { echo "Redfish 問不到：10 秒內沒有回答完" >&2; exit 2; }
    echo "Redfish 問不到：帳號或密碼不對，GET /redfish/v1/Systems 回 401" >&2
    echo "IPMI 問不到：Error: Unable to establish IPMI v2 / RMCP+ session" >&2
    exit "${FAKE_DENIED:-2}"
fi
read -r system chassis ipmi code < "$FAKE_DIR/answers"
[ "$(wc -l < "$FAKE_DIR/answers")" -gt 1 ] && sed -i 1d "$FAKE_DIR/answers"
printf 'Redfish 主機  %-12s /a\nRedfish 機殼  %-12s /b\nIPMI    機殼  %-12s c\n' "$system" "$chassis" "$ipmi"
exit "$code"
"""

# 假的 sshpass：前一次問 obmcutil state 回答 FAKE_BEFORE，poweron 之後回答 FAKE_AFTER
SSHPASS = r"""#!/bin/bash
case "$*" in
    *"obmcutil poweron"*) touch "$FAKE_DIR/on"; exit "${FAKE_POWERON:-0}" ;;
    *"obmcutil state"*)
        s=$FAKE_BEFORE; [ -e "$FAKE_DIR/on" ] && s=$FAKE_AFTER
        [ "$s" = refused ] && exit 255
        printf '%-20s: %s\n' CurrentBMCState xyz.openbmc_project.State.BMC.BMCState.Ready \
            CurrentPowerState "xyz.openbmc_project.State.Chassis.PowerState.${s#*/}" \
            CurrentHostState "xyz.openbmc_project.State.Host.HostState.${s%/*}" ;;
esac
"""

OFF = "Off Off off 0"
MOVING = "PoweringOn PoweringOn off 1"
QUIESCED = "On Off off 1"
STUCK = "On PoweringOff on 1"


class AcceptStep03(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir)
        for name, text in (("scripts/boot-bmc.sh", BOOT), ("tools/bmc-status", STATUS), ("bin/sshpass", SSHPASS),
                           ("bin/ipmitool", "#!/bin/bash\n"), ("bin/sleep", "#!/bin/sh\nexec /bin/sleep 0.1\n")):
            path = self.dir / name
            path.parent.mkdir(exist_ok=True)
            path.write_text(text)
            path.chmod(0o755)
        shutil.copy(ROOT / "scripts/accept-step03.sh", self.dir / "scripts")

    def accept(self, answers=(OFF, MOVING, OFF), before="Off/Off", after="Off/Off", args=("-s", "2", "qemu", "image"), **env):
        (self.dir / "answers").write_text("".join(f"{line}\n" for line in answers))
        (self.dir / "on").unlink(missing_ok=True)
        env = {**os.environ, "PATH": f"{self.dir / 'bin'}:{os.environ['PATH']}", "FAKE_DIR": str(self.dir),
               "FAKE_BEFORE": before, "FAKE_AFTER": after, **env}
        done = subprocess.run([self.dir / "scripts/accept-step03.sh", *args], env=env, text=True, capture_output=True, timeout=30)
        self.out, self.err = done.stdout, done.stderr
        return done.returncode

    def rejected(self, row, **kwargs):
        self.assertEqual(self.accept(**kwargs), 1, self.out)
        self.assertRegex(self.out, rf"\| {row} \|.*❌")
        self.assertEqual(self.out.count("❌"), 1, self.out)

    def test_ends_off(self):
        self.assertEqual(self.accept(), 0, self.out + self.err)
        self.assertEqual(self.out.count("✅"), 5)
        self.assertEqual((self.dir / "boot.args").read_text().split()[:4], ["-q", "qemu", "image", "--"])

    def test_ends_quiesced(self):
        self.assertEqual(self.accept((OFF, MOVING, QUIESCED), after="Quiesced/Off"), 0, self.out + self.err)
        self.assertIn("主機 Quiesced，機殼 Off", self.out)

    def test_other_endings(self):
        # 換算規則照 bmcweb 和 phosphor-host-ipmid，見教學頁 3.5
        for answer, after in ((STUCK, "Quiesced/TransitioningToOff"), ("Off PoweringOff on 1", "Off/TransitioningToOff"),
                              ("On On on 0", "Running/On"), ("On On on 0", "Quiesced/On"), ("On On on 0", "DiagnosticMode/On"),
                              ("PoweringOn PoweringOn off 1", "TransitioningToRunning/TransitioningToOn")):
            with self.subTest(after=after):
                self.assertEqual(self.accept((OFF, MOVING, answer), after=after), 0, self.out + self.err)

    def test_timeline_has_one_line_per_change(self):
        self.accept((OFF, OFF, MOVING, MOVING, OFF), args=("-s", "3", "qemu", "image"))
        lines = [line.split(" | ", 1)[1] for line in self.out.splitlines() if line.startswith("| ") and line.count("|") == 6]
        self.assertEqual(lines[2:], ["Off | Off | off | 0 |", "PoweringOn | PoweringOn | off | 1 |", "Off | Off | off | 0 |"])

    def test_timeline_on_a_slow_machine(self):
        # GitHub 的機器很忙時，問一次就要一秒多。「幾秒沒變就算停下來」設得太短，還沒問到最後一個就結束了
        self.accept((OFF, OFF, MOVING, MOVING, OFF), args=("-s", "6", "qemu", "image"), FAKE_SLOW="1.6")
        self.assertIn("Off | Off | off | 0 |", self.out.split("PoweringOn | PoweringOn | off | 1 |")[1])

    def test_gives_a_busy_bmc_enough_time(self):
        # 開機途中 BMC 很忙，用預設的 10 秒，實測有一次來不及回答
        self.accept()
        self.assertEqual(set((self.dir / "status.args").read_text().splitlines()), {"-t 30"})

    def test_first_answer_must_be_off(self):
        self.rejected("剛到 Ready", answers=("On On on 0", MOVING, OFF))

    def test_first_answer_may_come_late(self):
        # 板子的資料要認出來才有的 BMC，到 Ready 之後還要幾秒，Redfish 才說得出機殼
        self.assertEqual(self.accept(("- - off 2", "- - off 2", OFF, MOVING, OFF)), 0, self.out + self.err)
        self.assertRegex(self.out, r"\| 剛到 Ready \| 等了 \d+ 秒才問得到.*✅")
        self.accept()
        self.assertNotIn("才問得到", self.out)

    def test_first_answer_must_come(self):
        self.assertEqual(self.accept(["- - off 2"] * 40, args=("-s", "2", "-w", "2", "qemu", "image")), 1, self.out)
        self.assertRegex(self.out, r"\| 剛到 Ready \|.*❌")
        self.assertNotIn("才問得到", self.out)  # 等完還是問不到，不能說問到了

    def test_waiting_does_not_hide_a_mismatch(self):
        self.rejected("剛到 Ready", answers=(QUIESCED, OFF, MOVING, OFF))

    def test_first_answer_must_match_the_bmc(self):
        self.rejected("剛到 Ready", before="Running/On")

    def test_wrong_password_must_not_look_like_a_mismatch(self):
        self.rejected("密碼不對", FAKE_DENIED="1")
        self.assertNotIn("兩邊都說問不到", self.out)

    def test_wrong_password_row_shows_what_happened(self):
        self.rejected("密碼不對", FAKE_DENIED="10")
        self.assertIn("10 秒內沒有回答完", self.err)

    def test_poweron_must_be_accepted(self):
        self.rejected("obmcutil poweron", FAKE_POWERON="1")

    def test_must_see_the_two_sides_differ(self):
        self.rejected("開機過程", answers=(OFF,))

    def test_no_answer_on_the_way_is_a_failure(self):
        self.rejected("開機過程", answers=(OFF, MOVING, "Off Off off 2", OFF))

    def test_final_verdict_must_match_the_bmc(self):
        # 主機停在 Quiesced，工具卻說一致
        self.rejected("停下來之後", after="Quiesced/Off")
        self.rejected("停下來之後", answers=(OFF, MOVING, QUIESCED), after="Off/Off")

    def test_final_words_must_match_too_not_only_the_exit_code(self):
        self.rejected("停下來之後", answers=(OFF, MOVING, "On On on 0"), after="Off/Off")
        self.rejected("停下來之後", answers=(OFF, MOVING, "Off On on 1"), after="Quiesced/Off")

    def test_state_that_never_settles_is_a_failure(self):
        self.assertEqual(self.accept([OFF] + [MOVING, OFF] * 40, args=("-s", "2", "-m", "4", "qemu", "image")), 1, self.out)
        self.assertRegex(self.out, r"\| 停下來之後 \| 等了 4 秒還在變.*❌")

    def test_password_in_the_shell_does_not_matter(self):
        self.assertEqual(self.accept(BMC_PASSWORD="another-bmc"), 0, self.out + self.err)

    def test_no_ssh_answer_is_a_failure(self):
        self.rejected("停下來之後", after="refused")
        self.rejected("停下來之後", after="/Off")  # 只問到機殼，不能當成主機關著

    def test_usage(self):
        for args in ([], ["qemu"], ["-s", "0", "qemu", "image"], ["-m", "x", "qemu", "image"], ["-w", "x", "qemu", "image"], ["-z"]):
            with self.subTest(args=args):
                self.assertEqual(self.accept(args=args), 2)


if __name__ == "__main__":
    unittest.main()
