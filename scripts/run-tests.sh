#!/bin/bash
# 跑 tests/ 裡的每一支測試，最後列出一張表。每個 PR 都會跑，在自己的電腦上也可以跑。
#
#   scripts/run-tests.sh [-n 次數] [-p 第幾份/共幾份] [檔案...]
#
#   -n 次數         每一支連跑幾次，預設 1。有時綠有時紅的就是不穩定的測試，跑很多次才看得到
#   -p 第幾份/共幾份  分給好幾台機器一起跑，例如 -p 1/4
#   檔案            只跑這幾支。沒給就是全部，但不含 test_accept_step05.py
#
# test_accept_step05.py 要十分鐘，測的是 accept-step05.sh 抓不抓得到壞的計數器。
# 那支腳本和 boot-counter/ 都沒改的話，結果不會變，所以由 step05.yml 在改到的時候跑。
#
# 有的測試要用到別的工具，全部的套件：
#   sudo apt install git g++ meson pkg-config libgtest-dev python3-yaml gdb gdb-multiarch zstd sshpass squashfs-tools
#
# 結束碼：0 = 全過，1 = 有紅的，2 = 用法有問題，130 = 按了 Ctrl+C
set -u
export LC_ALL=C.UTF-8

usage() { sed -n '2,/^set/s/^# \{0,1\}//p' "$0" >&2; exit 2; }
TIMES=1
PART=1/1
while getopts n:p: opt; do
    case $opt in
        n) TIMES=$OPTARG ;;
        p) PART=$OPTARG ;;
        *) usage ;;
    esac
done
shift $((OPTIND - 1))
[[ $TIMES =~ ^[1-9][0-9]*$ && $PART =~ ^([1-9][0-9]*)/([1-9][0-9]*)$ ]] || usage
WHICH=${BASH_REMATCH[1]}
PARTS=${BASH_REMATCH[2]}
[ "$WHICH" -le "$PARTS" ] || usage
cd "$(dirname "$0")/.." || exit 2

SLOW=tests/test_accept_step05.py
FILES=("$@")
LEFT=
if [ $# -eq 0 ]; then
    for file in tests/test_*.py; do
        if [ "$file" = $SLOW ]; then LEFT=${SLOW#tests/}; else FILES+=("$file"); fi
    done
fi
for file in "${FILES[@]}"; do
    [ -f "$file" ] || { echo "找不到 $file" >&2; exit 2; }
done

LOG=$(mktemp) || exit 2
CHILD=
# shellcheck disable=SC2317
cleanup() { # 把還在跑的測試，和它開的每一支程式，都停掉。先送一次 Ctrl+C 讓它收拾，五秒還不走就強制結束
    trap '' HUP INT TERM
    if [ -n "$CHILD" ]; then
        kill -INT -- "-$CHILD" 2> /dev/null
        for _ in {1..50}; do
            kill -0 -- "-$CHILD" 2> /dev/null || break
            sleep 0.1
        done
        kill -KILL -- "-$CHILD" 2> /dev/null
        wait "$CHILD" 2> /dev/null
    fi
    rm -f "$LOG"
}
trap cleanup EXIT
trap 'exit 129' HUP
trap 'exit 130' INT
trap 'exit 143' TERM

FAILED=0
TABLE=
now_ms() { local t=${EPOCHREALTIME/[.,]/}; echo $((t / 1000)); }
for ((i = WHICH - 1; i < ${#FILES[@]}; i += PARTS)); do
    file=${FILES[i]}
    red=0
    began=$(now_ms)
    for ((n = 1; n <= TIMES; n++)); do
        # 放到背景再 wait，按 Ctrl+C 才不用等它跑完。背景的程式預設不理 Ctrl+C，底下的也跟著不理，
        # 測 Ctrl+C 的那幾條就會一直等，所以用 env 改回來。-v 才會說跳過的原因。
        # setsid 讓每一支測試自己一組：要停的時候停得乾淨，而且 Ctrl+C 只由 cleanup 送一次
        setsid env --default-signal=INT,QUIT python3 "$file" -v > "$LOG" 2>&1 &
        CHILD=$!
        wait $CHILD
        code=$?
        CHILD=
        ran=$(sed -n 's/^Ran \([0-9]*\) tests\{0,1\} in .*/\1/p' "$LOG" | tail -n 1)
        skipped=$(sed -n 's/^\(OK\|FAILED\) (.*skipped=\([0-9]*\).*/\2/p' "$LOG" | tail -n 1)
        if [ $code -ne 0 ] || [ "${ran:-0}" -eq 0 ]; then
            red=$((red + 1))
            echo "=== $file 紅了，結束碼 $code" >&2
            cat "$LOG" >&2
        elif [ -n "$skipped" ]; then
            echo "=== $file 跳過了幾條" >&2
            grep -a 'skipped' "$LOG" >&2
        fi
    done
    ms=$((($(now_ms) - began) / TIMES))
    said="${ran:-0} 條，"
    [ "${ran:-0}" -gt 0 ] || said="沒有跑到任何一條，"
    [ -z "$skipped" ] || said+="跳過 $skipped 條，"
    [ "$TIMES" -eq 1 ] || said="$TIMES 次裡紅了 $red 次，每次 $said"
    said+="$((ms / 1000)).$((ms % 1000 / 100)) 秒"
    mark=✅
    [ $red -eq 0 ] || { mark=❌; FAILED=1; }
    echo "$mark $file $said" >&2
    TABLE+="| $(basename "$file") | $said | $mark |"$'\n'
done

echo "| 測試 | 結果 | 符合 |"
echo "| --- | --- | --- |"
printf %s "$TABLE"
[ -z "$LEFT" ] || printf '\n%s 沒有跑，原因寫在 scripts/run-tests.sh 的開頭。\n' "$LEFT"
exit $FAILED
