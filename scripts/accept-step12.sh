#!/bin/bash
# Step 12 的驗收：同一個 image 連續開機幾次，看 console 上的五段是不是都在、加起來對不對，
# 並寫下每一段的範圍，和最慢的幾個服務。約十五分鐘。結果是 Markdown 表格，印在 stdout。
#
#   scripts/accept-step12.sh [-n 次數] QEMU IMAGE
#
#   -n 次數   用乾淨的 flash 開機幾次，預設 5。之後會再多開一次，接著用最後那一份 flash
#
# IMAGE 是 scripts/build-image.sh -E 編出來的 evb-learn.static.mtd。Romulus 沒有 SPL，不能用
# 需要：sudo apt install qemu-system-arm sshpass
#
# 結束碼：0 = 全部符合，1 = 有任何一項不符合，2 = 用法或環境有問題，130 = 按了 Ctrl+C
set -u

usage() { sed -n '2,/^set/s/^# \{0,1\}//p' "$0" >&2; exit 2; }
HERE=$(cd "$(dirname "$0")" && pwd) || exit 2
RUNS=5
INSIDE=
while getopts n:x opt; do
    case $opt in
        n) RUNS=$OPTARG ;;
        x) INSIDE=1 ;; # 內部用：BMC 已經開好了，由 boot-bmc.sh 帶著這個選項再叫一次自己
        *) usage ;;
    esac
done
shift $((OPTIND - 1))

if [ -n "$INSIDE" ]; then
    export BMC_PASSWORD=0penBmc # 你的 shell 裡可能設了別台 BMC 的密碼
    # 先拿時間軸：它要問 BMC，越晚問，BMC 越閒。後面那個要問每一個服務，十幾秒
    "$HERE/../tools/boot-timeline"
    code=$?
    echo "--- blame"
    "$HERE/../tools/bmc-analyze" blame || code=1
    exit $code
fi

[[ $# -eq 2 && $RUNS =~ ^[1-9][0-9]*$ ]] || usage
[ -r "$2" ] || { echo "找不到 image：$2" >&2; exit 2; }
DIR=$(mktemp -d) || exit 2
trap 'rm -rf "$DIR"' EXIT
trap 'exit 129' HUP
trap 'exit 130' INT
trap 'exit 143' TERM

boot() { # boot <名稱> <boot-bmc.sh 的選項和 image...>：輸出放在 $DIR/<名稱>
    local name=$1 code
    shift
    echo "=== $name" >&2
    "$HERE/boot-bmc.sh" -M ast2600-evb -q "$QEMU" "$@" -- "$HERE/accept-step12.sh" -x > "$DIR/$name"
    code=$?
    sed '/^--- blame/q' "$DIR/$name" >&2
    [ $code -ne 2 ] || exit 2
    [ $code -eq 0 ] || BAD+=" $name"
}
QEMU=$1
BAD= # 哪幾次的結束碼不是 0。表印得完整，QEMU 也可能關不掉
for ((i = 1; i < RUNS; i++)); do boot "run$i" "$2"; done
# 最後一次用 -k 留住 flash，再開一次：要看有什麼是只有第一次才要做的
cp "$2" "$DIR/flash.mtd" || exit 2
boot "run$RUNS" -k "$DIR/flash.mtd"
boot again -k "$DIR/flash.mtd"

echo "CPU: $(sed -n 's/^model name.*: //p' /proc/cpuinfo | head -n 1)"
python3 - "$DIR" "$RUNS" "$BAD" << 'END'
import re
import sys
from pathlib import Path
from statistics import median

folder, runs = Path(sys.argv[1]), int(sys.argv[2])
STAGES = ["通電", "SPL", "U-Boot", "kernel", "initramfs", "systemd"]


def seconds(text):
    """systemd-analyze 的寫法：1min 1.057s、17.676s、251ms。"""
    unit = {"min": 60, "s": 1, "ms": 0.001}
    return sum(float(n) * unit[u] for n, u in re.findall(r"([\d.]+)(min|ms|s)\b", text))


class Boot:
    def __init__(self, name):
        text = (folder / name).read_text()
        self.said = {m[1]: float(m[2]) for m in re.finditer(r"(?m)^(login|Ready): ([\d.]+) 秒", text)}
        table, _, blame = text.partition("--- blame")
        self.start, self.took = {}, {}
        for m in re.finditer(r"(?m)^(\S+) +(\d+\.\d\d)(?: +(\d+\.\d\d))?(?: |$)", table):
            self.start[m[1]] = float(m[2])
            if m[3]:
                self.took[m[1]] = float(m[3])
        early = re.search(r"比 console 上看到的早 (-?[\d.]+) 秒", table)
        self.early = early and float(early[1])
        self.blame = {m[2]: seconds(m[1]) for m in re.finditer(r"(?m)^ *((?:[\d.]+(?:min|ms|s) )+)(\S+)$", blame)}
        # 五段都有，而且照順序
        self.whole = list(self.took) == STAGES and "登入提示" in self.start


boots = [Boot(f"run{i}") for i in range(1, runs + 1)]
again = Boot("again")
rows = []


def row(name, result, ok):
    rows.append(f"| {name} | {result} | {'✅' if ok else '❌'} |")


def differences(name, values, low, high, explain):
    """values 是每一次開機差了幾秒，問不到的是 None。每一次都要在範圍裡。"""
    known = [round(v, 2) + 0.0 for v in values if v is not None]  # + 0.0：不要印出 -0.00
    result = f"{min(known):.2f} 到 {max(known):.2f} 秒" if known else "量不到"
    row(name, f"{explain} {result}", len(known) == len(values) and all(low <= v <= high for v in known))


row("每一次都順利結束", f"不順利的：{sys.argv[3].strip()}" if sys.argv[3] else f"{runs + 1} 次，結束碼都是 0", not sys.argv[3])
count = sum(b.whole for b in boots)
row("五段都有起點", f"{runs} 次開機裡有 {count} 次", count == runs)

# boot-bmc.sh 自己每 0.5 秒看一次登入提示，不看時間軸。Step 8 的秒數就是它量的
differences("加起來就是登入提示", [b.said["login"] - sum(b.took.values()) if b.whole and "login" in b.said else None
                                    for b in boots], -1, 1, "boot-bmc.sh 看到的，比六段的總和晚")
# 它問 Ready 要連一次 SSH，那時 BMC 正忙，所以一定比較晚。最久量過 15.94 秒
differences("Ready 對得上", [b.said["Ready"] - b.start["Ready"] if "Ready" in b.start and "Ready" in b.said else None
                             for b in boots], -0.5, 30, "boot-bmc.sh 問到的，比 BMC 自己記的晚")
differences("systemd 的起點對得上", [b.early for b in boots], 0, 1, "console 上看到的，比 systemd 自己記的晚")

services = [{k: v for k, v in b.blame.items() if k.endswith(".service")} for b in boots]
slowest = [max(s, key=s.get) for s in services if s]
row("最慢的服務", "、".join(dict.fromkeys(slowest)) or "問不到", len(slowest) == runs)

first = [b.start["Ready"] for b in boots if "Ready" in b.start]
second = again.start.get("Ready")
# 第一次開機多做的事，見 docs/baseline.md 的 Step 12。它靠運氣，偶爾有一次和第二次開機一樣快，所以比中位數
row("同一份 flash 再開一次比較快", f"第一次開機 {min(first):.2f} 到 {max(first):.2f} 秒到 Ready，中位數 {median(first):.2f}，"
    f"再開一次 {second:.2f} 秒" if first and second else "量不到",
    len(first) == runs and second is not None and second < median(first))

whole = [b for b in boots if b.whole]
if whole:
    print("\n每一段花幾秒：\n\n| 哪一段 | 乾淨的 flash，"
          f"{len(whole)} 次 | 同一份 flash 再開一次 |\n| --- | --- | --- |")
    for name in STAGES:
        took = [b.took[name] for b in whole]
        print(f"| {name} | {min(took):.2f} 到 {max(took):.2f} | {again.took.get(name, float('nan')):.2f} |")
    for name in ("登入提示", "multi-user", "Ready"):
        at = [b.start[name] for b in whole if name in b.start]
        if at:
            print(f"| 從通電到{'' if name == '登入提示' else ' '}{name} | {min(at):.2f} 到 {max(at):.2f} | "
                  f"{again.start.get(name, float('nan')):.2f} |")
if all(services):
    print(f"\n最慢的五個服務，照 {runs} 次的中位數排，秒數是 BMC 自己的時鐘：\n"
          "\n| 服務 | 最快 | 中位數 | 最慢 |\n| --- | --- | --- | --- |")
    table = []
    for name in set.intersection(*map(set, services)):
        took = sorted(s[name] for s in services)
        table.append((median(took), name, took))
    for middle, name, took in sorted(table, reverse=True)[:5]:
        print(f"| `{name}` | {took[0]:.1f} | {middle:.1f} | {took[-1]:.1f} |")
print("\n| 檢查 | 結果 | 符合 |\n| --- | --- | --- |")
print("\n".join(rows))
sys.exit("❌" in "".join(rows))
END
