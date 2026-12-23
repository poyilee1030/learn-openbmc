#!/usr/bin/env python3
"""tools/alarm-trace 的測試。用假的 QEMU、dbus-sensors 和 bmcweb，函式庫是真的（要有 g++），約半分鐘。

在 repo 根目錄執行：python3 tests/test_alarm_trace.py
真的開機由 scripts/accept-step09.sh 驗收。
"""
import json
import math
import os
import queue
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
from test_sensor_path import SENSOR, Qemu, raw  # noqa: E402  Step 8 的假 QEMU
from test_threshold_replay import build  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
TOOL = ROOT / "tools/alarm-trace"
HIGH, LOW = "greater than", "less than"
LEVELS = ("Warning", "Critical", "PerformanceLoss", "SoftShutdown", "HardShutdown")

# 假的 sshpass：把指令和每一行輸入轉給測試裡的假 BMC，它說什麼就印什麼
SSHPASS = r'''#!/usr/bin/env python3
import os, socket, sys, threading
if os.environ.get("FAKE_REFUSED"):
    sys.exit("ssh: connect to host 127.0.0.1 port 2222: Connection refused")
line = socket.socket(socket.AF_UNIX)
line.connect(os.environ["FAKE_DIR"] + "/ssh")
line.sendall((sys.argv[-1].replace("\n", " ") + "\n").encode())
def send():
    for text in sys.stdin:
        line.sendall(text.encode())
    line.shutdown(socket.SHUT_WR)
threading.Thread(target=send, daemon=True).start()
for text in line.makefile():
    print(text, end="", flush=True)
'''


def threshold(severity, value, hysteresis=2, direction=HIGH):
    entry = {"Direction": direction, "Hysteresis": hysteresis, "Name": "x", "Severity": severity, "Value": value}
    return {key: value for key, value in entry.items() if value is not None}


class Daemon(threading.Thread):
    """假的 dbus-sensors。規則照它的 Thresholds.cpp 和 sensor.hpp 寫，不是照我們的函式庫：
    每隔 poll 秒讀一次，每次都把每個門檻從頭比一遍，狀態有變才送 signal。"""

    def __init__(self, test):
        super().__init__(daemon=True)
        self.test, self.poll, self.lag, self.deaf = test, 0.05, 0, 0
        self.thresholds, self.alarms, self.value = [], {}, None
        self.lock, self.listeners, self.stuck, self.history = threading.RLock(), [], False, []
        self.outbox = queue.Queue()
        threading.Thread(target=self.deliver, daemon=True).start()
        self.off = 0  # 每個門檻偷偷差幾度
        self.quiet = False  # 警告變了，卻不通知
        self.mute = False  # 不准我們送記號
        self.muted = None  # 哪一個 Severity 從來不警告

    def use(self, *thresholds):
        with self.lock:
            self.thresholds = list(thresholds)
            self.alarms = {}
            for entry in thresholds:
                for side in ("High", "Low"):  # 只設一邊的話，它會自己補上另一邊，值是 NaN
                    self.alarms[f"{LEVELS[entry['Severity']]}Alarm{side}"] = False

    def reading(self):
        return (self.test.scene["new"] >> 7) * 0.5

    def run(self):
        while not self.test.done:
            with self.lock:
                if not self.stuck:
                    self.check(self.reading())
            time.sleep(self.poll)

    def check(self, value):
        if value != self.value:
            self.value = value
            self.signal("PropertiesChanged", ["xyz.openbmc_project.Sensor.Value", {"Value": {"type": "d", "data": value}}, []])
        for entry in self.thresholds:
            if entry["Severity"] == self.muted:
                continue
            limit, away = entry["Value"] + self.off, entry.get("Hysteresis", (127 + 128) * 0.01)
            sign = 1 if entry["Direction"] == HIGH else -1
            level = LEVELS[entry["Severity"]]
            name = f"{level}Alarm{'High' if sign == 1 else 'Low'}"
            if value * sign >= limit * sign:
                on = True
            elif value * sign < limit * sign - away:
                on = False
            else:
                continue
            if on != self.alarms[name]:
                self.alarms[name] = on
                interface = f"xyz.openbmc_project.Sensor.Threshold.{level}"
                self.signal("PropertiesChanged", [interface, {name: {"type": "b", "data": on}}, []])
                if not self.quiet:
                    self.signal("ThresholdAsserted", ["QEMU_Temp", interface, name, on, value])

    def signal(self, member, data):
        message = json.dumps({"type": "signal", "member": member, "payload": {"type": "?", "data": data}}) + "\n"
        self.history.append((time.monotonic(), dict(self.alarms), self.value))
        for listener in self.listeners:
            self.outbox.put((time.monotonic() + self.lag, listener, message))

    def deliver(self):
        """晚 lag 秒才送到，但順序不變，和真的 D-Bus 一樣。"""
        while True:
            due, listener, message = self.outbox.get()
            time.sleep(max(0.0, due - time.monotonic()))
            try:
                listener.sendall(message.encode())
            except OSError:
                pass

    def serve(self, connection):
        lines = connection.makefile()
        command = next(lines)
        self.test.commands.append(command)
        if "monitor" in command:
            time.sleep(self.deaf)  # 登入和啟動要時間，這之前的 signal 聽不到
            with self.lock:
                self.listeners.append(connection)
        for _ in lines:
            if "GetManagedObjects" in command:
                connection.sendall((self.objects() + "\n").encode())
            elif "GetAll" in command:
                with self.lock:
                    connection.sendall((self.properties() + "\n").encode())
            elif "busctl emit" in command:
                if self.mute:
                    connection.sendall(b"Failed to send signal: Access denied\n")
                    continue
                mark = f"{time.monotonic():.6f} 0.00"
                with self.lock:
                    self.signal("Mark", [mark])
                connection.sendall((mark + "\n").encode())

    def absent(self, what):
        if self.test.late:
            self.test.late -= 1
            return True
        return self.test.missing == what

    def objects(self):
        """entity-manager 說的設定。照真的錄下來的寫：Exposes 裡的整數是 t，門檻清單裡的數字一律是 d，
        連 Severity 也是 0.0。"""
        if self.absent("board"):
            return "Call failed: The name xyz.openbmc_project.EntityManager was not provided by any .service files"
        def typed(value):
            return {"type": "s", "data": value} if isinstance(value, str) else {"type": "d", "data": float(value)}
        base = "xyz.openbmc_project.Configuration.TMP75"
        sensor = {base: {"Name": typed("QEMU Temp"), "Address": {"type": "t", "data": 77}}}
        for number, entry in enumerate(self.thresholds):
            sensor[f"{base}.Thresholds{number}"] = {key: typed(value) for key, value in entry.items()}
        root = "/xyz/openbmc_project/inventory/system/board/QEMU_Board"
        other = {f"{base}.Thresholds0": {key: typed(value) for key, value in threshold(0, 10).items()}}
        return json.dumps({"type": "a{oa{sa{sv}}}", "data": [{root: {}, f"{root}/Other": other, f"{root}/QEMU_Temp": sensor}]})

    def properties(self):
        if self.absent("sensor"):
            return "Call failed: Unknown object '/xyz/openbmc_project/sensors/temperature/QEMU_Temp'."
        value = self.value
        data = {"Value": {"type": "d", "data": value}, "Unit": {"type": "s", "data": "DegreesC"}}
        data |= {name: {"type": "b", "data": on} for name, on in self.alarms.items()}
        data["WarningLow"] = {"type": "d", "data": None}  # NaN 在 busctl 的 JSON 裡是 null
        return json.dumps({"type": "a{sv}", "data": [data]})


class Web(Bmc):
    def do_GET(self):
        if self.headers.get("Authorization") != LOGIN or self.path != SENSOR:
            return self.answer(404)
        test = self.server.test
        test.asked.append(test.scene["new"])
        until = time.monotonic() - test.redfish_delay
        seen = [entry for entry in list(test.daemon.history) if entry[0] <= until] or [(0, {}, 0)]
        _, alarms, value = seen[-1]
        on = [name for name, state in alarms.items() if state]
        health = "Critical" if any("Critical" in name for name in on) else "Warning" if any("Warning" in name for name in on) else "OK"
        self.answer(200, json.dumps({"Reading": value, "Status": {
            "Health": test.health.get(health, health), "State": test.state}}).encode())


class AlarmTrace(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.shared = Path(tempfile.mkdtemp())
        cls.addClassCleanup(shutil.rmtree, cls.shared)
        subprocess.run(["openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1", "-nodes",
                        "-subj", "/CN=testhost", "-days", "2", "-keyout", cls.shared / "key", "-out", cls.shared / "cert"],
                       check=True, capture_output=True)
        cls.replay = build(cls.shared)

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir)
        (self.dir / "bin").mkdir()
        (self.dir / "bin/sshpass").write_text(SSHPASS)
        (self.dir / "bin/sshpass").chmod(0o755)
        self.scene = {"new": 0}
        self.done, self.missing, self.commands = False, None, []
        self.late = 0  # 前幾次問，都還沒有這顆感測器
        self.asked = []  # 每次問 Redfish 時，溫度是多少
        self.health, self.state, self.redfish_delay = {}, "Enabled", 0
        self.addCleanup(setattr, self, "done", True)
        self.qemu = Qemu(self)
        self.addCleanup(self.qemu.listener.close)
        self.daemon = Daemon(self)
        self.daemon.use(threshold(0, 80), threshold(1, 90))
        self.daemon.start()
        listener = socket.socket(socket.AF_UNIX)
        listener.bind(str(self.dir / "ssh"))
        listener.listen()
        self.addCleanup(listener.close)
        threading.Thread(target=self.accept, args=(listener,), daemon=True).start()
        self.web = Server(("127.0.0.1", 0), Web)
        self.web.test = self
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(self.shared / "cert", self.shared / "key")
        self.web.socket = context.wrap_socket(self.web.socket, server_side=True)
        threading.Thread(target=self.web.serve_forever, args=(0.02,), daemon=True).start()
        self.addCleanup(self.web.server_close)
        self.addCleanup(self.web.shutdown)

    def accept(self, listener):
        while True:
            try:
                connection, _ = listener.accept()
            except OSError:
                return
            threading.Thread(target=self.daemon.serve, args=(connection,), daemon=True).start()

    def change(self, new, **_):  # 假的 QEMU 改溫度時叫的
        self.scene["new"] = new

    def trace(self, *args, replay=None, **env):
        mine = {name: value for name, value in os.environ.items() if name not in ("BMC_PASSWORD", "BMC_QMP")}
        env = {**mine, "PATH": f"{self.dir / 'bin'}:{os.environ['PATH']}", "FAKE_DIR": str(self.dir),
               "BMC_QMP": str(self.dir / "qmp"), **env}
        done = subprocess.run([sys.executable, TOOL, "--https-port", str(self.web.server_port),
                               "-r", replay or self.replay, *map(str, args)],
                              env=env, text=True, capture_output=True, timeout=60)
        self.out, self.err = done.stdout, done.stderr
        self.assertNotIn("Traceback", self.err)
        return done.returncode

    def rows(self):
        """{溫度: 那一列}。接在下面、溫度空白的行也算那一列的。"""
        rows, at = {}, None
        for line in self.out.splitlines():
            if m := re.match(r"^ *(-?[\d.]+)(?: 停 [\d.]+ 秒)?  ", line):
                at = m[1]
                rows[at] = line
            elif at and line.startswith(" ") and line.strip():
                rows[at] += "\n" + line
        return rows

    def different(self):
        return [at for at, row in self.rows().items() if "不同" in row]

    # --- 兩邊一樣 ---

    def test_same_judgement(self):
        self.assertEqual(self.trace(79.5, 80, 78, 77.5, 90, 88, 87.5, 70), 0, self.out + self.err)
        rows = self.rows()
        self.assertEqual(list(rows), ["79.5", "80", "78", "77.5", "90", "88", "87.5", "70"])
        self.assertNotIn("Alarm", rows["79.5"] + rows["78"] + rows["88"])
        self.assertEqual(rows["80"].count("WarningAlarmHigh 開始"), 2, "D-Bus 一次，函式庫一次")
        self.assertEqual(rows["77.5"].count("WarningAlarmHigh 解除"), 2)
        self.assertEqual((rows["90"].count("WarningAlarmHigh 開始"), rows["90"].count("CriticalAlarmHigh 開始")), (2, 2))
        self.assertEqual([re.findall(r"OK|Warning(?!A)|Critical(?!A)", rows[at])[-1] for at in rows],
                         ["OK", "Warning", "Warning", "OK", "Critical", "Critical", "Warning", "OK"])
        self.assertIn("8 個溫度，每一個都相同", self.out)

    def test_shows_the_thresholds_it_found(self):
        self.trace(70)
        self.assertRegex(self.out, r"WarningAlarmHigh +到 80 度開始，低於 78 度解除")
        self.assertRegex(self.out, r"CriticalAlarmHigh +到 90 度開始，低於 88 度解除")

    def test_low_side(self):
        self.daemon.use(threshold(0, 5, 1.5, LOW))
        self.assertEqual(self.trace(5.5, 5, 6.5, 7), 0, self.out + self.err)
        self.assertRegex(self.out, r"WarningAlarmLow +到 5 度開始，高於 6.5 度解除")
        self.assertIn("解除", self.rows()["7"])

    def test_library_gets_what_the_kernel_reads(self):
        # 感測器 0.5 度一格，79.9 度讀到 79.5。直接拿 79.9 去比的話，門檻是 79.7 時兩邊就會不同
        self.daemon.use(threshold(0, 79.7))
        self.assertEqual(self.trace(79.9), 0, self.out + self.err)
        self.assertEqual(self.trace(79.9996), 0, self.err)  # 送給 QEMU 的是千分之一度，會變成 80
        self.assertRegex(self.rows()["79.9996"], r"^79.9996 +80 ")

    def test_events_have_times(self):
        self.daemon.poll = 0.4
        self.assertEqual(self.trace(85, 70, 85), 0, self.err)
        seconds = [float(m) for m in re.findall(r"WarningAlarmHigh (?:開始|解除) +([\d.]+) 秒", self.out)]
        self.assertEqual(len(seconds), 3, self.out)
        self.assertTrue(all(0 <= s < 0.9 for s in seconds), seconds)

    def test_redfish_has_a_time_only_when_it_changed(self):
        self.redfish_delay = 0.5
        self.assertEqual(self.trace(85, 84), 0, self.err)
        self.assertGreaterEqual(float(re.search(r"Warning +([\d.]+) 秒", self.rows()["85"])[1]), 0.5)
        self.assertNotRegex(self.rows()["84"], r"秒")
        self.assertEqual(self.asked[0], raw(25000), "第一次問 Redfish 要連線，不能算在第一個溫度裡")

    def test_alarm_left_from_before(self):
        # 上次停在很熱的地方。函式庫從沒有警告開始，所以 BMC 也要先降到沒有警告
        self.scene["new"] = raw(95000)
        time.sleep(0.2)
        self.assertEqual(self.trace(79, 85), 0, self.out + self.err)
        # 降溫時解除的事件比較晚到，也不能算到第一個溫度裡
        self.daemon.lag = 0.3
        self.assertEqual(self.trace(79, 85), 0, self.out + self.err)

    def test_monitor_that_starts_late(self):
        self.daemon.deaf = 1
        self.assertEqual(self.trace(85, 70), 0, self.out + self.err)
        self.assertEqual(self.out.count("WarningAlarmHigh 開始"), 2)

    def test_signals_that_arrive_late(self):
        # 事件和狀態走兩條連線，狀態先到的時候，要等事件也到了才往下，不然會算到下一列去
        self.daemon.lag = 0.3
        self.assertEqual(self.trace(85, 70, 95), 0, self.out + self.err)

    def test_nothing_is_left_running_on_the_bmc(self):
        # 真的發生過：SSH 斷了，BMC 上的 busctl monitor 還在等下一個 signal。跑過幾十次之後，BMC 就不收新的連線了
        self.assertEqual(self.trace(70), 0, self.err)
        listen = next(command for command in self.commands if "monitor" in command)
        (self.dir / "bin/busctl").write_text("#!/bin/sh\necho $$ > $FAKE_DIR/pid\nexec sleep 60\n")
        (self.dir / "bin/busctl").chmod(0o755)
        env = {**os.environ, "PATH": f"{self.dir / 'bin'}:{os.environ['PATH']}", "FAKE_DIR": str(self.dir)}
        shell = subprocess.Popen(["sh", "-c", listen], env=env, stdin=subprocess.PIPE)
        while not (self.dir / "pid").exists() or not (self.dir / "pid").read_text():
            time.sleep(0.01)
        self.assertIsNone(shell.poll(), "還沒斷線就停了")
        shell.stdin.close()  # 斷線時，BMC 上那一端會讀到結尾
        shell.wait(timeout=5)
        time.sleep(0.2)
        # Z：已經結束，只是還沒有人收走它的結束碼
        state = subprocess.run(["ps", "-o", "stat=", "-p", (self.dir / "pid").read_text().strip()], text=True, capture_output=True)
        self.assertIn(state.stdout.strip()[:1], ("", "Z"))

    # --- 兩邊不同 ---

    def test_missing_hysteresis(self):
        self.daemon.use(threshold(0, 80, None))
        curve = (80, 79.5, 77.5, 77, 70)
        self.assertEqual(self.trace(*curve), 1, self.err)
        self.assertEqual(self.different(), ["79.5", "77"], self.out)
        self.assertRegex(self.out, r"WarningAlarmHigh +到 80 度開始.*沒寫 Hysteresis")
        self.assertIn("2 個不同", self.out)
        # 把原因補上，就應該每一個都相同
        self.assertEqual(self.trace("-d", 2.55, *curve), 0, self.out)

    def test_default_hysteresis_does_not_replace_a_written_one(self):
        self.assertEqual(self.trace("-d", 9, 85, 77), 0, self.out)

    def test_configuration_the_library_refuses(self):
        self.daemon.use(threshold(0, 80, -2))
        self.assertEqual(self.trace(70, 82, 70), 1, self.err)
        self.assertIn("函式庫不收", self.out)
        self.assertIn("WarningAlarmHigh 開始", self.rows()["82"])
        self.assertEqual(self.trace(70), 1, "沒有事件也不算相同，因為沒有東西可以比")
        # 不是數字的也要印得出來
        self.daemon.use({**threshold(0, 80), "Hysteresis": "two"})
        self.daemon.muted = 0
        self.assertEqual(self.trace(70), 1, self.err)
        self.assertIn("Hysteresis=two", self.out)
        self.daemon.use(threshold(0, 80, direction="above"))
        self.assertEqual(self.trace(70), 1, self.err)
        self.assertIn("Direction=above", self.out)

    def test_daemon_that_is_half_a_degree_off(self):
        self.daemon.off = 0.5
        self.assertEqual(self.trace(79.5, 80, 85), 1)
        self.assertEqual(self.different(), ["80", "85"], self.out)

    def test_one_of_two_alarms_is_missing(self):
        # 一次跳過兩個門檻時，只看第一個事件會以為兩邊相同
        self.daemon.muted = 1
        self.assertEqual(self.trace(70, 95), 1)
        self.assertEqual(self.different(), ["95"], self.out)

    def test_redfish_that_disagrees_with_dbus(self):
        for health in ({"Warning": "OK"}, {"OK": "Warning"}, {"Critical": "Warning"}):
            with self.subTest(health=health):
                self.health = health
                self.assertEqual(self.trace("-t", 1, 70, 85, 95), 1, self.err)
                self.assertEqual(self.different(), [{"OK": "70", "Warning": "85", "Critical": "95"}[next(iter(health))]])

    def test_redfish_state(self):
        self.state = "UnavailableOffline"
        self.assertEqual(self.trace("-t", 1, 70), 1)
        self.assertIn("UnavailableOffline", self.rows()["70"])

    def test_redfish_is_compared_with_dbus_not_with_the_library(self):
        self.daemon.off = 0.5
        self.trace(80)
        self.assertIn("OK", self.rows()["80"])
        self.assertIn("Redfish 每一次都和 D-Bus 相同", self.out)

    # --- 只停一下子 ---

    def test_spike_between_two_reads(self):
        self.daemon.poll = 0.6
        self.assertEqual(self.trace(70, "95:0.05", 70), 1, self.err)
        self.assertRegex(self.out, r"95 停 0.05 秒")
        self.assertIn("1 個不同", self.out)

    def test_spike_that_is_long_enough(self):
        self.assertEqual(self.trace(70, "95:0.3", 71), 0, self.out + self.err)
        # 各自印在聽到的時候那個溫度底下，秒數也從那時算起
        self.assertEqual(len(re.findall(r"開始 0\.\d+ 秒", self.rows()["95"])), 2, self.out)
        self.assertEqual(len(re.findall(r"解除 0\.\d+ 秒", self.rows()["71"])), 2, self.out)

    def test_spike_whose_signals_arrive_late(self):
        # 開了又關，最後的狀態和沒開過一樣。只比狀態的話，會以為已經聽完了
        self.daemon.lag = 0.4
        self.assertEqual(self.trace(70, "95:0.3", 71, 85), 0, self.out + self.err)

    # --- 問不到，結束碼 2 ---

    def fails(self, words, *args, **env):
        self.assertEqual(self.trace(*args, **env), 2, self.out)
        self.assertIn(words, self.err)

    def test_no_answer(self):
        self.fails("Connection refused", 70, FAKE_REFUSED="1")
        for missing, words in (("board", "EntityManager"), ("sensor", "Unknown object")):
            with self.subTest(missing=missing):
                self.missing = missing
                self.fails(words, "-t", 1, 70)

    def test_sensor_that_appears_late(self):
        # Ready 只代表服務都啟動了，感測器還要再過幾秒才出現
        for late, layer in ((3, None), (0, "sensor")):
            with self.subTest(late=late):
                self.late, self.missing = late, layer
                threading.Timer(1.5, setattr, (self, "missing", None)).start()
                self.assertEqual(self.trace(85, 70), 0, self.out + self.err)

    def test_hold_below_zero(self):
        self.daemon.use(threshold(0, 0, 2, LOW))
        self.assertEqual(self.trace("--", 10, "-5:0.3", 11), 0, self.out + self.err)

    def test_no_thresholds(self):
        self.daemon.use()
        self.fails("沒有設門檻", 70)

    def test_dbus_that_never_changes(self):
        self.daemon.stuck = True
        self.fails("sensor-path", "-t", 1, 70)

    def test_marks_are_not_allowed(self):
        self.daemon.mute = True
        self.fails("Access denied", 70)

    def test_events_that_are_missing(self):
        # 狀態說有警告，卻沒有聽到
        self.daemon.quiet = True
        self.fails("漏聽", 85)

    def test_alarm_that_never_clears(self):
        self.daemon.use(threshold(0, 20))
        self.fails("25 度", "-t", 1, 70)

    def test_library_is_not_built(self):
        self.fails("meson", 70, replay=self.dir / "nothing")

    def test_library_that_says_nothing(self):
        self.fails("結束碼是 0", 70, replay="/bin/true")

    def test_no_socket(self):
        self.fails("boot-bmc.sh", 70, BMC_QMP="")

    def test_usage(self):
        for args in ((), ("hot",), ("95:",), ("95:-1", 70), ("95:99", 70), ("nan",), ("95:0.1",)):  # 最後要停在一個等得到的溫度
            with self.subTest(args=args):
                self.assertEqual(self.trace(*args), 2, self.out)


if __name__ == "__main__":
    unittest.main()
