"""錄下 Redfish 的頁面、bmcweb 在 D-Bus 上問的話，和 busctl 讀到的值。輸出一份 JSON 到檔案。"""
import base64, http.client, json, ssl, subprocess, sys, time
SSH = ["sshpass", "-p", "0penBmc", "ssh", "-F", "/dev/null", "-p", "2222", "-o", "StrictHostKeyChecking=no", "-o", "UserKnownHostsFile=/dev/null",
       "-o", "LogLevel=ERROR", "-o", "PubkeyAuthentication=no", "root@127.0.0.1"]
WEB = "xyz.openbmc_project.bmcweb"
X = "xyz.openbmc_project."
FW = None
def bmc(cmd): return subprocess.run([*SSH, cmd], capture_output=True, text=True, stdin=subprocess.DEVNULL)
def get(path):
    c = ssl.create_default_context(); c.check_hostname = False; c.verify_mode = ssl.CERT_NONE
    h = http.client.HTTPSConnection("127.0.0.1", 2443, context=c, timeout=60)
    h.request("GET", path, headers={"Authorization": "Basic " + base64.b64encode(b"root:0penBmc").decode()})
    r = h.getresponse(); return r.status, r.read().decode()
def record(paths):
    owner = json.loads(bmc(f"busctl --json=short call org.freedesktop.DBus /org/freedesktop/DBus org.freedesktop.DBus GetNameOwner s {WEB}").stdout)["data"][0]
    p = subprocess.Popen([*SSH, f"busctl --json=short monitor {WEB} & m=$!; while read -r n; do busctl call {WEB} /trace/$n org.freedesktop.DBus.Peer Ping > /dev/null 2>&1; done; kill $m"],
                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    time.sleep(3)
    out = {}
    def until(n):
        got = []
        p.stdin.write(f"{n}\n"); p.stdin.flush()
        while True:
            m = json.loads(p.stdout.readline())
            if m["type"] == "method_call" and m.get("path") == f"/trace/{n}": return got
            got.append(m)
    until(0)
    for i, path in enumerate(paths, 1):
        t = time.time(); status, body = get(path); t = time.time() - t
        messages = until(i)
        print(path, status, f"{t:.2f}s", len(messages), flush=True)
        # 只留 bmcweb 發的問題和它收到的回答。ListUnits 的回答有五萬多字，只留第一個 unit
        kept = [m for m in messages if owner in (m.get("sender"), m.get("destination")) and not m.get("path", "").startswith("/trace/") and m["type"] != "signal"]
        lists = {m["cookie"] for m in kept if m.get("member") == "ListUnits"}
        for m in kept:
            if m.get("reply_cookie") in lists and m["destination"] == owner and m["type"] == "method_return": m["payload"]["data"][0] = m["payload"]["data"][0][:1]
        out[path] = {"status": status, "body": json.loads(body) if body.strip() else body, "messages": kept}
    p.stdin.close(); p.wait()
    return owner, out
def props(rows):
    out = {}
    for r in rows:
        d = bmc("busctl --json=short get-property " + r)
        out[r] = {"code": d.returncode, "out": d.stdout, "err": d.stderr}
    return out
fw = json.loads(get("/redfish/v1/UpdateService/FirmwareInventory")[1])
FW = fw["Members"][0]["@odata.id"]; ID = FW.rsplit("/", 1)[1]
S, C, M = "/redfish/v1/Systems/system", "/redfish/v1/Chassis/chassis", "/redfish/v1/Managers/bmc"
E, A = M + "/EthernetInterfaces/eth0", "/redfish/v1/AccountService"
P = "/xyz/openbmc_project/"
R = [f"{X}State.Host {P}state/host0 {X}State.Host CurrentHostState", f"{X}State.Chassis {P}state/chassis0 {X}State.Chassis CurrentPowerState",
     f"{X}State.BMC {P}state/bmc0 {X}State.BMC LastRebootTime", f"{X}Settings {P}control/host0/power_restore_policy {X}Control.Power.RestorePolicy PowerRestorePolicy",
     f"{X}User.Manager {P}user {X}User.AccountPolicy MinPasswordLength", f"{X}Network {P}network/eth0 {X}Network.MACAddress MACAddress",
     f"{X}Software.BMC.Updater {P}software/{ID} {X}Software.Version Version"]
result = {"os-release": bmc("cat /etc/os-release").stdout}
allp = [S, C, M, A, E, "/redfish/v1/UpdateService/FirmwareInventory", FW, S + "/LogServices/EventLog/Entries", C + "/Sensors", "/redfish/v1"]
owner, pages = record(allp)
result["normal"] = {"owner": owner, "pages": pages, "properties": props(R)}
for name, unit, ps in (("State.Host", "State.Host@0", [S]), ("State.Chassis", "State.Chassis@0", [S, C]), ("State.BMC", "State.BMC", [M]), ("Settings", "Settings", [S]),
                       ("User.Manager", "User.Manager", ["/redfish/v1", S, A, E]), ("Network", "Network", [E]), ("Software.BMC.Updater", "Software.BMC.Updater", [FW, M])):
    print("== stop", unit, bmc(f"systemctl stop {X}{unit}.service; systemctl is-active {X}{unit}.service").stdout.strip())
    owner, pages = record(ps)
    result["stop " + name] = {"owner": owner, "pages": pages, "properties": props([r for r in R if r.startswith(X + name + " ")])}
    for path, page in pages.items():
        b = page["body"]; print("  ", path, page["status"], {k: b.get(k) for k in ("PowerState", "Status", "LastResetTime", "PowerRestorePolicy", "MinPasswordLength", "MACAddress", "Version")} if isinstance(b, dict) else repr(b))
    print("== start", bmc(f"systemctl start {X}{unit}.service; sleep 4; systemctl is-active {X}{unit}.service").stdout.strip())
json.dump(result, open(sys.argv[1], "w"), ensure_ascii=False)
