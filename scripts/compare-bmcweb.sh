#!/bin/bash
# 在同一台 BMC 上，輪流換上改之前和改之後的 bmcweb，看停掉 Settings 時 Redfish 怎麼回答。約五分鐘。
# 結果是 Markdown 表格，印在 stdout。Step 18 的 patch 用它確認真的修好了，不是只有單元測試過。
#
#   scripts/compare-bmcweb.sh QEMU IMAGE 改之前 改之後
#
#   改之前、改之後   兩個 bmcweb 的執行檔，用 scripts/build-bmcweb.sh 編。要和 IMAGE 是同一塊板子的
#
# IMAGE 不會被改到。要開哪一塊板子看環境變數 BMC_MACHINE，沒設是 Romulus。
# 需要：sudo apt install qemu-system-arm sshpass curl
#
# 結束碼：0 = 全部符合，1 = 有任何一項不符合，2 = 用法或環境有問題，130 = 按了 Ctrl+C
set -u

usage() { sed -n '2,/^set/s/^# \{0,1\}//p' "$0" >&2; exit 2; }
HERE=$(cd "$(dirname "$0")" && pwd) || exit 2
if [ "${1:-}" != -x ]; then # -x 是內部用的：BMC 已經開好了，由 boot-bmc.sh 帶著它再叫一次自己
    [ $# -eq 4 ] || usage
    for file in "$3" "$4"; do
        [ -f "$file" ] || { echo "沒有這個檔案：$file" >&2; exit 2; }
    done
    command -v curl > /dev/null || { echo "找不到 curl，Ubuntu 用 sudo apt install curl" >&2; exit 2; }
    exec "$HERE/boot-bmc.sh" -q "$1" "$2" -- "$HERE/compare-bmcweb.sh" -x "$3" "$4"
fi

# --- 從這裡開始，BMC 已經到 Ready ---
SETTINGS=xyz.openbmc_project.Settings.service
PAGE=/redfish/v1/Systems/system
FAILED=0
TABLE=
WORK=$(mktemp -d) || exit 2
trap 'rm -rf "$WORK"' EXIT
row() { # row <檢查> <結果> <0 = 符合>
    local mark=✅
    [ "$3" -eq 0 ] || { mark=❌ FAILED=1; }
    TABLE+="| $1 | $2 | $mark |"$'\n'
}
bmc() { # 選項的理由見 boot-bmc.sh。INPUT 是要送進去的檔案
    timeout --foreground 90 sshpass -p 0penBmc ssh -F /dev/null -p 2222 -o StrictHostKeyChecking=no \
        -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR -o PubkeyAuthentication=no root@127.0.0.1 "$@" < "${INPUT:-/dev/null}"
}
get() { # get <檔名>：拿那一頁，內容放進檔案，CODE 是狀態碼。D-Bus 等一個不回答的服務要 25 秒，所以給 90 秒
    local body
    body=$(curl -sk -m 90 -u root:0penBmc -w '\n%{http_code}' "https://127.0.0.1:2443$PAGE")
    CODE=${body##*$'\n'}
    printf %s "${body%$'\n'*}" > "$WORK/$1"
}
settle() { # settle <檔名>：等到這一頁是 200，而且 Settings 給的欄位有了
    for _ in {1..20}; do
        get "$1"
        [ "$CODE" != 200 ] || ! grep -q StopBootOnFault "$WORK/$1" || return 0
        sleep 3
    done
    return 1
}
differ() { # differ <檔名> <檔名>：第二份和第一份差在哪裡。「-」是少了，「+」是多了，「~」是值不同
    python3 - "$WORK/$1" "$WORK/$2" << 'EOF'
import json
import sys


def flat(value, path=""):
    if isinstance(value, dict) and value:
        return {k: v for key, one in value.items() for k, v in flat(one, f"{path}/{key}").items()}
    return {path[1:]: json.dumps(value)}


try:
    a, b = (flat(json.load(open(name))) for name in sys.argv[1:])
except ValueError:
    print("!不是JSON")
    raise SystemExit
print(*[f"-{key}" for key in a if key not in b], *[f"+{key}" for key in b if key not in a],
      *[f"~{key}" for key in a if key in b and a[key] != b[key]])
EOF
}
missing_only() { # missing_only <differ 的結果>：只少了欄位，沒有多也沒有變，而且少的有 StopBootOnFault
    [[ " $1 " == *" -Boot/StopBootOnFault "* ]] && ! grep -qE '(^| )[+~!]' <<< "$1"
}

try_one() { # try_one <改之前|改之後> <檔案> <停掉時該有的狀態碼>
    local want new code lost
    want=$(sha256sum < "$2" | cut -c1-12)
    # 可寫的那一區放不下，所以放在記憶體，再蓋住原來的位置，重開機就沒了。
    # 不能叫 /tmp/bmcweb：那是 bmcweb 自己的目錄，檔案會跑到裡面，蓋不上去，測到的還是原來那一支
    INPUT=$2 bmc 'cat > /tmp/try-bmcweb.new && chmod 755 /tmp/try-bmcweb.new'
    bmc "systemctl stop bmcweb.service bmcweb.socket; umount /usr/bin/bmcweb 2> /dev/null
mv /tmp/try-bmcweb.new /tmp/try-bmcweb && mount --bind /tmp/try-bmcweb /usr/bin/bmcweb
systemctl reset-failed bmcweb.service; systemctl start bmcweb.socket"
    settle "$1-開著"
    code=$?
    row "$1：Settings 開著" "$CODE" $code
    # 看正在執行的那一支，不是看檔案，不然測到的可能還是原來的
    # shellcheck disable=SC2016 # 要在 BMC 上展開
    new=$(bmc 'sha256sum < /proc/$(systemctl show -p MainPID --value bmcweb.service)/exe' | cut -c1-12)
    [ "$new" = "$want" ]
    row "$1：換上了" "SHA-256 ${new:-問不到}，要的是 $want" $?
    [ $code -eq 0 ] || return

    bmc "systemctl stop $SETTINGS"
    get "$1-停掉"
    [ "$CODE" = "$3" ]
    row "$1：停掉 Settings" "$CODE，應該是 $3" $?
    if [ "$3" = 200 ]; then
        lost=$(differ "$1-開著" "$1-停掉")
        missing_only "$lost"
        row "$1：停掉時 StopBootOnFault 不見，別的沒有變" "${lost:-沒有少}" $?
    fi
    bmc "systemctl start $SETTINGS"
    settle "$1-回來"
    code=$?
    lost=$(differ "$1-開著" "$1-回來")
    [ $code -eq 0 ] && [ -z "$lost" ]
    row "$1：再啟動 Settings" "$CODE，${lost:-和停掉之前一樣}" $?

    # 沒有這個服務，可以不算錯。服務在、卻不回答，還是要說有錯
    bmc "systemctl kill -s STOP $SETTINGS"
    get "$1-卡住"
    [ "$CODE" = 500 ]
    row "$1：Settings 卡住，不回答" "$CODE，應該是 500" $?
    bmc "systemctl kill -s CONT $SETTINGS"
    settle "$1-又回來" || row "$1：讓 Settings 繼續" "$CODE" 1
}

try_one 改之前 "$2" 500
try_one 改之後 "$3" 200
if [ -e "$WORK/改之前-開著" ] && [ -e "$WORK/改之後-開著" ]; then
    lost=$(differ 改之前-開著 改之後-開著)
    [ -z "$lost" ]
    row "Settings 開著時，兩支說的一樣" "${lost:-一個字都沒有差}" $?
fi
echo "bmcweb 的 log：" >&2
bmc "journalctl -u bmcweb.service --no-pager -o cat | grep -i 'error' | tail -n 12" >&2

echo "| 檢查 | 結果 | 符合 |"
echo "| --- | --- | --- |"
printf %s "$TABLE"
exit $FAILED
