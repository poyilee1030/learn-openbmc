#!/bin/bash
# Step 6 的驗收：自己編的 image 和官方的行為一不一樣。兩個輪流開機比時間，拆開來比內容，
# 再用自己編的跑一次 Step 3 和 Step 4 的驗收，最後確認 Hello World 版。約二十分鐘。
# 結果是 Markdown 表格，印在 stdout。
#
#   scripts/accept-step06.sh [-n 次數] QEMU 官方的IMAGE 自己編的IMAGE HELLO的IMAGE
#
#   -n 次數   兩個各開機幾次，預設 3
#
# 官方的要和自己編的是同一個 commit（image/openbmc.commit），不然差異可能只是版本不同。
# 需要：sudo apt install qemu-system-arm sshpass ipmitool curl squashfs-tools
#
# 結束碼：0 = 全部符合，1 = 有任何一項不符合，2 = 用法或環境有問題，130 = 按了 Ctrl+C
set -u

# 容差來自 docs/baseline.md 的 Step 1，單位是秒，只在同一台機器上有意義
LOGIN_SLACK=2.5
READY_SLACK=15
DAEMON=/usr/libexec/phosphor-state-manager/phosphor-bmc-state-manager

usage() { sed -n '2,/^set/s/^# \{0,1\}//p' "$0" >&2; exit 2; }
HERE=$(cd "$(dirname "$0")" && pwd) || exit 2
if [ "${1:-}" = -x ]; then
    # 內部用：BMC 已經開好了，由 boot-bmc.sh 帶著這個選項再叫一次自己。選項的理由見 boot-bmc.sh
    journal=$(timeout --foreground 60 sshpass -p 0penBmc ssh -F /dev/null -p 2222 -o StrictHostKeyChecking=no \
        -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR -o PubkeyAuthentication=no root@127.0.0.1 \
        journalctl --no-pager -u xyz.openbmc_project.State.BMC.service < /dev/null) || exit 1
    # 先確認真的有讀到 log，不然「沒有那句話」什麼都不能證明
    [ -n "$journal" ] || exit 1
    echo "hello: $(grep -c ': Hello World$' <<< "$journal")"
    grep ': Hello World$' <<< "$journal"
    exit 0
fi

RUNS=3
while getopts n: opt; do
    case $opt in
        n) RUNS=$OPTARG ;;
        *) usage ;;
    esac
done
shift $((OPTIND - 1))
[[ $# -eq 4 && $RUNS =~ ^[1-9][0-9]*$ ]] || usage
QEMU=$1
OFFICIAL=$2
OWN=$3
HELLO=$4
for image in "$OFFICIAL" "$OWN" "$HELLO"; do
    [ -f "$image" ] || { echo "找不到 image：$image" >&2; exit 2; }
done
[ ! "$OFFICIAL" -ef "$OWN" ] || { echo "官方的和自己編的是同一個檔案" >&2; exit 2; }

DIR=$(mktemp -d) || exit 2
trap 'rm -rf "$DIR"' EXIT
trap 'exit 129' HUP
trap 'exit 130' INT
trap 'exit 143' TERM
FAILED=0
TABLE=
# 要傳 $? 的時候先存進變數：同一行前面有 $(...) 的話，$? 會變成那個指令的結束碼
row() { # row <檢查> <結果> <符不符合，0 是符合>
    local mark=✅
    [ "$3" -eq 0 ] || { mark=❌; FAILED=1; }
    TABLE+="| $1 | $2 | $mark |"$'\n'
    echo "$mark $1：$2" >&2
}

boot() { # boot <名稱> <image>：開機，輸出接到 $DIR/名稱
    "$HERE/boot-bmc.sh" -q "$QEMU" "$2" -- "$HERE/accept-step06.sh" -x > "$DIR/now"
    local code=$?
    cat "$DIR/now" >> "$DIR/$1"
    cat "$DIR/now" >&2
    [ $code -ne 2 ] || exit 2 # port 被佔住、少了工具，後面不用跑了
    return $code
}
said() { sed -n "s/^$2: //p" "$DIR/$1" | sort -u | paste -sd'/'; }            # said <名稱> <欄位>
range() { sed -n "s/^$2: \([0-9.]*\) 秒/\1/p" "$DIR/$1" | sort -n | sed -n '1p;$p' | paste -sd' '; } # 最小 最大
within() { # within <欄位> <容差>：自己編的每一次，都落在官方的範圍加減容差裡
    # shellcheck disable=SC2046
    set -- "$2" $(range official "$1") $(range own "$1")
    [ $# -eq 5 ] && awk -v slack="$1" -v a="$2" -v b="$3" -v c="$4" -v d="$5" \
        'BEGIN { exit !(c >= a - slack - 1e-6 && d <= b + slack + 1e-6) }'
}

differences() { # differences <A> <B>：結束碼和 image-diff 相同，不能比的話就到這裡為止
    "$HERE/../tools/image-diff" "$1" "$2" | tee "$DIR/diff" >&2
    local code=${PIPESTATUS[0]}
    [ "$code" -ne 2 ] || exit 2
    return "$code"
}
listed() { sed -n 's/^\(不同\|只在前者\|只在後者\)  \([^ ]*\).*/\2/p' "$DIR/diff" | paste -sd' '; }

# 內容先比，只要幾秒。少了工具或拿錯檔案，不用等開完六次機才知道
differences "$OFFICIAL" "$OWN"
content=$?
content_said="$(grep '^檔案系統' "$DIR/diff")；名單以外的不同：$(listed | wc -w) 個 $(listed)"

# 1. 輪流開機：機器忽快忽慢時，兩邊會一起受影響
official=0
own=0
for ((i = 1; i <= RUNS; i++)); do
    boot official "$OFFICIAL" && official=$((official + 1))
    boot own "$OWN" && own=$((own + 1))
done
[ "$own" -eq "$RUNS" ]
ok=$?
row "自己編的到 Ready" "$RUNS 次裡有 $own 次" $ok

[ -n "$(said own VERSION_ID)" ] && [ "$(said official VERSION_ID)" = "$(said own VERSION_ID)" ]
ok=$?
row "版本" "官方 $(said official VERSION_ID)，自己編的 $(said own VERSION_ID)" $ok

[ "$official" -eq "$RUNS" ] && within login $LOGIN_SLACK && within Ready $READY_SLACK
ok=$?
row "開機時間" "登入提示：官方 $(range official login)，自己編的 $(range own login)；Ready：官方 $(range official Ready)，自己編的 $(range own Ready)" $ok

# 2. 內容
row "內容和官方比" "$content_said" $content

# 3. 前幾步的驗收，一個字都不改，只換 image
for step in 3 4; do
    "$HERE/accept-step0$step.sh" "$QEMU" "$OWN" > "$DIR/step"
    code=$?
    cat "$DIR/step" >&2
    row "Step $step 的驗收" "$(grep -c '✅' "$DIR/step") 項符合，$(grep -c '❌' "$DIR/step") 項不符合" $code
done

# 4. Hello World：改過的有，沒改過的沒有
boot hello "$HELLO"
code=$?
[ $code -eq 0 ] && [ "$(said hello hello)" = 1 ] && [ "$(said own hello)" = 0 ]
ok=$?
row "Hello World" "改過的 journal 裡有 $(said hello hello) 次，沒改過的 $(said own hello) 次" $ok
differences "$OWN" "$HELLO"
[ "$(listed)" = "$DAEMON" ]
ok=$?
row "Hello World 改到的檔案" "$(listed)" $ok

echo "CPU: $(sed -n 's/^model name.*: //p' /proc/cpuinfo | head -n 1)"
grep -h '^QEMU: ' "$DIR/own" | head -n 1
echo "SHA-256: 官方 $(sha256sum < "$OFFICIAL" | cut -c1-12)，自己編的 $(sha256sum < "$OWN" | cut -c1-12)，Hello World $(sha256sum < "$HELLO" | cut -c1-12)"
echo
echo "| 檢查 | 結果 | 符合 |"
echo "| --- | --- | --- |"
printf %s "$TABLE"
exit $FAILED
