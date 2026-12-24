#!/usr/bin/env python3
"""tools/sensor-path 的測試。用假的 QEMU、BMC 和 bmcweb，不需要 image，約半分鐘。

在 repo 根目錄執行：python3 tests/test_sensor_path.py
真的開機由 scripts/accept-step08.sh 驗收。
"""
import json
import os
import re
import shutil
import socket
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
TOOL = ROOT / "tools/sensor-path"
SENSOR = "/redfish/v1/Chassis/QEMU_Board/Sensors/temperature_QEMU_Temp"

# 假的感測器，QEMU、BMC、Redfish 都問它。照真的做：
#   QEMU 的 tmp105.c   存成 1/256 度，除法往 0 捨去
#   kernel 的 lm75.c   照型號決定看最高的幾個 bit，往下捨去，再換成千分之一度，又往下捨去一次。
#                      LM75 是 9 個 bit，0.5 度一格；TMP75 和 TMP105 是 12 個，0.0625 度一格
# scene.json 的 delay 是每一層晚幾秒才看到新的值，broken 是「哪一層 → 怎麼壞」
BOARD = r'''
import json, os, time
from pathlib import Path
SCENE = Path(os.environ["FAKE_DIR"]) / "scene.json"
def scene():
    while True:
        try:
            return json.loads(SCENE.read_text())
        except ValueError:  # 剛好寫到一半
            time.sleep(0.001)
def raw(millidegrees):
    return int(millidegrees * 256 / 1000)
def degrees(layer):
    s = scene()
    seen = s["new"] if time.time() - s["at"] >= s["delay"].get(layer, 0) else s["old"]
    bits = s["bits"]
    return ((seen >> (16 - bits)) * 1000 >> (bits - 8)) / 1000
'''

# 假的 sshpass：一直開著，讀到一行就回一行
SSHPASS = "#!/usr/bin/env python3\nimport sys" + BOARD + r'''
with open(SCENE.parent / "ssh.args", "a") as log:
    log.write(json.dumps({"args": sys.argv[1:], "password": os.environ.get("SSHPASS")}) + "\n")
time.sleep(scene()["broken"].get("login", 0))  # 登入要多久
layer = "dbus" if "busctl" in sys.argv[-1] else "sysfs"
if scene()["broken"].get("ssh"):
    print("ssh: connect to host 127.0.0.1 port 2222: Connection refused", file=sys.stderr)
    sys.exit(255)
old = 0  # 改了溫度之後，回答過幾次
for _ in sys.stdin:
    broken = scene()["broken"].get(layer)
    if broken == "hang" or broken == "hang later" and scene()["new"]:
        time.sleep(30)
    if broken == "hang after old" and scene()["new"]:
        if old:
            time.sleep(30)
        old += 1
    value = degrees(layer) + (broken if isinstance(broken, float) else 0)
    if broken == "missing" or time.time() < scene()["ready"]:
        print("cat: can't open '/sys/bus/i2c/devices/8-004d/hwmon/hwmon*/temp1_input': No such file or directory" if layer == "sysfs"
              else "Failed to get property Value on interface xyz.openbmc_project.Sensor.Value: Unknown object", flush=True)
    elif broken == "nan":
        print("d nan", flush=True)
    elif layer == "sysfs":
        print(round(value * 1000), flush=True)
    else:
        print(f"d {value:g}", flush=True)
'''

exec(BOARD.replace('os.environ["FAKE_DIR"]', '"/nowhere"'))  # 這裡也要用 raw()


class Web(Bmc):
    def do_GET(self):
        if self.headers.get("Authorization") != LOGIN:
            return self.answer(401)
        broken = self.server.scene()["broken"].get("redfish")
        if self.path != SENSOR or broken == "missing" or time.time() < self.server.scene()["ready"]:
            return self.answer(404)
        value = None if broken == "null" else self.server.degrees("redfish") + (broken if isinstance(broken, float) else 0)
        if broken == "list":
            return self.answer(200, b"[]")
        self.answer(200, json.dumps({"Id": "temperature_QEMU_Temp", "Reading": value, "ReadingUnits": "Cel"}).encode())


class Qemu(threading.Thread):
    """假的 QEMU 控制 socket，照 QMP 的規格：先打招呼，要先送 qmp_capabilities，中間會夾雜事件。"""

    def __init__(self, test):
        super().__init__(daemon=True)
        self.test, self.sensors, self.nonsense = test, ["device[19]"], False
        self.busy = False
        self.listener = socket.socket(socket.AF_UNIX)
        self.listener.bind(str(test.dir / "qmp"))
        self.listener.listen()
        self.start()

    def run(self):
        while True:
            try:
                connection, _ = self.listener.accept()
            except OSError:
                return
            stream = connection.makefile("rw")

            def say(**message):
                stream.write(json.dumps(message) + "\r\n")
                stream.flush()
            if self.busy:
                time.sleep(30)
            say(QMP={"version": {"qemu": {"major": 8}}, "capabilities": []})
            ready = False
            for line in stream:
                request = json.loads(line)
                command, arguments = request["execute"], request.get("arguments", {})
                if not ready and command != "qmp_capabilities":
                    say(error={"class": "CommandNotFound", "desc": "Expecting capabilities negotiation"})
                    continue
                ready = True
                say(event="RTC_CHANGE", data={"offset": 0}, timestamp={"seconds": 0, "microseconds": 0})
                try:
                    say(**{"return": self.answer(command, **arguments)})
                except ValueError as error:
                    say(error={"class": "GenericError", "desc": str(error)})

    def answer(self, command, path="", property="", value=None):
        scene = self.test.scene
        if command == "qmp_capabilities":
            return {}
        if command == "qom-list":
            assert path == "/machine/unattached"
            return [{"name": "device[18]", "type": "child<smbus-eeprom>"}, {"name": "type", "type": "string"},
                    *({"name": name, "type": "child<tmp105>"} for name in self.sensors)]
        assert path == "/machine/unattached/device[19]" and property == "temperature", (path, property)
        if command == "qom-get":
            return "hot" if self.nonsense else int(scene["new"] * 1000 / 256)
        assert command == "qom-set" and isinstance(value, int)
        if not -128000 <= value < 128000:
            raise ValueError(f"value {value // 1000}.000 C is out of range")
        self.test.change(old=scene["new"], new=raw(value), at=time.time())  # noqa: F821
        return {}


class SensorPath(unittest.TestCase):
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
        self.scene = {"old": 0, "new": 0, "at": 0, "ready": 0, "bits": 9, "delay": {}, "broken": {}}
        self.change()
        self.qemu = Qemu(self)
        self.addCleanup(self.qemu.listener.close)
        board = {}
        exec(BOARD.replace('os.environ["FAKE_DIR"]', repr(str(self.dir))), board)
        self.web = Server(("127.0.0.1", 0), Web)
        self.web.scene, self.web.degrees = board["scene"], board["degrees"]
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(self.certs / "cert", self.certs / "key")
        self.web.socket = context.wrap_socket(self.web.socket, server_side=True)
        threading.Thread(target=self.web.serve_forever, args=(0.02,), daemon=True).start()
        self.addCleanup(self.web.server_close)
        self.addCleanup(self.web.shutdown)

    def change(self, **values):
        self.scene.update(values)
        new = self.dir / "scene.new"
        new.write_text(json.dumps(self.scene))
        new.rename(self.dir / "scene.json")

    def ask(self, *args, **env):
        mine = {name: value for name, value in os.environ.items() if name not in ("BMC_PASSWORD", "BMC_QMP")}
        env = {**mine, "PATH": f"{self.dir / 'bin'}:{os.environ['PATH']}", "FAKE_DIR": str(self.dir),
               "BMC_QMP": str(self.dir / "qmp"), **env}
        began = time.monotonic()
        done = subprocess.run([sys.executable, TOOL, "--https-port", str(self.web.server_port), *map(str, args)],
                              env=env, text=True, capture_output=True, timeout=30)
        self.seconds = time.monotonic() - began
        self.out, self.err = done.stdout, done.stderr
        if not self.crash:
            self.assertNotIn("Traceback", self.err)
        return done.returncode

    crash = False  # 這個測試就是要看工具自己壞掉時會怎樣

    def rows(self):
        """每一列輸出：{層: (值, 秒數)}。改好幾次溫度時，一次一個 dict。"""
        blocks = re.split(r"^設成.*$", self.out, flags=re.M)
        return [{m[1]: (float(m[2]), float(m[3]) if m[3] else None)
                 for m in re.finditer(r"^(QEMU|sysfs|D-Bus|Redfish) +(-?[\d.]+) 度(?: +([\d.]+) 秒)?", block, re.M)}
                for block in blocks if "Redfish" in block]

    # --- 只讀 ---

    def test_reads_every_layer(self):
        self.change(new=raw(23500))  # noqa: F821
        self.assertEqual(self.ask(), 0, self.err)
        self.assertEqual(self.rows(), [{layer: (23.5, None) for layer in ("QEMU", "sysfs", "D-Bus", "Redfish")}])

    def test_reading_never_changes_the_temperature(self):
        self.change(new=raw(23500), at=5)  # noqa: F821
        self.ask()
        self.assertEqual((self.scene["new"], self.scene["at"]), (raw(23500), 5))  # noqa: F821

    # --- 改溫度 ---

    def test_three_temperatures(self):
        self.assertEqual(self.ask(42, 25, 61.5), 0, self.err)
        self.assertEqual([{layer: value for layer, (value, _) in row.items()} for row in self.rows()],
                         [dict.fromkeys(("QEMU", "sysfs", "D-Bus", "Redfish"), value) for value in (42, 25, 61.5)])

    def test_between_two_steps_rounds_down(self):
        # 0.5 度一格：42.3 度讀到 42。零下也是往下，-10.3 度讀到 -10.5，不是 -10
        for value, seen in ((42.3, 42), (42.999, 42.5), (-10.3, -10.5), (0.4, 0), (-0.4, -0.5), (127.9, 127.5),
                            (-0.001, 0)):  # 最後一個比 1/256 度還小，在 QEMU 裡就已經是 0 了
            with self.subTest(value=value):
                self.assertEqual(self.ask(value), 0, self.out + self.err)
                self.assertEqual({self.rows()[0][layer][0] for layer in ("sysfs", "D-Bus", "Redfish")}, {seen})

    def test_other_step(self):
        # 12 bit 的型號。一格是 0.0625 度，但 sysfs 只到千分之一度，所以 42.0625 會讀到 42.062
        self.change(bits=12)
        for value, step, seen in ((42.3, "42.25", 42.25), (42.1, "42.0625", 42.062), (-10.3, "-10.3125", -10.313),
                                  (127.99, "127.9375", 127.937),
                                  # QEMU 只說到千分之一度，剛好在格子上的 42.9375 會說成 42.937，不能因此少算一格
                                  (42.94, "42.9375", 42.937), (-42.94, "-42.9375", -42.938)):
            with self.subTest(value=value):
                self.assertEqual(self.ask("--step", 0.0625, value), 0, self.out + self.err)
                self.assertIn(f"每一層都該是 {step} 度", self.out)
                self.assertNotIn("和改之前相同", self.out)  # 42.25 到 42.0625 不到 0.5 度，也是有變
                self.assertEqual({self.rows()[0][layer][0] for layer in ("sysfs", "D-Bus", "Redfish")}, {seen})
        self.assertEqual(self.ask("--step", 0.0625), 0, self.out + self.err)  # 只讀的時候也一樣
        self.assertEqual(self.ask("--step", 0.0625, -42.94), 0, self.out + self.err)
        self.assertIn("和改之前相同", self.out)

    def test_only_the_kernel(self):
        # entity-manager 不認得板子的時候，D-Bus 和 Redfish 上本來就沒有，不能因此算問不到
        self.change(broken={"dbus": "gone", "redfish": "gone"})
        self.assertEqual(self.ask("--sysfs", 42.3), 0, self.out + self.err)
        self.assertRegex(self.out, r"(?m)^sysfs +42 度 +[\d.]+ 秒$")
        self.assertNotIn("Redfish", self.out)
        self.change(new=raw(23500))  # noqa: F821
        self.assertEqual(self.ask("--sysfs"), 0, self.out + self.err)
        self.change(broken={"sysfs": 0.5})
        self.assertEqual(self.ask("--sysfs"), 1)

    def test_wrong_step(self):
        # 說錯一格多大，就要說不同，兩個方向都是
        self.assertEqual(self.ask("-t", 1, "--step", 0.0625, 42.3), 1)
        self.assertEqual(self.out.count("不同，該是 42.25 度"), 3)
        self.change(bits=12)
        self.assertEqual(self.ask("-t", 1, 42.3), 1)
        self.assertEqual(self.out.count("不同，該是 42 度"), 3)

    def test_shows_what_qemu_really_stored(self):
        self.assertEqual(self.ask(42.3), 0, self.err)
        self.assertEqual(self.rows()[0]["QEMU"][0], 42.296)

    def test_reports_when_each_layer_changed(self):
        self.change(delay={"sysfs": 0.0, "dbus": 0.5, "redfish": 1.0})
        self.assertEqual(self.ask(42), 0, self.err)
        when = {layer: seconds for layer, (_, seconds) in self.rows()[0].items()}
        self.assertLess(when["sysfs"], 0.4)
        self.assertTrue(0.5 <= when["D-Bus"] < 0.9, when)
        self.assertTrue(1.0 <= when["Redfish"] < 1.4, when)

    def test_time_does_not_include_the_login(self):
        self.change(broken={"login": 1})
        self.assertEqual(self.ask(42), 0, self.err)
        self.assertLess(self.rows()[0]["sysfs"][1], 0.4)

    def test_waits_for_a_sensor_that_is_not_there_yet(self):
        # 真的發生過：BMC 剛到 Ready，entity-manager 和 dbus-sensors 還沒忙完，D-Bus 上還沒有這顆感測器
        self.change(ready=time.time() + 1.5)
        self.assertEqual(self.ask(42), 0, self.err)
        self.assertLess(self.rows()[0]["Redfish"][1], 0.5)

    def test_reading_does_not_wait(self):
        # 只是看一眼的時候，現在是什麼就說什麼
        self.change(ready=time.time() + 20)
        self.assertEqual(self.ask(), 2)
        self.assertLess(self.seconds, 3)

    def test_connection_refused_is_not_worth_waiting_for(self):
        self.change(broken={"ssh": "refused"})
        self.assertEqual(self.ask("-t", 20, 42), 2)
        self.assertLess(self.seconds, 3)

    def test_stops_when_a_layer_is_gone(self):
        # 前一次還卡在讀取時，同一條連線不能再拿來問，會拿到上一次的回答
        self.change(broken={"dbus": "hang later"})
        self.assertEqual(self.ask("-t", 1, 42, 25), 2)
        self.assertIn("設成 42", self.out)
        self.assertNotIn("設成 25", self.out)

    def test_hanging_after_the_old_value_is_not_a_wrong_value(self):
        # 回答過一次舊的值才卡住。看起來像「還是舊的」，其實是問不到，連線也不能再用了
        self.change(broken={"dbus": "hang after old"}, delay={"dbus": 999})
        self.assertEqual(self.ask("-t", 1, 42, 25), 2)
        self.assertNotIn("設成 25", self.out)
    def test_same_reading_has_no_time(self):
        # 讀數本來就是這個，等於沒有東西可以等，寫 0 秒會讓人以為很快
        self.change(new=raw(42000))  # noqa: F821
        self.assertEqual(self.ask(42.3), 0, self.err)
        self.assertEqual(self.rows()[0]["Redfish"], (42, None))

    def test_a_layer_that_stays_old(self):
        self.change(delay={"redfish": 999})
        self.assertEqual(self.ask("-t", 1, 42), 1)
        self.assertRegex(self.out, re.compile(r"^Redfish +0 度.*不同", re.M))
        self.assertRegex(self.out, re.compile(r"^D-Bus +42 度", re.M))
        self.assertLess(self.seconds, 8)

    def test_a_layer_that_is_one_step_off(self):
        # 差一格也要抓到。只要求「差不到一度」的話，會放過去
        for layer, name in (("sysfs", "sysfs"), ("dbus", "D-Bus"), ("redfish", "Redfish")):
            for error in (0.5, -0.5):
                with self.subTest(layer=layer, error=error):
                    self.change(new=raw(23000), broken={layer: error})  # noqa: F821
                    self.assertEqual(self.ask(), 1)
                    self.assertRegex(self.out, re.compile(rf"^{name} .*不同", re.M))
                    self.assertEqual(self.out.count("不同"), 1)

    def test_out_of_range(self):
        # TMP105 只到 128 度。說不行的是 QEMU，不是感測器壞了
        self.assertEqual(self.ask(200), 2)
        self.assertIn("out of range", self.err)

    # --- 問不到，結束碼 2 ---

    def test_missing_layers(self):
        for layer, how, words in (("sysfs", "missing", "No such file"), ("dbus", "missing", "Unknown object"),
                                  ("dbus", "nan", "nan"), ("redfish", "missing", "404"), ("redfish", "null", "null"),
                                  ("redfish", "list", "Redfish"),
                                  ("ssh", "refused", "Connection refused")):
            for args in ((), (42,)):
                with self.subTest(layer=layer, how=how, args=args):
                    self.change(broken={layer: how})
                    self.assertEqual(self.ask("-t", 2, *args), 2, self.out)
                    self.assertIn(words, self.err)

    def test_a_layer_that_hangs(self):
        self.change(broken={"dbus": "hang"})
        self.assertEqual(self.ask("-t", 1, 42), 2)
        self.assertLess(self.seconds, 8)
        self.assertIn("D-Bus", self.err)
        self.assertEqual(self.scene["new"], 0, "有一層問不到時，不要動到溫度")

    def test_wrong_password(self):
        self.assertEqual(self.ask(BMC_PASSWORD="wrong"), 2)
        self.assertIn("401", self.err)

    def test_password_is_not_on_the_command_line(self):
        self.ask(BMC_PASSWORD="secret")
        for line in (self.dir / "ssh.args").read_text().splitlines():
            call = json.loads(line)
            self.assertNotIn("secret", " ".join(call["args"]))
            self.assertEqual(call["password"], "secret")

    def test_no_qemu(self):
        self.assertEqual(self.ask(BMC_QMP=str(self.dir / "gone")), 2)
        self.assertIn("gone", self.err)
        # 沒有經過 boot-bmc.sh 開的，要說怎麼開
        self.assertEqual(self.ask(BMC_QMP=""), 2)
        self.assertIn("boot-bmc.sh", self.err)

    def test_someone_else_is_using_the_socket(self):
        # QEMU 一次只理一個人，第二個連得上，但是等不到招呼
        self.qemu.busy = True
        self.assertEqual(self.ask(), 2)
        self.assertIn("別的程式", self.err)

    def test_socket_option(self):
        self.assertEqual(self.ask("-q", self.dir / "qmp", BMC_QMP="/nowhere"), 0, self.err)

    def test_other_boards(self):
        # Romulus 沒有這顆感測器。有兩顆的話，不能隨便挑一顆改
        for sensors in ([], ["device[19]", "device[20]"]):
            self.qemu.sensors = sensors
            self.assertEqual(self.ask(42), 2)
            self.assertIn(f"{len(sensors)} 顆", self.err)

    def test_broken_tool_is_not_a_wrong_value(self):
        # Python 自己出錯時結束碼是 1，和「值不對」一樣，會被當成感測器的問題
        self.crash = self.qemu.nonsense = True
        self.assertEqual(self.ask(), 2)
        self.assertIn("Traceback", self.err)

    def test_usage(self):
        for args in (["hot"], ["nan"], ["inf"], ["-t", "0"], ["--step", "0"], ["--step", "0.3"], ["--wat"]):
            with self.subTest(args=args):
                self.assertEqual(self.ask(*args), 2)
        self.assertEqual(self.scene["new"], 0)


if __name__ == "__main__":
    unittest.main()
