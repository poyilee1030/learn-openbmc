#!/bin/bash
# Step 9 的驗收：餵幾段溫度，看警告和 Redfish 的 Status 是不是在該變的時候變，
# 再和 Step 2 的函式庫逐筆比。最後故意換掉門檻的設定，確定差異只來自已經知道的原因。約五分鐘。
# 結果是 Markdown 表格，印在 stdout。
#
#   scripts/accept-step09.sh [-n 個數] QEMU IMAGE
#
#   -n 個數   隨機的溫度要餵幾個，預設 60，最少 30：太少的話，可能剛好都沒有碰到門檻
#
# IMAGE 是 scripts/build-image.sh -E 編出來的 evb-learn.static.mtd
# 需要：sudo apt install qemu-system-arm sshpass curl g++ meson libgtest-dev
#
# 結束碼：0 = 全部符合，1 = 有任何一項不符合，2 = 用法或環境有問題，130 = 按了 Ctrl+C
set -u

LIMIT=1.5 # 改溫度之後，Redfish 的 Health 通常幾秒內要變（中位數），見 docs/baseline.md 的 Step 9

usage() { sed -n '2,/^set/s/^# \{0,1\}//p' "$0" >&2; exit 2; }
HERE=$(cd "$(dirname "$0")" && pwd) || exit 2
TRACE=$HERE/../tools/alarm-trace
BUILD=$HERE/../build
POINTS=60
INSIDE=
while getopts n:x opt; do
    case $opt in
        n) POINTS=$OPTARG ;;
        x) INSIDE=1 ;; # 內部用：BMC 已經開好了，由 boot-bmc.sh 帶著這個選項再叫一次自己
        *) usage ;;
    esac
done
shift $((OPTIND - 1))
[[ $POINTS =~ ^[1-9][0-9]*$ ]] || usage
[ "$POINTS" -ge 30 ] || usage

if [ -z "$INSIDE" ]; then
    [ $# -eq 2 ] || usage
    for tool in curl meson g++; do
        command -v $tool > /dev/null || { echo "找不到 $tool，需要的套件寫在 $0 的開頭" >&2; exit 2; }
    done
    # 函式庫先編好，編不過就不用開機了
    if ! { { [ -d "$BUILD" ] || meson setup "$BUILD" "$HERE/../threshold"; } &&
        meson compile -C "$BUILD" threshold-replay; } >&2; then
        echo "函式庫編不過" >&2
        exit 2
    fi
    # 開機、等 Ready、關機都交給 Step 1 的腳本。exec 讓 Ctrl+C 和結束碼直接歸它管
    exec "$HERE/boot-bmc.sh" -M ast2600-evb -q "$1" "$2" -- "$HERE/accept-step09.sh" -x -n "$POINTS"
fi

# --- 從這裡開始，BMC 已經到 Ready ---
export BMC_PASSWORD=0penBmc # 你的 shell 裡可能設了別台 BMC 的密碼
FAILED=0
TABLE=
# 要傳 $? 的時候先存進變數：同一行前面有 $(...) 的話，$? 會變成那個指令的結束碼
row() { # row <檢查> <結果> <符不符合，0 是符合>
    local mark=✅
    [ "$3" -eq 0 ] || { mark=❌; FAILED=1; }
    TABLE+="| $1 | $2 | $mark |"$'\n'
    echo "$mark $1：$2" >&2
}
bmc() { # 選項的理由見 boot-bmc.sh
    timeout --foreground 60 sshpass -p 0penBmc ssh -F /dev/null -p 2222 -o StrictHostKeyChecking=no \
        -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR -o PubkeyAuthentication=no root@127.0.0.1 "$@" < /dev/null
}
wait_for_sensor() { # Ready 只代表服務都啟動了，感測器還要等 entity-manager 看完設定、dbus-sensors 再去讀
    local i
    for ((i = 0; i < 40; i++)); do
        "$HERE/../tools/sensor-path" > /dev/null 2>&1 && return 0
        sleep 1
    done
    return 1
}
trace() { # trace <alarm-trace 的參數...>：結果放進 SAID，結束碼放進 CODE
    SAID=$("$TRACE" "$@")
    CODE=$?
    printf '%s\n\n' "$SAID" >&2
}
last() { tail -n 2 <<< "$SAID" | sed 'N; s/\n/。/'; } # 最後兩行是結論
different() { sed -n 's/^\(-\{0,1\}[0-9.]*\) .*← 不同.*/\1/p' <<< "$SAID" | xargs; } # 哪些溫度不同

wait_for_sensor
ok=$?
row "感測器出現了" "$([ $ok -eq 0 ] && echo 有 || echo 沒有)" $ok

# 1. 門檻從 image 裡的 JSON 走到 D-Bus，再走到 Redfish
SENSOR=/xyz/openbmc_project/sensors/temperature/QEMU_Temp
dbus=$(for level in Warning Critical; do
    bmc "busctl get-property xyz.openbmc_project.HwmonTempSensor $SENSOR xyz.openbmc_project.Sensor.Threshold.$level ${level}High"
done | xargs)
REDFISH=/redfish/v1/Chassis/QEMU_Board/Sensors/temperature_QEMU_Temp
redfish=$(curl -sk -m 60 -u root:0penBmc "https://127.0.0.1:2443$REDFISH" |
    tr -d ' \n' | sed 's/.*"UpperCaution":{"Reading":\([0-9.]*\)},"UpperCritical":{"Reading":\([0-9.]*\)}.*/\1 \2/')
[ "$dbus" = "d 80 d 90" ] && [ "$redfish" = "80.0 90.0" ]
ok=$?
row "門檻從 JSON 走到 Redfish" "D-Bus：$dbus；Redfish：$redfish" $ok

# 2. 一段固定的溫度，每一列該是什麼都先寫好，不靠工具自己說「相同」。
# 門檻 80 和 90，退 2 度才解除：剛好 80 就開始，退到 78 還不解除，77.5 才解除
trace 79.5 80 79 78 77.5 90 88 87.5 89.5 70 95 70
expected="79.5 79.5 OK
80 80 WarningAlarmHigh 開始 WarningAlarmHigh 開始 Warning
79 79 Warning
78 78 Warning
77.5 77.5 WarningAlarmHigh 解除 WarningAlarmHigh 解除 OK
90 90 WarningAlarmHigh 開始 WarningAlarmHigh 開始 Critical
CriticalAlarmHigh 開始 CriticalAlarmHigh 開始
88 88 Critical
87.5 87.5 CriticalAlarmHigh 解除 CriticalAlarmHigh 解除 Warning
89.5 89.5 Warning
70 70 WarningAlarmHigh 解除 WarningAlarmHigh 解除 OK
95 95 WarningAlarmHigh 開始 WarningAlarmHigh 開始 Critical
CriticalAlarmHigh 開始 CriticalAlarmHigh 開始
70 70 WarningAlarmHigh 解除 WarningAlarmHigh 解除 OK
CriticalAlarmHigh 解除 CriticalAlarmHigh 解除"
# 拿掉秒數和多的空白。秒數每次都不同，下面另外比
seen=$(sed -n '/^設定/,/^$/p' <<< "$SAID" | sed '1d; $d; s/ [0-9.]* 秒//g; s/  */ /g; s/^ //')
[ $CODE -eq 0 ] && [ "$seen" = "$expected" ]
ok=$?
[ $ok -eq 0 ] || diff <(echo "$expected") <(echo "$seen") >&2
row "警告和 Health 在該變的時候變" "$(last)" $ok
TIMES=$SAID

# 3. 隨機的溫度，在兩個門檻附近來回。逐筆和函式庫比
curve=()
for ((i = 0; i < POINTS; i++)); do curve+=("$((RANDOM % 22 + 74)).$((RANDOM % 10))"); done
trace "${curve[@]}"
events=$(last | sed 's/.*D-Bus \([0-9]*\) 個事件.*/\1/')
# 一個事件都沒有的話，兩邊相同也不代表什麼
[ $CODE -eq 0 ] && [ "$((events * 6))" -ge "$POINTS" ]
ok=$?
row "隨機的溫度和函式庫相同" "$(last)" $ok
TIMES+=$'\n'$SAID

# 4. 要幾秒。D-Bus 的是收到 signal 的時間，Redfish 的是 Health 變了的時間
summary() { # 從 stdin 讀秒數，印「最快／中位數／最慢」
    sort -n | awk '{ v[NR] = $1 } END { if (NR) printf "%.2f／%.2f／%.2f", v[1], (v[int((NR + 1) / 2)] + v[int(NR / 2) + 1]) / 2, v[NR] }'
}
alarm=$(grep -oE 'Alarm[HL][a-z]* (開始|解除) [0-9.]* 秒' <<< "$TIMES" | cut -d' ' -f3 | summary)
health=$(grep -oE '(OK|Warning|Critical) [0-9.]+ 秒' <<< "$TIMES" | cut -d' ' -f2 | summary)
median=${health#*／}
median=${median%／*}
awk -v a="${median:-999}" -v b=$LIMIT 'BEGIN { exit !(a <= b) }'
ok=$?
row "改溫度後幾秒看得到（最快／中位數／最慢）" "D-Bus 的警告 ${alarm:-沒有}，Redfish 的 Health ${health:-沒有}" $ok

# 5. 換掉設定，看差異是不是剛好在算得出來的地方。改的是這次開機的複本，不影響 image
FILE=/usr/share/entity-manager/configurations/learn-openbmc/qemu-ast2600-evb.json
bmc "cp $FILE /tmp/original.json"
configure() { # configure <sed 的指令> [不要等感測器出現]：從原本的 JSON 改一次
    # entity-manager 會先用 /var/configuration/system.json 存的那份，要刪掉才會重讀。
    # 停掉它時 hwmontempsensor 也會停，要一起啟動。reset-failed：連續重啟太多次會被 systemd 拒絕
    bmc "sed '$1' /tmp/original.json > $FILE
        systemctl stop xyz.openbmc_project.EntityManager
        rm -f /var/configuration/system.json
        systemctl reset-failed
        systemctl start xyz.openbmc_project.EntityManager xyz.openbmc_project.hwmontempsensor"
    [ $# -gt 1 ] || wait_for_sensor
}
# 沒寫 Hysteresis 時，函式庫用 0，dbus-sensors 用量程 -128 到 127 的 1%，也就是 2.55：
# 80 度的警告，函式庫 79.5 就解除，它要低於 77.45。兩個門檻各差兩次
configure '/Hysteresis/d'
curve=(80 79.5 78 77.5 77 90 89.5 88 87.5 87 70)
trace "${curve[@]}"
[ $CODE -eq 1 ] && [ "$(different)" = "79.5 77 89.5 87" ] && [ "$(grep -c '沒寫 Hysteresis' <<< "$SAID")" -eq 2 ]
ok=$?
row "沒寫 Hysteresis，差在解除的時候" "不同的溫度：$(different)" $ok
trace -d 2.55 "${curve[@]}"
row "把 2.55 給函式庫，就沒有不同" "$(last)" $CODE

# 有一個 Severity 看不懂：函式庫整份不收，dbus-sensors 只跳過那一個，90 度的照樣警告
configure 's/"Severity": 0/"Severity": 7/'
trace 85 95 70
heard=$(grep -oE '[A-Za-z]*Alarm[HL][a-z]* (開始|解除)' <<< "$SAID" | xargs)
[ $CODE -eq 1 ] && grep -q '函式庫不收' <<< "$SAID" && [ "$heard" = "CriticalAlarmHigh 開始 CriticalAlarmHigh 解除" ]
ok=$?
row "看不懂的 Severity" "函式庫不收；D-Bus：$heard" $ok

# 同一個警告設兩次：函式庫不收，hwmontempsensor 一直當掉，感測器整顆不見。
# 不等 systemd 放棄：30 秒內啟動第三次才會被拒絕，QEMU 慢的時候湊不到，會一直重試下去
crashes_so_far() { bmc "journalctl -b -o cat -u xyz.openbmc_project.hwmontempsensor | grep -c 'terminate called'"; }
before=$(crashes_so_far)
configure 's/"Severity": 1/"Severity": 0/' 不等
for _ in {1..40}; do
    crashes=$(($(crashes_so_far) - before)) # 只算換了設定之後的
    [ "$crashes" -lt 2 ] || break
    sleep 2
done
code=$(curl -sk -m 60 -o /dev/null -w '%{http_code}' -u root:0penBmc "https://127.0.0.1:2443$REDFISH")
"$BUILD/threshold-replay" "Severity=0,Direction=greater than,Value=80" \
    "Severity=0,Direction=greater than,Value=90" < /dev/null 2> /dev/null
refused=$?
# 服務不在時是 404，剛啟動又還沒當掉時是 500
[ "$crashes" -ge 2 ] && [[ $code == 404 || $code == 500 ]] && [ $refused -eq 1 ]
ok=$?
row "同一個警告設兩次" "函式庫不收（結束碼 $refused）；hwmontempsensor 當掉 $crashes 次，Redfish 回 $code" $ok

echo "| 檢查 | 結果 | 符合 |"
echo "| --- | --- | --- |"
printf %s "$TABLE"
exit $FAILED
