#!/bin/bash
# Step 3 的驗收：開一台 BMC，用 tools/bmc-status 問電源狀態，再用 obmcutil 開機，
# 一路問到狀態停下來，最後和 BMC 自己的說法比。結果是 Markdown 表格，印在 stdout。
# 約三到五分鐘。
#
#   scripts/accept-step03.sh [-s 秒] [-m 秒] [-w 秒] QEMU IMAGE
#
#   -s 秒   狀態多久沒有再變，就算停下來了，預設 40。
#           開機失敗會自己重試，兩次之間最久有 15 秒左右沒有動靜，所以不能太短
#   -m 秒   最多等多久，預設 300。到了還在變，就算沒過
#   -w 秒   剛到 Ready 時，最多等多久才問得到，預設 60。Romulus 第一次就問得到；
#           板子的資料要先認出來才有的 BMC，Redfish 晚幾秒才說得出機殼
#
# 預設開 Romulus。別塊板子用 BMC_MACHINE 指定 QEMU 的 machine，見 boot-bmc.sh
#
# 需要：sudo apt install qemu-system-arm sshpass ipmitool
#
# 結束碼：0 = 全部符合，1 = 有任何一項不符合，2 = 用法或環境有問題，130 = 按了 Ctrl+C
set -u

usage() { sed -n '2,/^set/s/^# \{0,1\}//p' "$0" >&2; exit 2; }
HERE=$(cd "$(dirname "$0")" && pwd) || exit 2
STATUS=$HERE/../tools/bmc-status
QUIET=40
MAX=300
WAIT=60
INSIDE=
while getopts s:m:w:x opt; do
    case $opt in
        s) QUIET=$OPTARG ;;
        m) MAX=$OPTARG ;;
        w) WAIT=$OPTARG ;;
        x) INSIDE=1 ;; # 內部用：BMC 已經開好了，由 boot-bmc.sh 帶著這個選項再叫一次自己
        *) usage ;;
    esac
done
shift $((OPTIND - 1))
[[ $QUIET =~ ^[1-9][0-9]*$ && $MAX =~ ^[1-9][0-9]*$ && $WAIT =~ ^[1-9][0-9]*$ ]] || usage

if [ -z "$INSIDE" ]; then
    [ $# -eq 2 ] || usage
    command -v ipmitool > /dev/null || { echo "找不到 ipmitool，Ubuntu 用 sudo apt install ipmitool" >&2; exit 2; }
    # 開機、等 Ready、關機都交給 Step 1 的腳本。exec 讓 Ctrl+C 和結束碼直接歸它管
    exec "$HERE/boot-bmc.sh" -q "$1" "$2" -- "$HERE/accept-step03.sh" -x -s "$QUIET" -m "$MAX" -w "$WAIT"
fi

# --- 從這裡開始，BMC 已經到 Ready ---
export BMC_PASSWORD=0penBmc # 你的 shell 裡可能設了別台 BMC 的密碼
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

truth() { # BMC 自己的說法：HOST 和 CHASSIS，還有照它們換算，bmc-status 該說的 WANT
    local state system chassis ipmi=off code=1
    state=$(bmc obmcutil state)
    HOST=$(sed -n 's/^CurrentHostState *:.*\.//p' <<< "$state")
    CHASSIS=$(sed -n 's/^CurrentPowerState *:.*\.//p' <<< "$state")
    # 換算規則照 bmcweb 的 systems.hpp、chassis.hpp 和 phosphor-host-ipmid 的 chassishandler.cpp，
    # 不是照 bmc-status，不然它換算錯了也看不出來
    case $HOST in
        Running | Quiesced | DiagnosticMode) system=On ;;
        TransitioningToRunning) system=PoweringOn ;;
        TransitioningToOff) system=PoweringOff ;;
        *) system=Off ;;
    esac
    chassis=${CHASSIS/TransitioningTo/Powering}
    case $CHASSIS in On | TransitioningToOff) ipmi=on ;; esac
    case $system/$chassis/$ipmi in On/On/on | Off/Off/off) code=0 ;; esac
    WANT="$code/$system $chassis $ipmi"
    [ -n "$HOST" ] && [ -n "$CHASSIS" ] || WANT="沒問到" # SSH 失敗，和什麼都不會相等
}

# 1. 什麼都還沒動：兩邊都要說關機，BMC 自己也要這樣說。
# 只等「問不到」（2），兩邊說的不一樣（1）不等，不然會把它蓋過去
start=$SECONDS
late=
ask
while [ $CODE -eq 2 ] && [ $((SECONDS - start)) -lt "$WAIT" ]; do
    sleep 0.5
    ask
    late="等了 $((SECONDS - start)) 秒才問得到。"
done
[ $CODE -ne 2 ] || late=
truth
[ "$CODE/$ANSWER" = "0/Off Off off" ] && [ "$WANT" = "0/Off Off off" ]
row "剛到 Ready" "${late}bmc-status：$ANSWER，結束碼 $CODE；obmcutil：主機 $HOST，機殼 $CHASSIS" $?

# 2. 密碼不對：要說問不到（2），不能說成不一致（1）
denied=$(BMC_PASSWORD=wrong "$STATUS" -t 30 2>&1)
code=$?
if [ $code -eq 2 ] && grep -q '^Redfish 問不到.*401' <<< "$denied" &&
    grep -q '^IPMI 問不到.*Unable to establish' <<< "$denied"; then
    row "密碼不對" "結束碼 $code，兩邊都說問不到" 0
else
    echo "$denied" >&2
    row "密碼不對" "結束碼 $code，或原因不是密碼" 1
fi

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
while [ $((SECONDS - changed)) -lt "$QUIET" ] && [ $((SECONDS - start)) -lt "$MAX" ]; do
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

# 4. 停下來之後，工具說的三個詞和結束碼，都要和 BMC 自己的說法相符。停在哪裡不一定，所以不寫死
if [ $((SECONDS - changed)) -ge "$QUIET" ]; then
    ask
    truth
    [ "$CODE/$ANSWER" = "$WANT" ]
    row "停下來之後" "bmc-status：$ANSWER，結束碼 $CODE；obmcutil：主機 $HOST，機殼 $CHASSIS" $?
else
    row "停下來之後" "等了 $MAX 秒還在變，沒辦法比" 1
fi

echo "| 檢查 | 結果 | 符合 |"
echo "| --- | --- | --- |"
printf %s "$TABLE"
exit $FAILED
