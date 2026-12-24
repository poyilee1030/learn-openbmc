#!/bin/bash
# Step 1 的驗收：同一個 image 連續開機幾次，再用三種壞掉的 image 確認會在時限內失敗。
# 每次結束後都檢查有沒有留下 QEMU。結果是 Markdown 表格，印在 stdout。
#
#   scripts/accept-step01.sh [-n 次數] QEMU IMAGE
#
#   -n 次數   好的 image 開機幾次，預設 5
#
# 結束碼：0 = 全部符合，1 = 有任何一項不符合，2 = 用法或環境有問題，130 = 按了 Ctrl+C
set -u

RUNS=5
usage() { sed -n '2,/^set/s/^# \{0,1\}//p' "$0" >&2; exit 2; }
while getopts n: opt; do
    case $opt in
        n) RUNS=$OPTARG ;;
        *) usage ;;
    esac
done
shift $((OPTIND - 1))
[[ $# -eq 2 && $RUNS =~ ^[1-9][0-9]*$ ]] || usage
QEMU=$1
IMAGE=$2
BOOT=$(dirname "$0")/boot-bmc.sh

# 用執行檔的名稱找，不寫死，換成別的檔名時才不會永遠找不到。
# kernel 只記前 15 個字元，qemu-system-arm 剛好 15 個
NAME=$(basename "$QEMU")
NAME=${NAME:0:15}
leftover() { pgrep -x "$NAME"; }
if leftover > /dev/null; then
    echo "已經有 $NAME 在跑，先關掉它，不然分不出是誰留下的" >&2
    exit 2
fi
DIR=$(mktemp -d) || exit 2
trap 'rm -rf "$DIR"' EXIT
# 沒有這幾行的話，Ctrl+C 只會中斷正在開的那一台，接著又開下一台
trap 'exit 129' HUP
trap 'exit 130' INT
trap 'exit 143' TERM
FAILED=0
: > "$DIR/table"

row() { # row <名稱> <結果> <符不符合，0 是符合> <說明>
    local mark=✅
    [ "$3" -eq 0 ] || { mark=❌; FAILED=1; }
    echo "| $1 | $2 | $mark | $4 |" | tee -a "$DIR/table" >&2
}
no_leftover() { # no_leftover <名稱>
    local pids
    pids=$(leftover) && row "$1" "留下 QEMU：${pids//$'\n'/ }" 1 "結束後不該有 $NAME"
}

report() { # 印出 Markdown 結果。沒開成功也要印，那時最需要看
    # 秒數跟著 CPU 走，GitHub 每次給的機器也可能不同，所以一起印出來
    echo "CPU: $(sed -n 's/^model name.*: //p' /proc/cpuinfo | head -1)"
    grep -hE '^(QEMU|SHA-256|VERSION_ID): ' "$DIR/run1"
    echo "$RUNS 次開機的範圍（秒），從啟動 QEMU 算：登入提示 $(range login)；Ready $(range Ready)"
    echo "從 kernel 啟動算，BMC 自己記的：multi-user $(range multi-user)"
    echo
    echo "| 檢查 | 結果 | 符合 | 說明 |"
    echo "| --- | --- | --- | --- |"
    cat "$DIR/table"
}

# --- 好的 image ---
for ((i = 1; i <= RUNS; i++)); do
    "$BOOT" -q "$QEMU" "$IMAGE" > "$DIR/run$i"
    code=$?
    cat "$DIR/run$i" >&2
    if [ $code -eq 2 ]; then exit 2; fi # 環境有問題，後面不用跑了
    login=$(sed -n 's/^login: //p' "$DIR/run$i")
    ready=$(sed -n 's/^Ready: //p' "$DIR/run$i")
    multi=$(sed -n 's/^multi-user: //p' "$DIR/run$i")
    grep -q '^CurrentBMCState: .*\.BMCState\.Ready$' "$DIR/run$i" || code=1
    row "第 $i 次開機" "Ready ${ready:-沒到}" $code "登入提示 ${login:-沒出現}，multi-user ${multi:-沒有}"
    no_leftover "第 $i 次開機"
done

# 開機秒數的範圍，之後每一步拿來對照
range() { sed -n "s/^$1: \([0-9.]*\) 秒/\1/p" "$DIR"/run* | sort -n | sed -n '1p;$p' | paste -sd'~'; }
slowest=$(range Ready)
slowest=${slowest#*~}
if [ -z "$slowest" ]; then
    echo "沒有一次開到 Ready，壞 image 的部分不用測了" >&2
    report
    exit 1
fi

# --- 壞掉的 image ---
# 時限給最慢一次的兩倍。給太短的話，好的 image 也會失敗，這一段就什麼都沒證明
limit=$((${slowest%.*} * 2))
size=$(stat -c %s "$IMAGE")

prepare() {
    head -c 1M "$IMAGE" > "$DIR/short.mtd" && # 下載到一半：大小不對
        truncate -s "$size" "$DIR/blank.mtd" && # 大小對，內容全是 0
        # 只弄壞 kernel：Romulus 的從 512 KiB 開始，AST2600 的從 1 MiB 開始，清掉 2 MiB 處的 64 KiB，兩種都在中間
        cp "$IMAGE" "$DIR/kernel.mtd" &&
        dd if=/dev/zero of="$DIR/kernel.mtd" bs=64K seek=32 count=1 conv=notrunc status=none
}
prepare || { echo "準備不了壞掉的 image，磁碟滿了嗎？" >&2; exit 2; }

for broken in short blank kernel; do
    case $broken in
        short) name="只有前 1 MiB" reason="block backend provides" ;;
        blank) name="內容全是 0" reason="還沒到 Ready" ;;
        kernel) name="kernel 被清掉 64 KiB" reason="Bad Data Hash" ;;
    esac
    began=$SECONDS
    echo "=== 壞 image：$name" >&2
    "$BOOT" -q "$QEMU" -t $limit "$DIR/$broken.mtd" > /dev/null 2> "$DIR/err"
    code=$?
    took=$((SECONDS - began))
    cat "$DIR/err" >&2
    # 結束碼一定要是 1：0 是誤判成功，2 是環境有問題。多 10 秒留給複製 image 和清理
    # 原因也要對，不然磁碟滿了、port 被佔住這種失敗，會被當成「壞 image 有擋下來」
    [ $code -eq 1 ] && [ $took -le $((limit + 10)) ] && grep -q "$reason" "$DIR/err"
    row "壞 image：$name" "$took 秒後結束，結束碼 $code" $? "$(head -1 "$DIR/err")"
    no_leftover "壞 image：$name"
done

report
exit $FAILED
