#!/bin/bash
# Step 17 的驗收。量測端是 GitHub Actions，所以這裡不跑測試，只去問 GitHub 那幾次的結果，幾秒就好。
# 結果是 Markdown 表格，印在 stdout。
#
#   scripts/accept-step17.sh PR COMMIT
#
#   PR       故意弄壞開機計數器的那個 PR 的編號。每次推上去都跑過 verify-roadmap.yml：
#            最後一次是修好的，要全綠；之前每一次都是壞的，都要紅。而且不能合併
#   COMMIT   在這個 commit 上手動觸發過至少十次的，每一次都要全綠，不能靠重跑
#
# 要重做一輪的話，十次可以這樣觸發（要先 gh auth login，分支要停在那個 commit）：
#   for i in {1..10}; do gh workflow run verify-roadmap.yml --ref 分支; done
#
# 不用登入。沒登入時 GitHub 一小時只回答 60 次，這裡用掉十幾次。
#
# 結束碼：0 = 全部符合，1 = 有任何一項不符合，2 = 用法不對、問不到，或還沒跑完
set -u

usage() { sed -n '2,/^set/s/^# \{0,1\}//p' "$0" >&2; exit 2; }
[[ $# -eq 2 && $1 =~ ^[0-9]+$ && $2 =~ ^[0-9a-f]{7,40}$ ]] || usage

exec python3 - "$1" "$2" << 'EOF'
import json
import subprocess
import sys
from datetime import datetime

API = "https://api.github.com/repos/poyilee1030/learn-openbmc/"
FLOW = "actions/workflows/verify-roadmap.yml/runs"
TIMES = 10
table = []


def ask(path):
    done = subprocess.run(["curl", "-sS", "--fail", "--max-time", "30", API + path], capture_output=True, text=True)
    if done.returncode != 0:
        print(f"問不到 {API + path}：{done.stderr.strip()}", file=sys.stderr)
        raise SystemExit(2)
    return json.loads(done.stdout)


def runs(query):
    """舊的在前面"""
    found = ask(f"{FLOW}?{query}&per_page=100")["workflow_runs"][::-1]
    for run in found:
        if run["status"] != "completed":
            print(f"還沒跑完：https://github.com/poyilee1030/learn-openbmc/actions/runs/{run['id']}", file=sys.stderr)
            raise SystemExit(2)
    return found


def jobs(run):
    return ask(f"actions/runs/{run['id']}/jobs?per_page=100")["jobs"]


def red(run):
    return [job["name"] for job in jobs(run) if job["conclusion"] == "failure"]


def row(name, result, good):
    table.append((name, result, good))


def minutes(run):
    start, end = (datetime.fromisoformat(run[key].replace("Z", "+00:00")) for key in ("run_started_at", "updated_at"))
    return int((end - start).total_seconds())


pull, commit = sys.argv[1:]

# --- 故意弄壞的 PR ---
page = ask(f"pulls/{pull}")
tried = runs(f"event=pull_request&branch={page['head']['ref']}")
for run in tried:
    title = run["head_commit"]["message"].splitlines()[0]
    names = red(run)
    if run is not tried[-1]:
        row(title, "紅了：" + "、".join(names) if names else f"沒有紅（{run['conclusion']}）", run["conclusion"] == "failure" and bool(names))
    elif run["conclusion"] == "success":
        row(title, f"全綠，{len(jobs(run))} 個 job", True)
    else:
        row(title, "修好了還是紅的：" + "、".join(names), False)
state = "合併了" if page["merged"] else {"closed": "關掉了，沒有合併", "open": "還開著"}[page["state"]]
row(f"故意弄壞的 PR #{pull}", f"推了 {len(tried)} 次，{state}", len(tried) > 1 and page["state"] == "closed" and not page["merged"])

# --- 同一個 commit 連跑十次。有紅過的都算，不能只挑綠的 ---
commit = ask(f"commits/{commit}")["sha"]  # 找執行紀錄時只認完整的 40 個字，給短的會說一次都沒有
again = runs(f"event=workflow_dispatch&head_sha={commit}")
bad = [run for run in again if run["conclusion"] != "success" or run["run_attempt"] != 1]
said = f"{len(again)} 次，"
if bad:
    said += f"{len(bad)} 次紅了或重跑過：" + "；".join(f"{run['id']} {'、'.join(red(run)) or run['conclusion']}" for run in bad)
elif again:
    said += "全綠，每次 " + "到 ".join(f"{s // 60} 分 {s % 60} 秒" for s in sorted({min(map(minutes, again)), max(map(minutes, again))}))
row("同一個 commit 連跑", said, len(again) >= TIMES and not bad)

print("| 檢查 | 結果 | 符合 |\n| --- | --- | --- |")
for name, result, good in table:
    print(f"| {name} | {result} | {'✅' if good else '❌'} |")
raise SystemExit(0 if all(good for *_, good in table) else 1)
EOF
