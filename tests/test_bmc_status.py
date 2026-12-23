#!/usr/bin/env python3
"""tools/bmc-status 的測試。用錄下來的 JSON 當假的 BMC，不需要 QEMU 和 ipmitool，幾秒跑完。

在 repo 根目錄執行：python3 tests/test_bmc_status.py
錄音在 tests/recorded/，是真的 Romulus 回的，一個字都沒改。真的開機由 scripts/accept-step03.sh 驗收。
"""
import base64
import copy
import json
import os
import shutil
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOOL = ROOT / "tools" / "bmc-status"
SYSTEM = "/redfish/v1/Systems/system"
CHASSIS = "/redfish/v1/Chassis/chassis"
LOGIN = "Basic " + base64.b64encode(b"root:0penBmc").decode()


def recorded(name):
    return json.loads((ROOT / f"tests/recorded/romulus-{name}.json").read_text())


class Bmc(BaseHTTPRequestHandler):
    """假的 bmcweb。server.pages 是「路徑 → 內容」，server.broken 是「路徑 → 要怎麼壞」。"""
    protocol_version = "HTTP/1.1"  # 和真的一樣，同一條連線可以問好幾頁
    wbufsize = -1  # 標頭和內容一次送出。分兩次的話，每一頁都要多等 40 毫秒

    def do_GET(self):
        self.server.asked.append(self.path)
        broken = self.server.broken.get(self.path)
        if broken == "hang":
            self.server.release.wait(30)
            self.close_connection = True
            return
        if broken == "slow":
            time.sleep(0.8)
        if broken == "drip":  # 一直有在送，只是很慢，送不完
            self.send_response(200)
            self.send_header("Content-Length", "100")
            self.end_headers()
            for _ in range(100):
                self.wfile.write(b" ")
                self.wfile.flush()
                if self.server.release.wait(0.3):
                    break
            self.close_connection = True
            return
        # 真的 bmcweb 只有 ServiceRoot 不用登入
        if self.path != "/redfish/v1" and self.headers.get("Authorization") != LOGIN:
            return self.answer(401)
        if isinstance(broken, int):
            return self.answer(broken)
        if isinstance(broken, bytes):
            return self.answer(200, broken)
        page = self.server.pages.get(self.path)
        self.answer(404) if page is None else self.answer(200, json.dumps(page).encode())

    def answer(self, status, body=b""):
        self.send_response(status)
        self.send_header("Content-Length", str(len(body)))
        if status == 302:
            self.send_header("Location", "https://example.invalid/")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):
        pass  # 工具等不及先掛斷時，這裡會有 BrokenPipeError，是預期中的


class BmcStatus(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.certs = Path(tempfile.mkdtemp())
        cls.addClassCleanup(shutil.rmtree, cls.certs)
        # BMC 出廠時用的也是自己簽的憑證
        subprocess.run(["openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1", "-nodes",
                        "-subj", "/CN=testhost", "-days", "2", "-keyout", cls.certs / "key", "-out", cls.certs / "cert"],
                       check=True, capture_output=True)

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir)
        self.bmc = Server(("127.0.0.1", 0), Bmc)
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(self.certs / "cert", self.certs / "key")
        self.bmc.socket = context.wrap_socket(self.bmc.socket, server_side=True)
        self.bmc.release = threading.Event()
        self.bmc.asked, self.bmc.broken = [], {}
        self.bmc.pages = recorded("off")["redfish"]
        threading.Thread(target=self.bmc.serve_forever, args=(0.02,), daemon=True).start()
        self.addCleanup(self.bmc.server_close)
        self.addCleanup(self.bmc.shutdown)
        self.addCleanup(self.bmc.release.set)

    def ask(self, *args, ipmi="off", path=f"{ROOT / 'tests/fakes'}:{os.environ['PATH']}", **env):
        # 你的 shell 裡可能設了別台 BMC 的密碼，不能影響測試
        mine = {name: value for name, value in os.environ.items() if name != "BMC_PASSWORD"}
        env = {**mine, "PATH": path, "FAKE_DIR": str(self.dir), "FAKE_IPMI": ipmi, **env}
        began = time.monotonic()
        done = subprocess.run([sys.executable, TOOL, "--https-port", str(self.bmc.server_port), *args],
                              env=env, text=True, capture_output=True, timeout=20)
        self.seconds = time.monotonic() - began
        self.out, self.err = done.stdout, done.stderr
        self.assertNotIn("Traceback", self.err)
        return done.returncode

    # --- 錄下來的真實狀態 ---

    def test_both_say_off(self):
        self.assertEqual(self.ask(ipmi="off"), 0, self.err)
        self.assertIn("一致", self.out)
        self.assertIn(SYSTEM, self.out)
        self.assertIn(CHASSIS, self.out)

    def test_host_quiesced_while_chassis_is_off(self):
        # 真的發生過：開機失敗之後，Redfish 說主機 On，機殼其實沒電
        self.bmc.pages = recorded("quiesced")["redfish"]
        self.assertEqual(self.ask(ipmi="off"), 1, self.err)
        self.assertIn("不一致", self.out)
        self.assertIn("Quiesced", self.out)

    # --- 其他狀態。PowerState 的值照 bmcweb 的 systems.hpp 和 chassis.hpp ---

    def test_every_combination(self):
        words = ("On", "Off", "PoweringOn", "PoweringOff")
        same = {("On", "On", "on"), ("Off", "Off", "off")}
        for system in words:
            for chassis in words:
                for ipmi in ("on", "off"):
                    with self.subTest(system=system, chassis=chassis, ipmi=ipmi):
                        self.bmc.pages[SYSTEM]["PowerState"] = system
                        self.bmc.pages[CHASSIS]["PowerState"] = chassis
                        self.assertEqual(self.ask(ipmi=ipmi), 0 if (system, chassis, ipmi) in same else 1, self.err)

    def test_says_when_power_is_changing(self):
        self.bmc.pages[SYSTEM]["PowerState"] = "PoweringOn"
        self.assertEqual(self.ask(), 1)
        self.assertIn("切換", self.out)

    # --- 不寫死路徑 ---

    def test_follows_links_instead_of_guessing_paths(self):
        # 同一份資料，除了 /redfish/v1 以外的路徑全部換掉
        text = json.dumps(self.bmc.pages)
        for old, new in (("Systems/system", "Nodes/7"), ("v1/Systems", "v1/Nodes"), ("Chassis/chassis", "Boxes/a")):
            text = text.replace(old, new)
        self.bmc.pages = json.loads(text)
        self.assertEqual(self.ask(), 0, self.err)
        self.assertEqual(self.bmc.asked, ["/redfish/v1", "/redfish/v1/Nodes", "/redfish/v1/Nodes/7", "/redfish/v1/Boxes/a"])

    def test_verbose_shows_the_way(self):
        self.assertEqual(self.ask("-v"), 0)
        for path in self.bmc.pages:
            self.assertIn(f"GET {path} ", self.err)

    # --- Redfish 問不到：結束碼 2，不能說成「不一致」 ---

    def assert_no_answer(self, *words, **kwargs):
        self.assertEqual(self.ask("-t", "1", **kwargs), 2, self.out)
        for word in words:
            self.assertIn(word, self.err)
        self.assertNotIn("一致", self.out)
        self.assertLess(self.seconds, 5)

    def test_wrong_password(self):
        self.assert_no_answer("Redfish", "401", "密碼", BMC_PASSWORD="wrong")

    def test_redfish_timeout(self):
        for path in self.bmc.pages:
            with self.subTest(path=path):
                self.bmc.broken = {path: "hang"}
                self.assert_no_answer("Redfish", "1 秒", path)

    def test_time_limit_covers_all_requests_together(self):
        # 第一頁花掉 0.8 秒，第二頁就只剩 0.2 秒可以等，不是重新給 1 秒
        self.bmc.broken = {"/redfish/v1": "slow", "/redfish/v1/Systems": "hang"}
        self.assert_no_answer("Redfish", "1 秒", "/redfish/v1/Systems")
        self.assertLess(self.seconds, 1.6)

    def test_time_limit_when_the_answer_keeps_trickling_in(self):
        # 每隔 0.3 秒來一個 byte：只設 socket 的 timeout 的話，每來一個就重新計時，永遠等不到逾時
        self.bmc.broken = {"/redfish/v1/Systems": "drip"}
        self.assert_no_answer("Redfish", "1 秒", "/redfish/v1/Systems")
        self.assertLess(self.seconds, 1.6)

    def test_redfish_not_listening(self):
        self.assertEqual(self.ask("--https-port", "1"), 2)
        self.assertIn("Redfish", self.err)
        self.assertIn("連不上", self.err)

    def test_redfish_errors(self):
        for broken, word in ((404, "404"), (500, "500"), (302, "302"), (b"<html>", "JSON"), (b"[1]", "JSON"), (b"\xff", "JSON")):
            with self.subTest(broken=broken):
                self.bmc.broken = {SYSTEM: broken}
                self.assert_no_answer("Redfish", word, SYSTEM)

    def test_missing_fields(self):
        original = self.bmc.pages
        for path, *keys in (("/redfish/v1", "Systems"), ("/redfish/v1", "Systems", "@odata.id"),
                            ("/redfish/v1/Systems", "Members"), ("/redfish/v1/Systems", "Members", 0, "@odata.id"),
                            (SYSTEM, "PowerState"), (SYSTEM, "Links"), (SYSTEM, "Links", "Chassis"), (CHASSIS, "PowerState")):
            with self.subTest(path=path, keys=keys):
                self.bmc.pages = copy.deepcopy(original)
                place = self.bmc.pages[path]
                for key in keys[:-1]:
                    place = place[key]
                del place[keys[-1]]
                self.assert_no_answer("Redfish", path, str(keys[-1]))

    def test_null_and_wrong_types(self):
        original = self.bmc.pages
        for path, key, value in ((SYSTEM, "PowerState", None), (SYSTEM, "PowerState", 1), ("/redfish/v1", "Systems", "x"),
                                 ("/redfish/v1/Systems", "Members", {}), ("/redfish/v1/Systems", "Members", [7])):
            with self.subTest(key=key, value=value):
                self.bmc.pages = {**original, path: {**original[path], key: value}}
                self.assert_no_answer("Redfish", path, key)

    def test_missing_status_is_fine(self):
        # Status 只是印出來給人看，沒有它也能比
        del self.bmc.pages[SYSTEM]["Status"]
        self.assertEqual(self.ask(), 0, self.err)
        self.assertIn("一致", self.out)

    def test_needs_exactly_one_system(self):
        members = self.bmc.pages["/redfish/v1/Systems"]["Members"]
        for count in (0, 2):
            with self.subTest(count=count):
                self.bmc.pages["/redfish/v1/Systems"]["Members"] = members * count
                self.assert_no_answer("Redfish", f"{count} 個")

    def test_never_sends_the_password_elsewhere(self):
        # BMC 回的連結只能是它自己的路徑。指到別台時，不能把密碼帶過去
        for link in ("https://example.invalid/x", "//example.invalid/x"):
            with self.subTest(link=link):
                self.bmc.pages["/redfish/v1"]["Systems"]["@odata.id"] = link
                self.bmc.asked.clear()
                self.assert_no_answer("Redfish", link)
                self.assertEqual(self.bmc.asked, ["/redfish/v1"])

    def test_link_that_cannot_be_a_url(self):
        for path in ("/redfish/v1/系統", "/redfish/v1/two words"):
            with self.subTest(path=path):
                self.bmc.pages["/redfish/v1"]["Systems"]["@odata.id"] = path
                self.assert_no_answer("Redfish", path)

    # --- IPMI 問不到 ---

    def test_ipmi_denied(self):
        self.assert_no_answer("IPMI", "Unable to establish IPMI v2 / RMCP+ session", ipmi="denied")

    def test_ipmi_timeout(self):
        self.assert_no_answer("IPMI", "1 秒", ipmi="hang")

    def test_ipmi_garbage(self):
        self.assert_no_answer("IPMI", "maybe", ipmi="garbage")

    def test_ipmitool_not_installed(self):
        self.assert_no_answer("ipmitool", "apt install", path=str(self.dir))

    def test_one_side_failing_still_shows_the_other(self):
        self.assert_no_answer("IPMI", ipmi="denied")
        self.assertIn(SYSTEM, self.out)
        self.bmc.broken = {"/redfish/v1/Systems": 500}
        self.assert_no_answer("Redfish")
        self.assertIn("IPMI", self.out)
        self.assertIn("off", self.out)

    # --- 怎麼呼叫 ipmitool ---

    def test_ipmitool_arguments(self):
        self.assertEqual(self.ask("-H", "127.0.0.1", "--ipmi-port", "2624", "-U", "root"), 0, self.err)
        args = (self.dir / "ipmi.args").read_text().split()
        self.assertEqual(args, "-I lanplus -C 17 -H 127.0.0.1 -p 2624 -U root -E chassis power status".split())
        self.assertEqual((self.dir / "ipmi.password").read_text(), "0penBmc\n")

    def test_password_wins_over_the_ones_already_in_the_shell(self):
        # ipmitool -E 會先看 IPMITOOL_PASSWORD，再看 IPMI_PASSWORD
        self.assertEqual(self.ask(IPMITOOL_PASSWORD="other", IPMI_PASSWORD="other"), 0, self.err)
        self.assertEqual((self.dir / "ipmi.password").read_text(), "0penBmc\n")

    def test_password_is_not_on_the_command_line(self):
        # 命令列的參數，同一台電腦上的人用 ps 就看得到
        self.assertEqual(self.ask(), 0)
        self.assertNotIn("0penBmc", (self.dir / "ipmi.args").read_text())

    # --- 用法 ---

    def test_usage_errors_are_2(self):
        for args in (["-t", "0"], ["-t", "x"], ["-t", "nan"], ["-t", "1e12"], ["--ipmi-port", "0"],
                     ["--https-port", "65536"], ["--nope"], ["extra"]):
            with self.subTest(args=args):
                self.assertEqual(self.ask(*args), 2)
                self.assertEqual(self.bmc.asked, [])

    def test_bad_host_is_2(self):
        for host in ("127.0.0.1 ", "a..b", ""):
            with self.subTest(host=host):
                self.assertEqual(self.ask("-H", host, ipmi="denied"), 2, self.out)
                self.assertIn("Redfish", self.err)

    def test_a_bug_in_the_tool_is_not_a_mismatch(self):
        # Python 沒接住的例外，結束碼預設是 1，正好是「不一致」。用一個寫不進去的 stdout 製造意外
        env = {**os.environ, "PATH": f"{ROOT / 'tests/fakes'}:{os.environ['PATH']}", "FAKE_DIR": str(self.dir), "FAKE_IPMI": "off"}
        with open("/dev/full", "w") as full:
            done = subprocess.run([sys.executable, "-u", TOOL, "--https-port", str(self.bmc.server_port)], env=env,
                                  stdout=full, stderr=subprocess.PIPE, timeout=20)
        self.assertEqual(done.returncode, 2)


if __name__ == "__main__":
    unittest.main()
