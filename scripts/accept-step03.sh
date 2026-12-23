#!/bin/bash
# Step 3 的驗收：開一台 BMC，用 tools/bmc-status 問電源狀態，再用 obmcutil 開機，
# 一路問到狀態停下來，最後和 BMC 自己的說法比。結果是 Markdown 表格，印在 stdout。
# 約三到五分鐘。
#
#   scripts/accept-step03.sh [-s 秒] QEMU IMAGE
#
#   -s 秒   狀態多久沒有再變，就算停下來了，預設 40。
#           開機失敗會自己重試，兩次之間最久有 15 秒左右沒有動靜，所以不能太短
#
# 需要：sudo apt install qemu-system-arm sshpass ipmitool
#
# 結束碼：0 = 全部符合，1 = 有任何一項不符合，2 = 用法或環境有問題，130 = 按了 Ctrl+C
set -u

usage() { sed -n '2,/^set/s/^# \{0,1\}//p' "$0" >&2; exit 2; }
HERE=$(cd "$(dirname "$0")" && pwd) || exit 2
STATUS=$HERE/../tools/bmc-status
QUIET=40
INSIDE=
while getopts s:x opt; do
    case $opt in
        s) QUIET=$OPTARG ;;
        x) INSIDE=1 ;; # 內部用：BMC 已經開好了，由 boot-bmc.sh 帶著這個選項再叫一次自己
        *) usage ;;
    esac
done
shift $((OPTIND - 1))
[[ $QUIET =~ ^[1-9][0-9]*$ ]] || usage

if [ -z "$INSIDE" ]; then
    [ $# -eq 2 ] || usage
    command -v ipmitool > /dev/null || { echo "找不到 ipmitool，Ubuntu 用 sudo apt install ipmitool" >&2; exit 2; }
    # 開機、等 Ready、關機都交給 Step 1 的腳本。exec 讓 Ctrl+C 和結束碼直接歸它管
    exec "$HERE/boot-bmc.sh" -q "$1" "$2" -- "$HERE/accept-step03.sh" -x -s "$QUIET"
fi

# --- 從這裡開始，BMC 已經到 Ready ---
FAILED=0
TABLE=
row() { # row <檢查> <結果> <符不符合，0 是符合>
    local mark=✅
    [ "$3" -eq 0 ] || { mark=❌; FAILED=1; }
    TABLE+="| $1 | $2 | $mark |"$'\n'
}

bmc() { # 在 BMC 上執行指令。選項的理由見 boot-bmc.sh
    timeout --foreground 60 sshpass -p 0penBmc ssh -F /dev/null -p 2222 -o StrictHostKeyChecking=no \
        -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR -o PubkeyAuthentication=no root@127.0.0.1 "$@" < /dev/null
}

ask() { # 問一次。ANSWER 是「主機 機殼 IPMI」三個說法，CODE 是結束碼
    local output
    # 開機途中 BMC 很忙，預設的 10 秒不夠：實測有一次四頁沒回答完
    output=$("$STATUS" -t 30 2>&1)
    CODE=$?
    ANSWER=$(awk '/^(Redfish|IPMI) +(主機|機殼) /{printf "%s%s", sep, $3; sep=" "}' <<< "$output")
    [ $CODE -le 1 ] || echo "$output" >&2
}

truth() { # BMC 自己的說法：HOST 和 CHASSIS，還有照它們推出來 bmc-status 該回的結束碼 WANT
    local state
    state=$(bmc obmcutil state)
    HOST=$(sed -n 's/^CurrentHostState *:.*\.//p' <<< "$state")
    CHASSIS=$(sed -n 's/^CurrentPowerState *:.*\.//p' <<< "$state")
    case $HOST/$CHASSIS in
        Off/Off | Running/On) WANT=0 ;;
        ?*/?*) WANT=1 ;;
        *) WANT="沒問到" ;; # SSH 失敗，和什麼都不會相等
    esac
}

# 1. 什麼都還沒動：兩邊都要說關機，BMC 自己也要這樣說
ask
truth
[ "$CODE/$ANSWER" = "0/Off Off off" ] && [ "$HOST/$CHASSIS" = Off/Off ]
row "剛到 Ready" "bmc-status：$ANSWER，結束碼 $CODE；obmcutil：主機 $HOST，機殼 $CHASSIS" $?

# 2. 密碼不對：要說問不到（2），不能說成不一致（1）
denied=$(BMC_PASSWORD=wrong "$STATUS" 2>&1)
code=$?
[ $code -eq 2 ] && grep -q '^Redfish 問不到.*401' <<< "$denied" && grep -q '^IPMI 問不到.*Unable to establish' <<< "$denied"
row "密碼不對" "結束碼 $code，兩邊都說問不到" $?

# 3. 開機，一路問到停下來。Romulus 在 QEMU 裡開不起來，重點是看兩邊怎麼說
echo "obmcutil poweron 之後，狀態改變的時間："
echo
echo "| 秒 | Redfish 主機 | Redfish 機殼 | IPMI 機殼 | 結束碼 |"
echo "| --- | --- | --- | --- | --- |"
bmc obmcutil poweron > /dev/null
code=$?
row "obmcutil poweron" "指令送出，結束碼 $code" $code
start=$SECONDS
changed=$SECONDS
last=
asked=0
differed=0
unanswered=0
while [ $((SECONDS - changed)) -lt "$QUIET" ] && [ $((SECONDS - start)) -lt 300 ]; do
    ask
    asked=$((asked + 1))
    [ $CODE -ne 1 ] || differed=$((differed + 1))
    [ $CODE -ne 2 ] || unanswered=$((unanswered + 1))
    if [ "$ANSWER" != "$last" ]; then
        echo "| $((SECONDS - start)) | ${ANSWER// / | } | $CODE |"
        last=$ANSWER
        changed=$SECONDS
    fi
    sleep 0.5
done
echo
# 至少要抓到一次不一致，不然代表 poweron 沒有作用，或工具什麼都看不出來
[ $differed -gt 0 ] && [ $unanswered -eq 0 ]
row "開機過程" "問了 $asked 次，$differed 次不一致，$unanswered 次問不到" $?

# 4. 停下來之後，工具的判斷要和 BMC 自己的說法相符。停在 Off 或 Quiesced 都有可能，所以不寫死
ask
truth
[ "$CODE" = "$WANT" ]
row "停下來之後" "bmc-status：$ANSWER，結束碼 $CODE；obmcutil：主機 $HOST，機殼 $CHASSIS" $?

echo "| 檢查 | 結果 | 符合 |"
echo "| --- | --- | --- |"
printf %s "$TABLE"
exit $FAILED
