#!/bin/bash
# Step 4 的驗收：開一台 BMC，用 tools/redfish-trace 比對追蹤表，再一個一個停掉 daemon，
# 看 Redfish 少了什麼，最後錄一次電源狀態改變的 signal。結果是 Markdown 表格，印在 stdout。
# 約四分鐘。
#
#   scripts/accept-step04.sh [-s 秒] QEMU IMAGE
#
#   -s 秒   送出開機指令後，錄 signal 錄多久，預設 30。實測約 15 秒會走完一次「開、失敗、關」
#
# 需要：sudo apt install qemu-system-arm sshpass curl。要能連到 GitHub，檢查追蹤表的行號
#
# 結束碼：0 = 全部符合，1 = 有任何一項不符合，2 = 用法或環境有問題，130 = 按了 Ctrl+C
set -u

usage() { sed -n '2,/^set/s/^# \{0,1\}//p' "$0" >&2; exit 2; }
HERE=$(cd "$(dirname "$0")" && pwd) || exit 2
TRACE=$HERE/../tools/redfish-trace
RECORD=30
INSIDE=
while getopts s:x opt; do
    case $opt in
        s) RECORD=$OPTARG ;;
        x) INSIDE=1 ;; # 內部用：BMC 已經開好了，由 boot-bmc.sh 帶著這個選項再叫一次自己
        *) usage ;;
    esac
done
shift $((OPTIND - 1))
[[ $RECORD =~ ^[0-9]+$ ]] || usage

if [ -z "$INSIDE" ]; then
    [ $# -eq 2 ] || usage
    command -v curl > /dev/null || { echo "找不到 curl，Ubuntu 用 sudo apt install curl" >&2; exit 2; }
    # 開機、等 Ready、關機都交給 Step 1 的腳本。exec 讓 Ctrl+C 和結束碼直接歸它管
    exec "$HERE/boot-bmc.sh" -q "$1" "$2" -- "$HERE/accept-step04.sh" -x -s "$RECORD"
fi

# --- 從這裡開始，BMC 已經到 Ready ---
export BMC_PASSWORD=0penBmc # 你的 shell 裡可能設了別台 BMC 的密碼
O=xyz.openbmc_project
FAILED=0
TABLE=
# 要傳 $? 的時候先存進變數：同一行前面有 $(...) 的話，$? 會變成那個指令的結束碼
row() { # row <檢查> <結果> <符不符合，0 是符合>
    local mark=✅
    [ "$3" -eq 0 ] || { mark=❌; FAILED=1; }
    TABLE+="| $1 | $2 | $mark |"$'\n'
}

bmc() { # 在 BMC 上執行指令。選項的理由見 boot-bmc.sh
    timeout --foreground 90 sshpass -p 0penBmc ssh -F /dev/null -p 2222 -o StrictHostKeyChecking=no \
        -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR -o PubkeyAuthentication=no root@127.0.0.1 "$@" < /dev/null
}

get() { # 拿一頁 Redfish：BODY 是內容，CODE 是狀態碼
    BODY=$(curl -sk -m 60 -u root:0penBmc -w '\n%{http_code}' "https://127.0.0.1:2443$1")
    CODE=${BODY##*$'\n'}
    BODY=${BODY%$'\n'*}
}
value() { sed -n "s/.*\"$1\": *\"\([^\"]*\)\".*/\1/p" <<< "$BODY" | head -n 1; } # BODY 裡某個欄位的文字

trace() { # 執行工具：SAID 是輸出，SAME 是相符的個數，LOST 是問不到的欄位，RESULT 是結束碼
    SAID=$("$TRACE")
    RESULT=$?
    SAME=$(grep -c '^相符' <<< "$SAID")
    LOST=$(awk '/^問不到/{printf "%s%s", sep, $2; sep=" "}' <<< "$SAID")
}

# 1. 追蹤表的每一列：兩邊的值相等，而且 bmcweb 真的問過那裡
trace
[ $RESULT -eq 0 ] && [ "$SAME" -ge 5 ]
ok=$?
[ $ok -eq 0 ] || echo "$SAID" >&2
row "追蹤表" "$SAME 個欄位相符，結束碼 $RESULT" $ok

# 2. 追蹤表寫的行號：到 GitHub 拿那一版的 bmcweb，那一行要有那個 property 的名稱
lines=0
wrong=
while read -r property link; do
    lines=$((lines + 1))
    file=${link%#L*}
    raw=${file/github.com/raw.githubusercontent.com}
    text=$(curl -sSfL -m 60 "${raw/\/blob\//\/}" | sed -n "${link##*#L}p")
    [[ $text == *"\"$property\""* ]] || wrong+=" ${link##*/}（$property）"
done < <("$TRACE" --table | awk -F'|' '/\/blob\// {gsub(/[` ]/, "", $7); gsub(/.*\(|\).*/, "", $9); print $7, $9}')
[ $lines -gt 0 ] && [ -z "$wrong" ]
row "行號" "看了 $lines 行${wrong:+，不對的有$wrong}" $?

# 3. 只在 D-Bus 上改值，不經過 Redfish。Redfish 要跟著變，才證明真的是從那裡讀的
policy() {
    bmc "busctl set-property $O.Settings /xyz/openbmc_project/control/host0/power_restore_policy \
$O.Control.Power.RestorePolicy PowerRestorePolicy s $O.Control.Power.RestorePolicy.Policy.$1"
}
policy Restore
get /redfish/v1/Systems/system
said=$(value PowerRestorePolicy)
[ "$said" = LastState ]
row "只改 D-Bus" "PowerRestorePolicy 改成 Restore，Redfish 說 $said" $?
policy AlwaysOff

# 4. 一次停掉一個 daemon，看那一頁回什麼、少了哪個欄位。預期的結果是 2026-12-23 實測的
get /redfish/v1/UpdateService/FirmwareInventory
FIRMWARE=$(grep -o 'FirmwareInventory/[A-Za-z0-9_]*' <<< "$BODY" | head -n 1) # 清單裡的第一個韌體
ALL=$(awk '{printf "%s%s", sep, $2; sep=" "}' <<< "$SAID")
echo "停掉一個 daemon 之後："
echo
echo "| 停掉 | 問哪一頁 | 狀態碼 | 問不到的欄位 |"
echo "| --- | --- | --- | --- |"
while read -r unit page code lost; do
    # 停掉之前要是好的，不然後面看到的錯誤和 daemon 無關。上一個 daemon 可能剛啟動，所以多試幾次
    for _ in {1..5}; do
        get "/redfish/v1/$page"
        [ "$CODE" != 200 ] || break
        sleep 1
    done
    before=$CODE
    bmc "systemctl stop $O.$unit.service"
    get "/redfish/v1/$page"
    state=
    # 頁面成功，但少了 PowerState，剩下的 Status.State 是預設值，不能信
    [ "$unit" != State.Host@0 ] || state="，Status.State 說 $(value State)"
    trace
    [ "$lost" != all ] || lost=$ALL
    echo "| $unit | $page | $CODE$state | ${LOST:-沒有} |"
    # 其他欄位要照樣相符：一個 daemon 停掉，不能連累別的
    [ "$before" = 200 ] && [ "$CODE" = "$code" ] && [ "$LOST" = "$lost" ] && [ $((SAME + $(wc -w <<< "$LOST"))) -eq "$(wc -w <<< "$ALL")" ]
    ok=$?
    row "停掉 $unit" "從 $before 變成 $CODE，問不到 $(wc -w <<< "$LOST") 個" $ok
    bmc "systemctl start $O.$unit.service"
done << END
State.Host@0 Systems/system 200 Systems.PowerState
State.Chassis@0 Chassis/chassis 200 Chassis.PowerState
State.BMC Managers/bmc 200 Managers.LastResetTime
Settings Systems/system 500 Systems.PowerRestorePolicy
User.Manager AccountService 500 all
Network Managers/bmc/EthernetInterfaces/eth0 404 EthernetInterfaces.MACAddress
Software.BMC.Updater UpdateService/$FIRMWARE 404 FirmwareInventory.Version
END
echo
# daemon 啟動後還要一點時間才會把資料放上 D-Bus，所以多試幾次
for _ in {1..5}; do
    trace
    [ $RESULT -ne 0 ] || break
    sleep 2
done
[ $RESULT -eq 0 ] || echo "$SAID" >&2
row "全部啟動回來" "$SAME 個欄位相符，結束碼 $RESULT" $RESULT

# 5. 讓機殼通電，錄下它的 signal。Romulus 在 QEMU 裡會失敗，然後自己關掉，見 Step 3。
# 結局不寫死，只要求錄到「正在開」
echo "obmcutil chassison 之後，D-Bus 上的 signal："
echo
echo "| 時間（UTC） | CurrentPowerState |"
echo "| --- | --- |"
signals=$(bmc "busctl --json=short monitor \
--match=\"type='signal',member='PropertiesChanged',path='/xyz/openbmc_project/state/chassis0'\" & monitor=\$!
sleep 3; obmcutil chassison > /dev/null; sleep $RECORD; kill \$monitor" |
    sed -n 's/.*"timestamp-realtime":\([0-9]*\)[0-9]\{6\},.*"CurrentPowerState":{"type":"s","data":"[^"]*\.\([A-Za-z]*\)".*/\1 \2/p')
while read -r at state; do
    [ -z "$state" ] || echo "| $(date -u -d "@$at" +%T) | $state |"
done <<< "$signals"
echo
grep -q ' TransitioningToOn$' <<< "$signals"
ok=$?
row "狀態改變的 signal" "錄到 $(grep -c . <<< "$signals") 個：$(awk '{printf "%s%s", sep, $2; sep=" → "}' <<< "$signals")" $ok

echo "| 檢查 | 結果 | 符合 |"
echo "| --- | --- | --- |"
printf %s "$TABLE"
exit $FAILED
