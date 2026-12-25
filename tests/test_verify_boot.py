#!/usr/bin/env python3
"""scripts/verify-boot.sh 的測試：開機檢查會不會放過不該放過的東西。BMC 是假的，十幾秒跑完。

在 repo 根目錄執行：python3 tests/test_verify_boot.py
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# 假的 boot-bmc.sh：不開機，記下參數，直接執行 -- 後面的指令
BOOT = r"""#!/bin/bash
echo "$BMC_MACHINE $*" >> "$FAKE_DIR/boots"
[ "$FAKE_BOOT" != port ] || exit 2
[ "$FAKE_BOOT" != fail ] || { echo "等了 300 秒還沒到 Ready" >&2; exit 1; }
while [ "$1" != -- ]; do shift; done
shift
echo "Ready: 72.1 秒"
"$@" || exit 1
"""

# 假的 sshpass。BMC 的狀態在 $BMC：program 是 flash 上的那支程式，running 是開機時啟動的那支，count、boot、pid、restarts。
# 程式的內容就是它的行為，一行一個字：
#   dies           啟動就結束              restarts   自己當掉過，又被拉起來
#   never          重開機也不加一          starts     每次啟動都加一
#   keeps          Reset 說好了，其實沒有   refuses    Reset 回報錯誤
#   machine        讀錯檔案，拿到的編號每次開機都一樣
#   gone           kill -9 之後沒有再啟動     complains  Reset 有歸零，卻回報錯誤
SSHPASS = r"""#!/bin/bash
does() { grep -qx "$1" "$BMC/running"; }
start() { # 服務啟動一次
    cp "$BMC/program" "$BMC/running"
    local id; id=$(cat "$BMC/boot"); ! does machine || id=same
    [ "$(cat "$BMC/seen")" = "$id" ] && ! does starts || does never || echo $(($(cat "$BMC/count") + 1)) > "$BMC/count"
    echo "$id" > "$BMC/seen"
    echo $(($(cat "$BMC/pid") + 100)) > "$BMC/pid"
    ! does dies || echo 0 > "$BMC/pid"
}
power_on() { # 整台重新開機
    echo "$(cat "$BMC/boot")x" > "$BMC/boot"; echo 0 > "$BMC/restarts"; echo 100 > "$BMC/pid"
    start; ! does restarts || echo 1 > "$BMC/restarts"
}
alive() { [ -e "$BMC/program" ] && [ "$(cat "$BMC/pid")" != 0 ]; }
[ -e "$BMC/off" ] && exit 255
case "$*" in
    *os-release*) printf 'OPENBMC_TARGET_MACHINE=learn-board\nVERSION_ID=%s\nkernel=6.18.68\n' "${FAKE_VERSION-3.2.0}" ;;
    *"cat > /usr/bin/boot-counter"*) [ "$FAKE_FLASH" != full ] || { cat > /dev/null; echo "No space left on device" >&2; exit 1; }
        cat > "$BMC/program"; [ "$FAKE_FLASH" != cut ] || echo half > "$BMC/program" ;;
    *sha256sum*) sha256sum < "$BMC/program" ;;
    *boot_id*) # 說要重開機之後，舊的還會再回答幾次
        if [ -e "$BMC/going-down" ]; then
            n=$(($(cat "$BMC/going-down") - 1)); echo $n > "$BMC/going-down"
            [ $n -gt 0 ] || { rm "$BMC/going-down"; power_on; }
        fi
        cat "$BMC/boot" ;;
    *obmcutil*state*) echo "CurrentBMCState     : xyz.openbmc_project.State.BMC.BMCState.${FAKE_STATE:-Ready}" ;;
    *reboot*)
        [ "$FAKE_BOOT" != stuck ] || exit 255
        [ "$FAKE_BOOT" != gone ] || { touch "$BMC/off"; exit 255; }
        if [ "$FAKE_BOOT" = slow ]; then echo 3 > "$BMC/going-down"; else power_on; fi
        exit 255 ;; # 連線會斷掉
    *"systemctl cat boot-counter"*) [ -e "$BMC/program" ] ;;
    *"systemctl restart boot-counter"*) start; alive ;;
    *--failed*) [ "$FAKE_FAILED" != unanswered ] || exit 255
        if alive || [ ! -e "$BMC/program" ]; then printf %s "$FAKE_FAILED"; else echo "boot-counter.service loaded failed failed x"; fi ;;
    *get-property*) alive || { echo "Call failed: Unit boot-counter.service not found" >&2; exit 1; }; echo "t $(cat "$BMC/count")" ;;
    *Reset*) alive || exit 1; ! does refuses || exit 1; does keeps || echo 0 > "$BMC/count"; ! does complains || exit 1 ;;
    *"kill -9 "*) if does gone; then echo 0 > "$BMC/pid"; else start; echo 1 > "$BMC/restarts"; fi ;;
    *MainPID*) cat "$BMC/pid" ;;
    *NRestarts*) cat "$BMC/restarts" ;;
    *) echo "沒想到會有這個指令：$*" >&2; exit 1 ;;
esac
"""

# 假的 curl。頁面從 $BMC/redfish.json 拿，BootCount 換成現在的次數
CURL = r"""#!/usr/bin/env python3
import json, os, sys, time
url = sys.argv[-1].split("2443", 1)[1]
print(url, sys.argv[sys.argv.index("--max-time") + 1], file=open(os.environ["BMC"] + "/asked", "a"))
if os.environ.get("FAKE_HANG"):
    time.sleep(0.4)
    sys.exit(28)
bmc = os.environ["BMC"]
user = sys.argv[sys.argv.index("-u") + 1] if "-u" in sys.argv else None
page = json.load(open(f"{bmc}/redfish.json")).get(url)
if url == os.environ.get("FAKE_LATE"):  # 前三次說沒有
    with open(f"{bmc}/late", "a+") as late:
        late.seek(0)
        if len(late.read()) < 3:
            late.write("x")
            page = None
if page is None or (url != "/redfish/v1" and user != "root:0penBmc" and not os.environ.get("FAKE_OPEN")):
    text, code = '{"error": {}}', 404 if page is None else 401
else:
    own = page.get("Oem", {}).get("poyilee1030_github_io", {})
    if "BootCount" in own and own["BootCount"] is None:
        own["BootCount"] = int(open(f"{bmc}/count").read())
    text, code = json.dumps(page), 200
if "-w" in sys.argv:
    print(code, end="")
else:
    print(text)
"""

IPMITOOL = '#!/bin/sh\n[ -z "$FAKE_IPMI" ] || { echo "$FAKE_IPMI"; exit 0; }\n[ -z "$FAKE_IPMI_LATE" ] || [ -e "$BMC/ipmi" ] || { touch "$BMC/ipmi"; echo "Error: Unable to establish IPMI v2 / RMCP+ session"; exit 1; }\necho "Chassis Power is off"\n'

PAGES = {
    "/redfish/v1": {"RedfishVersion": "1.17.0"},
    "/redfish/v1/Managers/bmc": {
        "FirmwareVersion": "3.2.0", "Oem": {"poyilee1030_github_io": {"BootCount": None}}},
    "/redfish/v1/Systems/system": {"PowerState": "Off"},
}


class VerifyBoot(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir)
        for name, text in (("scripts/boot-bmc.sh", BOOT), ("bin/sshpass", SSHPASS), ("bin/curl", CURL),
                           ("bin/ipmitool", IPMITOOL), ("bin/sleep", "#!/bin/sh\n")):
            path = self.dir / name
            path.parent.mkdir(exist_ok=True)
            path.write_text(text)
            path.chmod(0o755)
        shutil.copy(ROOT / "scripts/verify-boot.sh", self.dir / "scripts")
        (self.dir / "tmp").mkdir()
        (self.dir / "image").write_text("image")
        self.pages = json.loads(json.dumps(PAGES))

    def verify(self, does="", old="舊的\n", args=("qemu", "image", "new"), **env):
        """does 是新的那支程式的行為。old 是 image 裡原本的那支，None 是沒有"""
        bmc = self.dir / "bmc"
        shutil.rmtree(bmc, ignore_errors=True)
        bmc.mkdir()
        for name, text in (("count", "4"), ("boot", "a"), ("seen", "a"), ("pid", "100"), ("restarts", "0"), ("running", old or "")):
            (bmc / name).write_text(f"{text}\n")
        if old is not None:
            (bmc / "program").write_text(old)
        (bmc / "redfish.json").write_text(json.dumps(self.pages))
        (self.dir / "new").write_text(f"新的\n{does}\n")
        env = {**os.environ, "PATH": f"{self.dir / 'bin'}:{os.environ['PATH']}", "TMPDIR": str(self.dir / "tmp"),
               "FAKE_DIR": str(self.dir), "BMC": str(bmc), **env}
        done = subprocess.run([self.dir / "scripts/verify-boot.sh", *args], cwd=self.dir, env=env, text=True,
                              capture_output=True, timeout=60)
        self.out, self.err = done.stdout, done.stderr
        self.assertEqual(list((self.dir / "tmp").iterdir()), [], "暫存檔要清掉")
        return done.returncode

    def failed(self):
        return [line.split("|")[1].strip() for line in self.out.splitlines() if line.startswith("|") and "❌" in line]

    def rejected(self, *rows, **kwargs):
        self.assertEqual(self.verify(**kwargs), 1, self.out + self.err)
        self.assertEqual(self.failed(), list(rows), self.out + self.err)

    def test_all_good(self):
        self.assertEqual(self.verify(), 0, self.out + self.err)
        self.assertEqual(self.failed(), [])
        self.assertIn("| Count 4 → 5，自己重來過 0 次 | ✅ |", self.out)
        self.assertIn("learn-board", self.out)
        # 檢查的真的是新的那支
        self.assertIn(hashlib.sha256((self.dir / "new").read_bytes()).hexdigest()[:12], self.out)
        self.assertEqual((self.dir / "bmc/program").read_bytes(), (self.dir / "new").read_bytes())

    def test_the_machine_comes_from_the_environment(self):
        self.verify(BMC_MACHINE="ast2600-evb")
        self.assertTrue((self.dir / "boots").read_text().startswith("ast2600-evb -q qemu image -- "))

    def test_without_a_new_counter(self):
        # 沒有給的話，檢查 image 裡的那一支，不用重開機
        self.assertEqual(self.verify(args=("qemu", "image")), 0, self.out + self.err)
        self.assertNotIn("換上", self.out)
        self.assertEqual((self.dir / "bmc/boot").read_text().strip(), "a")
        self.assertRegex(self.out, r"\| kill -9 \| .* \| ✅ \|")

    def test_image_without_the_counter(self):
        # 官方的 Romulus。開機計數器的那幾項不能打勾，也不能說它壞了
        del self.pages["/redfish/v1/Managers/bmc"]["Oem"]
        self.assertEqual(self.verify(old=None, args=("qemu", "image")), 0, self.out + self.err)
        self.assertNotRegex(self.out, r"Count|kill -9|Reset")
        self.assertIn("沒有開機計數器", self.out)

    def test_new_counter_needs_an_image_that_starts_it(self):
        self.assertEqual(self.verify(old=None), 2)
        self.assertIn("沒有開機計數器", self.err)

    # --- 開機計數器壞掉的幾種樣子 ---

    def test_never_counts(self):
        self.rejected("重開機", does="never")

    def test_reads_an_id_that_stays_the_same(self):
        # 例如把開機編號的檔案寫成 /etc/machine-id。電腦上的測試都自己給編號，所以只有這裡看得到。
        # flash 上是舊的那支存的編號，所以剛換上去的第一次會多加一次。直接重開機的話，剛好是對的
        self.rejected("換上後重新啟動服務", "重開機", does="machine")

    def test_counts_every_start(self):
        self.rejected("換上後重新啟動服務", "kill -9", does="starts")

    def test_does_not_start(self):
        self.assertEqual(self.verify(does="dies"), 1)
        self.assertEqual(self.failed()[:2], ["換上後重新啟動服務", "失敗的服務"])
        self.assertIn("boot-counter.service", self.out)
        for row in ("重開機", "kill -9", "Reset"):
            self.assertIn(row, self.failed())

    def test_crashed_and_came_back(self):
        # systemctl --failed 看不出來
        self.rejected("重開機", does="restarts")

    def test_does_not_come_back(self):
        self.assertEqual(self.verify(does="gone"), 1)
        self.assertEqual(self.failed()[0], "kill -9")

    def test_reset_does_nothing(self):
        self.rejected("Reset", does="keeps")
        self.rejected("Reset", does="refuses")
        self.rejected("Reset", does="complains")

    # --- 換程式和重開機 ---

    def test_new_counter_did_not_get_there(self):
        self.rejected("換上這次編的開機計數器", FAKE_FLASH="full")
        self.assertIn("No space left", self.err)
        self.rejected("換上這次編的開機計數器", FAKE_FLASH="cut")
        self.assertEqual((self.dir / "bmc/boot").read_text().strip(), "a", "沒換好就不用重開機了")

    def test_does_not_come_back_after_reboot(self):
        self.rejected("重開機", FAKE_BOOT="stuck")
        self.rejected("重開機", FAKE_BOOT="gone")

    def test_old_boot_answers_for_a_while(self):
        self.assertEqual(self.verify(FAKE_BOOT="slow"), 0, self.out + self.err)

    def test_reboots_but_is_not_ready(self):
        self.rejected("重開機", FAKE_STATE="Quiesced")

    # --- BMC 的其他部分 ---

    def test_failed_service(self):
        self.rejected("失敗的服務", FAKE_FAILED="bmcweb.service loaded failed failed bmcweb\n")
        self.assertIn("bmcweb.service", self.out)
        self.rejected("失敗的服務", FAKE_FAILED="unanswered")

    def test_redfish_does_not_answer(self):
        del self.pages["/redfish/v1"]
        self.rejected("Redfish 首頁，不用登入")

    def test_answers_may_come_a_little_late(self):
        # 剛到 Ready 時，learn-board 的 Redfish 還要幾秒才說得出每一項，不能因為機器忙就紅
        for url in PAGES:
            with self.subTest(url=url):
                self.assertEqual(self.verify(FAKE_LATE=url), 0, self.out + self.err)
        self.assertEqual(self.verify(FAKE_IPMI_LATE="1"), 0, self.out + self.err)

    def test_waiting_has_an_end(self):
        # 收了連線卻不回答的話，每問一次都要等到逾時。次數和時間都要有上限，不然整個 job 逾時，看不到是哪一項紅
        script = self.dir / "scripts/verify-boot.sh"
        script.write_text(script.read_text().replace("SECONDS + 60", "SECONDS + 1"))
        self.assertEqual(self.verify(FAKE_HANG="1"), 1)
        self.assertIn("Redfish 首頁，不用登入", self.failed())
        waiting = [line for line in (self.dir / "bmc/asked").read_text().splitlines() if line.endswith(" 10")]
        self.assertTrue(1 <= len(waiting) <= 6, waiting)

    def test_redfish_version_differs_from_the_bmc(self):
        self.rejected("韌體版本", FAKE_VERSION="3.3.0")
        self.rejected("韌體版本", FAKE_VERSION="")

    def test_redfish_lets_anyone_in(self):
        self.rejected("密碼不對", FAKE_OPEN="1")

    def test_the_two_sides_disagree_about_the_power(self):
        self.rejected("主機的電源", FAKE_IPMI="Chassis Power is on")
        self.pages["/redfish/v1/Systems/system"]["PowerState"] = "On"
        self.rejected("主機的電源")

    def test_boot_count_on_redfish(self):
        for wrong in (99, "5"):
            with self.subTest(wrong=wrong):
                self.pages["/redfish/v1/Managers/bmc"]["Oem"]["poyilee1030_github_io"]["BootCount"] = wrong
                self.rejected("Redfish 的 BootCount")
        del self.pages["/redfish/v1/Managers/bmc"]["Oem"]
        self.rejected("Redfish 的 BootCount")

    # --- 開機 ---

    def test_does_not_boot(self):
        self.assertEqual(self.verify(FAKE_BOOT="fail"), 1)
        self.assertEqual(self.failed(), ["開機"])
        self.assertIn("300 秒還沒到 Ready", self.err)

    def test_busy_port_is_not_a_broken_image(self):
        self.assertEqual(self.verify(FAKE_BOOT="port"), 2)

    def test_table_is_complete(self):
        self.verify()
        rows = [line for line in self.out.splitlines() if line.startswith("|")][2:]
        self.assertTrue(all(re.search(r"\| [✅❌] \|$", row) for row in rows), self.out)
        self.assertEqual(len(rows), 12)

    def test_usage(self):
        for args in ((), ("qemu",), ("qemu", "no-image"), ("qemu", "image", "no-counter"), ("a", "b", "c", "d"), ("-z",)):
            with self.subTest(args=args):
                self.assertEqual(self.verify(args=args), 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
