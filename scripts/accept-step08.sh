#!/bin/bash
# Step 8 的驗收：開一台 evb-ast2600，在 QEMU 裡改溫度，看 sysfs、D-Bus、Redfish 是不是都跟著變，
# 再量改溫度之後幾秒看得到。約五分鐘。結果是 Markdown 表格，印在 stdout。
#
#   scripts/accept-step08.sh [-n 次數] QEMU IMAGE
#
#   -n 次數   量時間量幾次，預設 40
#
# IMAGE 是 scripts/build-image.sh -E 編出來的 evb-learn.static.mtd
# 需要：sudo apt install qemu-system-arm sshpass curl
#
# 結束碼：0 = 全部符合，1 = 有任何一項不符合，2 = 用法或環境有問題，130 = 按了 Ctrl+C
set -u

LIMIT=1.0 # Redfish 通常幾秒內要看得到（中位數），見 docs/baseline.md 的 Step 8

usage() { sed -n '2,/^set/s/^# \{0,1\}//p' "$0" >&2; exit 2; }
HERE=$(cd "$(dirname "$0")" && pwd) || exit 2
SENSOR=$HERE/../tools/sensor-path
ROUNDS=40
INSIDE=
while getopts n:x opt; do
    case $opt in
        n) ROUNDS=$OPTARG ;;
        x) INSIDE=1 ;; # 內部用：BMC 已經開好了，由 boot-bmc.sh 帶著這個選項再叫一次自己
        *) usage ;;
    esac
done
shift $((OPTIND - 1))
[[ $ROUNDS =~ ^[1-9][0-9]*$ ]] || usage

if [ -z "$INSIDE" ]; then
    [ $# -eq 2 ] || usage
    command -v curl > /dev/null || { echo "找不到 curl，Ubuntu 用 sudo apt install curl" >&2; exit 2; }
    # 開機、等 Ready、關機都交給 Step 1 的腳本。exec 讓 Ctrl+C 和結束碼直接歸它管
    exec "$HERE/boot-bmc.sh" -M ast2600-evb -q "$1" "$2" -- "$HERE/accept-step08.sh" -x -n "$ROUNDS"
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
links() { # links <路徑>：那一頁 Redfish 裡的每一個 @odata.id。第一個是它自己，不影響下面的用法
    curl -sk -m 60 -u root:0penBmc "https://127.0.0.1:2443$1" | sed -n 's/.*"@odata.id": *"\([^"]*\)".*/\1/p'
}

# 1. 到了 Ready，也要沒有服務失敗，或還在排隊等別人。有幾支是 Ready 之後才開始的，給它們一點時間
for _ in {1..10}; do
    jobs=$(bmc 'systemctl list-jobs --no-legend --no-pager')
    answered=$?
    jobs=$(grep -v '^No jobs' <<< "$jobs")
    [ -n "$jobs" ] || break
    sleep 3
done
failed=$(bmc 'systemctl --failed --no-legend --no-pager') || answered=1
[ "$answered" -eq 0 ] && [ -z "$failed$jobs" ]
ok=$?
[ $ok -eq 0 ] || echo "$failed$jobs" >&2
row "沒有卡住的服務" "失敗 $(grep -c . <<< "$failed") 個，還在等的 $(grep -c . <<< "$jobs") 個" $ok

# 2. 描述感測器的 JSON 是 image 帶來的，不是有人在這台 BMC 上放的
there=$(bmc 'ls /usr/share/entity-manager/configurations/learn-openbmc/*')
# 沒有那個目錄是正常的，所以不管 ls 的結束碼，但要確定連得上
extra=$(bmc 'ls /etc/entity-manager/configurations 2> /dev/null; true')
ok=$?
[ "$ok" -eq 0 ] && [ -n "$there" ] && [ -z "$extra" ]
ok=$?
row "設定檔在 image 裡" "${there:-沒有}${extra:+；/etc 裡還有 $extra}" $ok

# 3. Ready 只代表服務都啟動了，感測器還要等 entity-manager 看完設定、dbus-sensors 再去讀
START=$SECONDS
for _ in {1..30}; do
    "$SENSOR" > /dev/null 2>&1
    ok=$?
    [ $ok -ne 0 ] || break
    sleep 1
done
row "感測器出現了" "到這裡之後又等了 $((SECONDS - START)) 秒" $ok

# 4. 從 Chassis 的清單走到這顆感測器，不是只有知道路徑的人才找得到
found=
for chassis in $(links /redfish/v1/Chassis); do
    found+=$(links "$chassis/Sensors" | grep '/temperature_QEMU_Temp$')
done
[ -n "$found" ]
ok=$?
row "從 Chassis 找得到" "${found:-沒有}" $ok

# 5. 每個溫度，四層都要對。後兩個不在 0.5 度的格子上，要往下捨去到我們算的那一格
while read -r target expected; do
    said=$("$SENSOR" "$target")
    code=$?
    echo "$said" >&2
    [ $code -eq 0 ] && grep -q "^Redfish  *$expected 度" <<< "$said"
    ok=$?
    row "設成 $target 度" "$(awk '/^(QEMU|sysfs|D-Bus|Redfish) /{ printf "%s%s %s", sep, $1, $2; sep = "，" }' <<< "$said")" $ok
done << END
42 42
25 25
61.5 61.5
42.3 42
-10.3 -10.5
END

# 6. 要幾秒。dbus-sensors 每隔一段時間讀一次，改的時候剛好落在哪裡是碰運氣，所以要量很多次。
# 每一次都重新執行工具。一次改好幾個的話，下一個會緊接在 dbus-sensors 剛讀完之後，每次都要等滿。
# 整數和 .5 輪流，才不會剛好和上一次相同，那樣沒有東西可以等
measured=$(for ((i = 0; i < ROUNDS; i++)); do
    "$SENSOR" $((RANDOM % 50 + 20)).$((i % 2 * 5))
done)
times() { sed -n "s/^$1 .* 度  \([0-9.]*\) 秒$/\1/p" <<< "$measured" | sort -n; } # times <層>：由快到慢
echo "改溫度之後，每一層幾秒看得到："
echo
echo "| 哪一層 | 最快 | 中位數 | 最慢 |"
echo "| --- | --- | --- | --- |"
median() { times "$1" | awk '{ v[NR] = $1 } END { if (NR) printf "%.3f", (v[int((NR + 1) / 2)] + v[int(NR / 2) + 1]) / 2 }'; }
for layer in sysfs D-Bus Redfish; do
    echo "| $layer | $(times $layer | head -n 1) | $(median $layer) | $(times $layer | tail -n 1) |"
done
echo
count=$(times Redfish | grep -c .)
typical=$(median Redfish)
# 少了幾次就是有幾次沒等到，不能只看等到的那些。
# 比中位數，不比最慢的：偶爾會有一次要三四秒，和平常快不快是兩回事，見 docs/baseline.md
[ "$count" -eq "$ROUNDS" ] && awk -v a="$typical" -v b=$LIMIT 'BEGIN { exit !(a <= b) }'
ok=$?
row "幾秒後 Redfish 看得到" "$count 次，中位數 ${typical:-沒有} 秒，最慢 $(times Redfish | tail -n 1) 秒" $ok

echo "| 檢查 | 結果 | 符合 |"
echo "| --- | --- | --- |"
printf %s "$TABLE"
exit $FAILED
