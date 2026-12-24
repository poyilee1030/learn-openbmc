#!/usr/bin/env python3
"""tools/redfish-trace 的測試。用錄下來的 Redfish 頁面和 D-Bus 訊息，不需要 QEMU，約半分鐘。

在 repo 根目錄執行：python3 tests/test_redfish_trace.py
錄音在 tests/recorded/romulus-dbus.json，是真的 Romulus 回的，包括停掉各個 daemon 之後。
真的開機由 scripts/accept-step04.sh 驗收。
"""
import copy
import json
import os
import re
import shutil
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_bmc_status import LOGIN, Bmc, Server  # noqa: E402  Step 3 的假 bmcweb

ROOT = Path(__file__).resolve().parent.parent
TOOL = ROOT / "tools" / "redfish-trace"
RECORDED = json.loads((ROOT / "tests/recorded/romulus-dbus.json").read_text())
X = "xyz.openbmc_project."
SYSTEM = "/redfish/v1/Systems/system"
CHASSIS = "/redfish/v1/Chassis/chassis"
MANAGER = "/redfish/v1/Managers/bmc"
FIRMWARE = "/redfish/v1/UpdateService/FirmwareInventory"
HOST = f"{X}State.Host /xyz/openbmc_project/state/host0 {X}State.Host CurrentHostState"
POWER = f"{X}State.Chassis /xyz/openbmc_project/state/chassis0 {X}State.Chassis CurrentPowerState"
REBOOT = f"{X}State.BMC /xyz/openbmc_project/state/bmc0 {X}State.BMC LastRebootTime"
POLICY = (f"{X}Settings /xyz/openbmc_project/control/host0/power_restore_policy "
          f"{X}Control.Power.RestorePolicy PowerRestorePolicy")

# 假的 sshpass。工具只會用它在 BMC 上執行 busctl monitor
SSHPASS = r"""#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
here = Path(os.environ["FAKE_DIR"])
with open(here / "ssh.args", "a") as log:
    log.write(json.dumps({"args": sys.argv[1:], "password": os.environ.get("SSHPASS")}) + "\n")
scene = json.loads((here / "scene.json").read_text())
if scene.get("refused"):
    print("ssh: connect to host 127.0.0.1 port 2222: Connection refused", file=sys.stderr)
    sys.exit(255)
if scene["owner"] is None:
    print("Call failed: Could not get owner of name 'xyz.openbmc_project.bmcweb': no such name", file=sys.stderr)
    sys.exit(1)
print(json.dumps({"type": "s", "data": [scene["owner"]]}), flush=True)
deaf = scene.get("deaf", 0)  # monitor 還沒準備好時，前幾個記號會漏掉
for line in sys.stdin:
    mark = line.strip()
    if deaf:
        deaf -= 1
        continue
    if mark != "0":
        page = (here / "asked").read_text().splitlines()[-1]
        for message in scene["pages"].get(page, {}).get("messages", []):
            print(json.dumps(message))
    print(json.dumps({"type": "method_call", "sender": ":1.99", "cookie": 2, "destination": "xyz.openbmc_project.bmcweb",
                      "path": "/trace/" + mark, "interface": "org.freedesktop.DBus.Peer", "member": "Ping", "payload": {"type": "", "data": []}}), flush=True)
(here / "closed").touch()
"""


class Web(Bmc):
    """假的 bmcweb，連狀態碼一起照錄下來的回。順便記下剛被問了哪一頁，給假的 monitor 看。"""

    def do_GET(self):
        with open(self.server.dir / "asked", "a") as log:
            log.write(self.path + "\n")
        page = self.server.scene["pages"].get(self.path)
        if page == "hang":
            self.server.release.wait(30)
            self.close_connection = True
        elif self.headers.get("Authorization") != LOGIN:
            self.answer(401)
        elif page is None:
            self.answer(404)
        else:
            body = page["body"]
            self.answer(page["status"], body.encode() if isinstance(body, str) else json.dumps(body).encode())


class RedfishTrace(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.certs = Path(tempfile.mkdtemp())
        cls.addClassCleanup(shutil.rmtree, cls.certs)
        subprocess.run(["openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1", "-nodes",
                        "-subj", "/CN=testhost", "-days", "2", "-keyout", cls.certs / "key", "-out", cls.certs / "cert"],
                       check=True, capture_output=True)

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir)
        (self.dir / "bin").mkdir()
        (self.dir / "bin/sshpass").write_text(SSHPASS)
        (self.dir / "bin/sshpass").chmod(0o755)
        self.scene = copy.deepcopy(RECORDED["normal"])
        self.web = Server(("127.0.0.1", 0), Web)
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(self.certs / "cert", self.certs / "key")
        self.web.socket = context.wrap_socket(self.web.socket, server_side=True)
        self.web.release = threading.Event()
        self.web.dir = self.dir
        threading.Thread(target=self.web.serve_forever, args=(0.02,), daemon=True).start()
        self.addCleanup(self.web.server_close)
        self.addCleanup(self.web.shutdown)
        self.addCleanup(self.web.release.set)

    def trace(self, *args, path=None, **env):
        self.web.scene = self.scene
        (self.dir / "scene.json").write_text(json.dumps(self.scene))
        mine = {name: value for name, value in os.environ.items() if name not in ("BMC_PASSWORD", "SSHPASS")}
        env = {**mine, "PATH": path or f"{self.dir / 'bin'}:{os.environ['PATH']}", "FAKE_DIR": str(self.dir), **env}
        began = time.monotonic()
        done = subprocess.run([sys.executable, TOOL, "--https-port", str(self.web.server_port), *args],
                              env=env, text=True, capture_output=True, timeout=40)
        self.seconds = time.monotonic() - began
        self.out, self.err = done.stdout, done.stderr
        self.assertNotIn("Traceback", self.err)
        return done.returncode

    def verdicts(self):
        """欄位 → 判斷。一行是「判斷  欄位  Redfish 的值 ...」"""
        return {words[1]: words[0] for words in (line.split() for line in self.out.splitlines())
                if words and words[0] in ("相符", "不同", "問不到")}

    def stopped(self, name, *pages):
        """換成停掉一個 daemon 之後錄的樣子。沒有錄到的頁面，用正常的。"""
        scene = RECORDED["stop " + name]
        self.scene["pages"].update({page: copy.deepcopy(scene["pages"][page]) for page in pages})

    def asked(self, page, row):
        """這一頁裡，bmcweb 對 row 的每一次提問和得到的回答。"""
        service, path, interface, name = row.split()
        messages = self.scene["pages"][page]["messages"]
        for question in messages:
            if (question.get("destination"), question.get("path")) == (service, path) and question["payload"]["data"] in ([interface, name], [interface]):
                yield question, next(m for m in messages if m.get("reply_cookie") == question["cookie"])

    def set_property(self, page, row, value):
        """把 bmcweb 聽到的值換掉。"""
        replies = [reply["payload"]["data"] for question, reply in self.asked(page, row)]
        self.assertTrue(replies)
        for data in replies:
            box = data[0] if "type" in data[0] else data[0][row.split()[-1]]  # 要一整組的時候，多包一層
            box["data"] = value

    # --- 錄下來的真實狀態 ---

    def test_all_fields_match(self):
        self.assertEqual(self.trace(), 0, self.out + self.err)
        verdicts = self.verdicts()
        self.assertEqual(set(verdicts.values()), {"相符"})
        self.assertGreaterEqual(len(verdicts), 5)  # ROADMAP 要五個以上
        for name in ("Systems.PowerState", "Chassis.PowerState", "Managers.LastResetTime", "Systems.PowerRestorePolicy",
                     "AccountService.MinPasswordLength", "EthernetInterfaces.MACAddress", "FirmwareInventory.Version"):
            self.assertIn(name, verdicts)

    def test_every_field_comes_from_a_different_daemon(self):
        self.assertEqual(self.trace("-v"), 0, self.err)
        services = re.findall(r"busctl get-property (\S+)", self.out)
        self.assertEqual(len(set(services)), len(services))
        self.assertEqual(len(services), len(self.verdicts()))

    def test_verbose_shows_the_command_and_the_line(self):
        self.trace("-v")
        copied = re.search(r"busctl get-property .*?\\\n.*", self.out)[0]  # 兩行一起貼上，shell 會接成一行
        self.assertEqual(" ".join(copied.replace("\\\n", "").split()), f"busctl get-property {HOST}")
        self.assertRegex(self.out, r"https://github\.com/openbmc/bmcweb/blob/[0-9a-f]{40}/redfish-core/lib/systems\.hpp#L\d+")

    # --- 換一塊板子，Step 15 ---

    def other_board(self):
        """evb-ast2600 和 learn-board 的樣子（2026-12-25 在 QEMU 上看到的）：機殼的名稱由 entity-manager 給，
        韌體改由 Software.Manager 管，其他都相同。"""
        text = json.dumps(self.scene).replace(X + "Software.BMC.Updater", X + "Software.Manager")
        self.scene = json.loads(text.replace(CHASSIS, "/redfish/v1/Chassis/QEMU_Board"))
        self.scene["pages"]["/redfish/v1/Chassis"] = {
            "status": 200, "body": {"Members": [{"@odata.id": "/redfish/v1/Chassis/QEMU_Board"}]}, "messages": []}

    def test_other_board(self):
        self.other_board()
        self.assertEqual(self.trace("-v"), 0, self.out + self.err)
        self.assertEqual(set(self.verdicts().values()), {"相符"})
        self.assertIn(f"busctl get-property {X}Software.Manager /xyz/openbmc_project/software/", self.out)

    def test_other_board_still_compares(self):
        self.other_board()
        self.set_property("/redfish/v1/Chassis/QEMU_Board", POWER, X + "State.Chassis.PowerState.On")
        self.assertEqual(self.trace(), 1, self.out)
        self.assertEqual(self.verdicts()["Chassis.PowerState"], "不同")

    def test_no_chassis_at_all(self):
        # 板子的身分讀不到時，機殼的清單是空的
        self.other_board()
        self.scene["pages"]["/redfish/v1/Chassis"]["body"]["Members"] = []
        self.assertEqual(self.trace(), 2, self.out)
        verdicts = self.verdicts()
        self.assertEqual(verdicts.pop("Chassis.PowerState"), "問不到")
        self.assertEqual(set(verdicts.values()), {"相符"})

    def test_first_chassis_is_not_the_one(self):
        # 清單的第一個不一定是有電源狀態的那一個
        self.other_board()
        self.scene["pages"]["/redfish/v1/Chassis"]["body"]["Members"].insert(0, {"@odata.id": "/redfish/v1/Chassis/Fan_Board"})
        self.scene["pages"]["/redfish/v1/Chassis/Fan_Board"] = {"status": 200, "body": {}, "messages": []}
        self.assertEqual(self.trace(), 0, self.out + self.err)

    # --- 停掉一個 daemon，都是錄下來的 ---

    def test_host_daemon_stopped(self):
        self.stopped("State.Host", SYSTEM)
        self.assertEqual(self.scene["pages"][SYSTEM]["status"], 200)  # 頁面照樣成功，只是少一個欄位
        self.assertEqual(self.trace(), 2, self.out)
        verdicts = self.verdicts()
        self.assertEqual(verdicts.pop("Systems.PowerState"), "問不到")
        self.assertEqual(set(verdicts.values()), {"相符"})

    def test_settings_daemon_stopped_breaks_the_whole_page(self):
        self.stopped("Settings", SYSTEM)
        self.assertEqual(self.scene["pages"][SYSTEM]["status"], 500)
        self.assertEqual(self.trace(), 2, self.out)
        verdicts = self.verdicts()
        self.assertEqual(verdicts.pop("Systems.PowerRestorePolicy"), "問不到")
        self.assertEqual(set(verdicts.values()), {"相符"})  # 500 的內容裡還有 PowerState，照比
        self.assertRegex(self.out, r"相符 +Systems\.PowerState.*500")

    def test_network_daemon_stopped(self):
        page = MANAGER + "/EthernetInterfaces/eth0"
        self.stopped("Network", page)
        self.assertEqual(self.trace(), 2, self.out)
        self.assertRegex(self.out, r"問不到 +EthernetInterfaces\.MACAddress.*404")

    def test_firmware_daemon_stopped(self):
        page = f"{FIRMWARE}/3f02c098"
        self.stopped("Software.BMC.Updater", page)
        self.assertEqual(self.trace("-v"), 2, self.out)
        self.assertRegex(self.out, r"問不到 +FirmwareInventory\.Version.*404")

    def test_user_daemon_stopped_breaks_every_page(self):
        # 每一次登入，bmcweb 都要問它這個帳號是誰，所以連首頁都是 500
        broken = RECORDED["stop User.Manager"]["pages"]["/redfish/v1"]
        self.assertEqual((broken["status"], broken["body"]), (500, ""))
        self.scene["pages"] = {page: copy.deepcopy(broken) for page in self.scene["pages"]}
        self.assertEqual(self.trace(), 2, self.out)
        self.assertEqual(set(self.verdicts().values()), {"問不到"})
        self.assertEqual(len(self.verdicts()), 7)

    # --- 換算。D-Bus 的值照 phosphor-dbus-interfaces 的 YAML，Redfish 的值照 DMTF 的 schema ---

    def check(self, row, page, key, pairs):
        for value, expected in pairs:
            with self.subTest(value=value):
                self.set_property(page, row, value)
                self.scene["pages"][page]["body"][key] = expected
                self.assertEqual(self.trace(), 0, self.out)
                self.scene["pages"][page]["body"][key] = "Paused"
                self.assertEqual(self.trace(), 1, self.out)

    def test_host_states(self):
        self.check(HOST, SYSTEM, "PowerState", [(f"{X}State.Host.HostState.{value}", expected) for value, expected in (
            ("Off", "Off"), ("Running", "On"), ("Quiesced", "On"), ("DiagnosticMode", "On"), ("Standby", "Off"),
            ("TransitioningToRunning", "PoweringOn"), ("TransitioningToOff", "PoweringOff"))])

    def test_chassis_states(self):
        self.check(POWER, CHASSIS, "PowerState", [(f"{X}State.Chassis.PowerState.{value}", expected) for value, expected in (
            ("Off", "Off"), ("On", "On"), ("TransitioningToOn", "PoweringOn"), ("TransitioningToOff", "PoweringOff"))])

    def test_restore_policies(self):
        self.check(POLICY, SYSTEM, "PowerRestorePolicy", [(f"{X}Control.Power.RestorePolicy.Policy.{value}", expected) for value, expected in (
            ("AlwaysOn", "AlwaysOn"), ("AlwaysOff", "AlwaysOff"), ("Restore", "LastState"), ("None", "AlwaysOff"))])

    def test_reboot_time_drops_the_milliseconds(self):
        # 2026-12-22 的實測：D-Bus 是 1797950108000，Redfish 是 14:35:08。不滿一秒的直接捨去
        self.check(REBOOT, MANAGER, "LastResetTime", [(1797950108000, "2026-12-22T14:35:08+00:00"),
                                                     (1797950108999, "2026-12-22T14:35:08+00:00"), (0, "1970-01-01T00:00:00+00:00")])

    def test_unknown_dbus_value_is_not_a_match(self):
        self.set_property(SYSTEM, HOST, f"{X}State.Host.HostState.Melting")
        self.assertEqual(self.trace(), 1, self.out)
        self.assertEqual(self.verdicts()["Systems.PowerState"], "不同")

    def test_number_and_text_are_different(self):
        self.scene["pages"]["/redfish/v1/AccountService"]["body"]["MinPasswordLength"] = "8"
        self.assertEqual(self.trace(), 1, self.out)

    # --- 值剛好一樣不算數，bmcweb 要真的問過那裡 ---

    def questions(self, page, member):
        return [m for m in self.scene["pages"][page]["messages"] if m["type"] == "method_call" and m["member"] == member]

    def test_same_value_but_never_asked(self):
        messages = self.scene["pages"][SYSTEM]["messages"]
        self.scene["pages"][SYSTEM]["messages"] = [m for m in messages if "CurrentHostState" not in json.dumps(m)]
        self.assertEqual(self.trace(), 1, self.out)
        self.assertRegex(self.out, r"不同 +Systems\.PowerState.*沒有問")

    def test_asked_another_service_object_or_property(self):
        for key, value in (("destination", X + "State.Other"), ("path", "/xyz/openbmc_project/state/host1"),
                           ("payload", {"type": "ss", "data": [X + "State.Host", "RequestedHostTransition"]}),
                           ("payload", {"type": "ss", "data": [X + "State.Other", "CurrentHostState"]}), ("member", "Set")):
            with self.subTest(key=key):
                self.scene = copy.deepcopy(RECORDED["normal"])
                question, = [m for m in self.questions(SYSTEM, "Get") if m["payload"]["data"][1] == "CurrentHostState"]
                question[key] = value
                self.assertEqual(self.trace(), 1, self.out)

    def test_somebody_else_asking_does_not_count(self):
        question, = [m for m in self.questions(SYSTEM, "Get") if m["payload"]["data"][1] == "CurrentHostState"]
        question["sender"] = ":1.77"
        self.assertEqual(self.trace(), 1, self.out)

    def test_asking_for_all_properties_counts_only_for_that_interface(self):
        question, = [m for m in self.questions("/redfish/v1/AccountService", "GetAll")]
        question["payload"]["data"] = [X + "User.Manager"]
        self.assertEqual(self.trace(), 1, self.out)

    def test_managed_objects_must_be_asked_above_the_object(self):
        question, = self.questions(MANAGER + "/EthernetInterfaces/eth0", "GetManagedObjects")
        question["path"] = "/xyz/openbmc_project/net"  # 開頭的字一樣，但不是上層
        self.assertEqual(self.trace(), 1, self.out)

    # --- 只看一頁：bmcweb 為了它問了誰 ---

    def test_page_lists_every_question(self):
        self.assertEqual(self.trace(SYSTEM), 0, self.err)
        self.assertIn(f"Get {HOST} = {X}State.Host.HostState.Off", self.out)
        self.assertIn(f"GetSubTree {X}ObjectMapper ", self.out)
        self.assertRegex(self.out, rf"GetAll {re.escape(X)}Watchdog \S+ \S+ 失敗：\S+")  # 沒有這個服務，問了也沒有
        owner = self.scene["owner"]
        asked = [m for m in self.scene["pages"][SYSTEM]["messages"] if m["type"] == "method_call" and m["sender"] == owner]
        self.assertIn(f"問了 {len(asked)} 次", self.out)
        self.assertEqual(len([line for line in self.out.splitlines() if line.startswith("  ")]), len(asked))
        self.assertLess(max(map(len, self.out.splitlines())), 300)  # 很長的回答要縮短

    def test_page_that_reads_a_file_asks_nobody(self):
        self.assertEqual(self.trace(SYSTEM + "/LogServices/EventLog/Entries"), 0, self.err)
        self.assertNotIn("Logging", self.out)

    def test_page_with_an_error_still_shows_the_questions(self):
        page = MANAGER + "/EthernetInterfaces/eth0"
        self.stopped("Network", page)
        self.assertEqual(self.trace(page), 2)
        self.assertRegex(self.out, rf"GetManagedObjects {re.escape(X)}Network .*失敗")
        self.assertIn("404", self.out)

    def test_page_must_be_a_path(self):
        self.assertEqual(self.trace("https://example.invalid/redfish/v1"), 2)
        self.assertIn("要給 BMC 上的路徑", self.err)

    # --- 問不到 ---

    def test_monitor_that_starts_late(self):
        self.scene["deaf"] = 2
        self.assertEqual(self.trace(), 0, self.out + self.err)

    def test_monitor_is_told_to_stop(self):
        self.trace()
        self.assertTrue((self.dir / "closed").exists())

    def test_wrong_password(self):
        self.assertEqual(self.trace(BMC_PASSWORD="wrong"), 2)
        self.assertIn("帳號或密碼不對", self.err)

    def test_dbus_fails_but_redfish_has_a_value(self):
        # 值是從別的地方來的，不能算相符
        for question, reply in self.asked(SYSTEM, HOST):
            reply.update(type="error", error_name="org.freedesktop.DBus.Error.ServiceUnknown")
        self.assertEqual(self.trace(), 2, self.out)
        self.assertRegex(self.out, r"問不到 +Systems\.PowerState +Off .*D-Bus：ServiceUnknown")

    def test_dbus_answers_without_the_property(self):
        row = f"{X}User.Manager /xyz/openbmc_project/user {X}User.AccountPolicy MinPasswordLength"
        for question, reply in self.asked("/redfish/v1/AccountService", row):
            del reply["payload"]["data"][0]["MinPasswordLength"]
        self.assertEqual(self.trace(), 2, self.out)
        self.assertRegex(self.out, r"問不到 +AccountService\.MinPasswordLength .*回答裡沒有這個 property")

    def test_never_answered(self):
        messages = self.scene["pages"][SYSTEM]["messages"]
        for question, reply in list(self.asked(SYSTEM, HOST)):
            messages.remove(reply)
        self.assertEqual(self.trace(), 2, self.out)
        self.assertRegex(self.out, r"問不到 +Systems\.PowerState .*沒有回答")

    def test_first_try_fails_and_the_second_works(self):
        messages = self.scene["pages"][SYSTEM]["messages"]
        question, reply = next(self.asked(SYSTEM, HOST))
        messages[:0] = [{**question, "cookie": 90001},
                        {**reply, "type": "error", "reply_cookie": 90001, "error_name": "org.freedesktop.DBus.Error.NoReply"}]
        self.assertEqual(self.trace(), 0, self.out)

    def test_picks_the_right_object_out_of_many(self):
        # GetManagedObjects 一次拿回所有網路卡。別張卡排在前面，不能拿錯
        for message in self.scene["pages"][MANAGER + "/EthernetInterfaces/eth0"]["messages"]:
            if "payload" in message and "/xyz/openbmc_project/network/eth0" in str(message["payload"].get("data")) and "reply_cookie" in message:
                objects, = message["payload"]["data"]
                other = json.loads(json.dumps(objects["/xyz/openbmc_project/network/eth0"]).replace('"data": "', '"data": "x'))
                message["payload"]["data"] = [{"/xyz/openbmc_project/network/eth9": other, **objects}]
                break
        else:
            self.fail("錄音裡沒有 GetManagedObjects 的回答")
        self.assertEqual(self.trace(), 0, self.out)

    def test_every_page_is_fetched_once(self):
        self.trace()
        pages = (self.dir / "asked").read_text().split()
        self.assertEqual(len(pages), len(set(pages)), pages)

    def test_compares_with_what_bmcweb_heard(self):
        # 值可能在 bmcweb 回答完的下一刻就變了，例如 Step 3 的「開、失敗、關」。
        # 所以不能自己再讀一次來比，連線到 BMC 只能是為了錄音
        self.assertEqual(self.trace("-v"), 0, self.out)
        calls = [json.loads(line)["args"][-1] for line in (self.dir / "ssh.args").read_text().splitlines()]
        self.assertEqual(len(calls), 1)
        self.assertIn("monitor", calls[0])
        self.assertIn(f"→ {X}State.Host.HostState.Off", self.out)

    def test_ssh_refused(self):
        self.scene["refused"] = True
        self.assertEqual(self.trace(), 2)
        self.assertIn("Connection refused", self.err)

    def test_password_is_not_on_the_command_line(self):
        self.trace()
        calls = [json.loads(line) for line in (self.dir / "ssh.args").read_text().splitlines()]
        self.assertTrue(calls)
        for call in calls:
            self.assertEqual(call["password"], "0penBmc")
            self.assertNotIn("0penBmc", " ".join(call["args"]))

    def test_redfish_says_401(self):
        self.scene["pages"][SYSTEM] = {"status": 401, "body": "", "messages": []}
        self.assertEqual(self.trace(), 2)
        self.assertIn("401", self.out + self.err)

    def test_bmcweb_is_not_running(self):
        self.scene["owner"] = None
        self.assertEqual(self.trace(), 2)
        self.assertIn("no such name", self.err)

    def test_time_limit_covers_everything(self):
        self.scene["pages"][CHASSIS] = "hang"
        self.assertEqual(self.trace("-t", "2"), 2)
        self.assertIn(f"2 秒內沒有做完，停在 GET {CHASSIS}", self.err)
        self.assertLess(self.seconds, 6)
        self.scene = {**copy.deepcopy(RECORDED["normal"]), "deaf": 10 ** 6}
        self.assertEqual(self.trace("-t", "2"), 2)
        self.assertLess(self.seconds, 6)

    def test_missing_sshpass(self):
        empty = self.dir / "empty"
        empty.mkdir()
        self.assertEqual(self.trace(path=str(empty)), 2)
        self.assertIn("apt install sshpass", self.err)

    def test_nobody_listening(self):
        self.assertEqual(self.trace("--https-port", "1"), 2)

    def test_strange_firmware_id_never_reaches_the_shell(self):
        # -v 會把編號印在指令裡，讓人貼到 BMC 上執行，所以只收普通的字
        for name in ("x;reboot", "$(reboot)", "a b", "..", ""):
            with self.subTest(name=name):
                self.scene["pages"][FIRMWARE]["body"]["Members"] = [{"@odata.id": f"{FIRMWARE}/{name}"}]
                self.assertEqual(self.trace("-v"), 2)
                self.assertIn("沒有可以用的韌體編號", self.out)
                self.assertNotIn("reboot", (self.dir / "ssh.args").read_text() + self.out)
                self.assertEqual(sorted(self.verdicts().values()), ["問不到"] + ["相符"] * 6)

    def test_firmware_of_another_daemon_is_listed_first(self):
        # 有主機的機器，清單裡還有主機的韌體，由別的 daemon 管
        bmc = self.scene["pages"][f"{FIRMWARE}/3f02c098"]
        other = json.loads(json.dumps(bmc).replace(X + "Software.BMC.Updater", X + "Software.Host.Updater").replace("3f02c098", "aaaa1111"))
        other["body"]["Version"] = "host-1.0"
        self.scene["pages"][f"{FIRMWARE}/aaaa1111"] = other
        self.scene["pages"][FIRMWARE]["body"]["Members"].insert(0, {"@odata.id": f"{FIRMWARE}/aaaa1111"})
        self.assertEqual(self.trace("-v"), 0, self.out + self.err)
        self.assertIn(f"相符    FirmwareInventory.Version         {bmc['body']['Version']}", self.out)
        self.assertIn("/xyz/openbmc_project/software/3f02c098", self.out)
        self.assertNotIn("aaaa1111", self.out)

    def test_strange_members(self):
        for members in (None, "text", {"a": 1}, ["text", None, {}, {"@odata.id": None}]):
            with self.subTest(members=members):
                self.scene["pages"][FIRMWARE]["body"]["Members"] = members
                self.assertEqual(self.trace(), 2)
                self.assertEqual(self.verdicts()["FirmwareInventory.Version"], "問不到")

    def test_no_firmware_listed(self):
        self.scene["pages"][FIRMWARE]["body"]["Members"] = []
        self.assertEqual(self.trace(), 2)
        self.assertEqual(self.verdicts()["FirmwareInventory.Version"], "問不到")

    def test_usage(self):
        for args in (["-t", "0"], ["--ssh-port", "0"], ["a", "b"], ["--wat"]):
            with self.subTest(args=args):
                self.assertEqual(self.trace(*args), 2)

    # --- 追蹤表 ---

    def test_table_in_the_docs_is_the_one_the_tool_uses(self):
        done = subprocess.run([sys.executable, TOOL, "--table"], text=True, capture_output=True, check=True)
        self.assertIn(done.stdout.strip(), (ROOT / "docs/redfish-dbus.md").read_text())
        rows = [line for line in done.stdout.splitlines() if "/blob/" in line]
        self.assertGreaterEqual(len(rows), 5)
        for row in rows:
            self.assertRegex(row, r"/blob/[0-9a-f]{40}/redfish-core/lib/\w+\.hpp#L\d+")


if __name__ == "__main__":
    unittest.main()
