#!/bin/bash
# Step 11 的驗收：Redfish 的 Managers/bmc 說的開機次數，和 D-Bus 上的是不是同一個；重開機、歸零、
# 停掉開機計數器之後又會怎樣。最後在同一個 image 上再跑一次 Step 4 的驗收。約九分鐘。
# 結果是 Markdown 表格，印在 stdout。
#
#   scripts/accept-step11.sh [-M MACHINE] QEMU IMAGE
#
#   -M MACHINE   和 boot-bmc.sh 的相同。IMAGE 是 romulus-learn.static.mtd 時不用給，
#                是 evb-learn.static.mtd 時給 ast2600-evb。Step 4 的驗收只認得 Romulus，給了就不跑，約四分鐘
#
# 需要：sudo apt install qemu-system-arm sshpass curl
#
# 結束碼：0 = 全部符合，1 = 有任何一項不符合，2 = 用法或環境有問題，130 = 按了 Ctrl+C
set -u

usage() { sed -n '2,/^set/s/^# \{0,1\}//p' "$0" >&2; exit 2; }
HERE=$(cd "$(dirname "$0")" && pwd) || exit 2
MACHINE=romulus-bmc
INSIDE=
while getopts M:x opt; do
    case $opt in
        M) MACHINE=$OPTARG ;;
        x) INSIDE=1 ;; # 內部用：BMC 已經開好了，由 boot-bmc.sh 帶著這個選項再叫一次自己
        *) usage ;;
    esac
done
shift $((OPTIND - 1))

FAILED=0
# 要傳 $? 的時候先存進變數：同一行前面有 $(...) 的話，$? 會變成那個指令的結束碼
row() { # row <檢查> <結果> <符不符合，0 是符合>
    local mark=✅
    [ "$3" -eq 0 ] || { mark=❌; FAILED=1; }
    echo "| $1 | $2 | $mark |"
    echo "$mark $1：$2" >&2
}

if [ -z "$INSIDE" ]; then
    [ $# -eq 2 ] || usage
    command -v curl > /dev/null || { echo "找不到 curl，Ubuntu 用 sudo apt install curl" >&2; exit 2; }
    DIR=$(mktemp -d) || exit 2
    trap 'rm -rf "$DIR"' EXIT
    trap 'exit 129' HUP
    trap 'exit 130' INT
    trap 'exit 143' TERM
    # 開機、等 Ready、關機都交給 Step 1 的腳本
    "$HERE/boot-bmc.sh" -M "$MACHINE" -q "$1" "$2" -- "$HERE/accept-step11.sh" -x > "$DIR/out"
    code=$?
    grep -v '^| ' "$DIR/out"
    [ $code -ne 2 ] || exit 2
    [ $code -eq 0 ] || FAILED=1
    if [ "$MACHINE" = romulus-bmc ]; then
        "$HERE/accept-step04.sh" "$1" "$2" > "$DIR/step04"
        code=$?
        cat "$DIR/step04" >&2
        [ $code -ne 2 ] || exit 2
        row "Step 4 的驗收" "$(grep -c '✅' "$DIR/step04") 項符合，$(grep -c '❌' "$DIR/step04") 項不符合" $code >> "$DIR/out"
    fi
    echo
    echo "| 檢查 | 結果 | 符合 |"
    echo "| --- | --- | --- |"
    grep '^| ' "$DIR/out"
    exit $FAILED
fi

# --- 從這裡開始，BMC 已經到 Ready ---
SERVICE=boot-counter
NAME=io.github.poyilee1030.BootCounter
OBJECT=/io/github/poyilee1030/boot_counter
OEM=poyilee1030_github_io # 欄位在 Oem 底下的這個名稱裡

bmc() { # 選項的理由見 boot-bmc.sh
    timeout --foreground 60 sshpass -p 0penBmc ssh -F /dev/null -p 2222 -o StrictHostKeyChecking=no \
        -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR -o PubkeyAuthentication=no -o ConnectTimeout=20 \
        root@127.0.0.1 "$@" < /dev/null
}
get() { # 拿一頁：BODY 是內容，CODE 是狀態碼
    BODY=$(curl -sk -m 60 -u root:0penBmc -w '\n%{http_code}' "https://127.0.0.1:2443$1")
    CODE=${BODY##*$'\n'}
    BODY=${BODY%$'\n'*}
}
pick() { # pick <Python 的運算式>：page 是 BODY 解開之後的內容，own 是我們的那一塊。看不懂就什麼都不印
    python3 -c 'import json, sys
page = json.load(sys.stdin)
own = page.get("Oem", {}).get(sys.argv[1])
print(eval(sys.argv[2]))' $OEM "$1" <<< "$BODY" 2> /dev/null
}
look() { # 兩邊各問一次：REDFISH 是 Redfish 說的次數，沒有欄位就是 None；DBUS 是 busctl 說的
    get /redfish/v1/Managers/bmc
    # 一定要是整數。寫成字串的 "3" 印出來一樣，對用的人不一樣
    REDFISH=$(pick 'None if own is None else own["BootCount"] if type(own["BootCount"]) is int else "不是整數"')
    DBUS=$(bmc busctl get-property $NAME $OBJECT $NAME Count | sed -n 's/^t //p')
}
said() { echo "Redfish 說 ${REDFISH:-看不懂}，busctl 說 ${DBUS:-問不到}"; }
same() { [ "$CODE" = 200 ] && [ "$REDFISH" = "$DBUS" ]; } # 都問不到時也相同，所以每次還要比是多少
one_more() { [[ $before =~ ^[0-9]+$ ]] && [ "$REDFISH" = $((before + 1)) ]; } # 比第一次多 1。那時沒有問到的話，就算不符合
others() { pick '{k: v for k, v in page.items() if k != "DateTime"} | {"Oem": {k: v for k, v in page["Oem"].items() if k != sys.argv[1]}}'; }

# 1. 全新的 image 第一次開機
look
same && [ "$REDFISH" = 1 ]
ok=$?
row "第一次開機" "$(said)" $ok

# 2. 欄位的說明書也要在：@odata.type 講的 schema，BMC 自己要拿得出來
type=$(pick 'own["@odata.type"]')
file=${type#\#} # poyilee1030_github_io_BootCounter.v1_0_0.BootCounter
file=${file%.*}
get "/redfish/v1/JsonSchemas/${file%%.*}"
get "$(pick 'page["Location"][0]["Uri"]')"
described=$(pick 'page["title"] if "BootCount" in page["definitions"]["BootCounter"]["properties"] else "裡面沒有 BootCount"')
[ "$CODE" = 200 ] && [ -n "$file" ] && [ "$described" = "#$file" ]
ok=$?
get "/redfish/v1/\$metadata"
grep -q "Namespace=\"$file\"" <<< "$BODY" || ok=1
row "說得出這個欄位是什麼" "$type，JSON schema 的標題是 ${described:-拿不到}" $ok

# 3. 重開機
before=$REDFISH
id=$(bmc cat /proc/sys/kernel/random/boot_id)
bmc reboot > /dev/null 2>&1 # 連線會斷，結束碼沒有意義
back=1
for ((i = 0; i < 300; i++)); do
    now=$(bmc cat /proc/sys/kernel/random/boot_id 2> /dev/null)
    if [ -n "$id" ] && [ -n "$now" ] && [ "$now" != "$id" ] && bmc obmcutil state 2> /dev/null | grep -q 'BMCState\.Ready$'; then
        back=0
        break
    fi
    sleep 1
done
look
[ $back -eq 0 ] && same && one_more
ok=$?
row "重開機之後加 1" "從 ${before:-看不懂} 變成 ${REDFISH:-看不懂}，busctl 說 ${DBUS:-問不到}" $ok

# 4. 停掉它：頁面照樣 200，少的只有我們的那一塊，別的欄位一個都沒變
# 剛到 Ready 時，這一頁自己還會變：evb-ast2600 的板子要再過幾秒才出現，Links 就多一項。
# 等到連續 30 秒都一樣才開始比，不然會算到停掉計數器頭上
all=
quiet=0
for ((i = 0; i < 40 && quiet < 10; i++)); do
    get /redfish/v1/Managers/bmc
    now=$(others)
    if [ "$now" = "$all" ]; then quiet=$((quiet + 1)); else quiet=0; fi
    all=$now
    sleep 3
done
bmc systemctl stop $SERVICE
look
# 找整頁有沒有那個名稱：只剩空殼、或搬到別的地方，也算留下東西
[ "$CODE" = 200 ] && ! grep -q "$OEM" <<< "$BODY" && [ -n "$all" ] && [ "$(others)" = "$all" ]
ok=$?
after=$(others)
[ "$after" = "$all" ] || diff <(echo "$all") <(echo "$after") >&2
row "停掉開機計數器" "Managers/bmc 回 $CODE，次數是 ${REDFISH/None/沒有}，其他欄位$([ "$after" = "$all" ] && echo 沒變 || echo 變了)" $ok

# 5. 啟動回來，同一次開機不會多算
bmc systemctl start $SERVICE
look
same && one_more
ok=$?
row "啟動回來" "$(said)" $ok

# 6. 0 也是一個次數，要和「沒有」分得出來。這也證明每次都重新去問，不是記著舊的
bmc busctl call $NAME $OBJECT $NAME Reset
look
same && [ "$REDFISH" = 0 ]
ok=$?
row "歸零之後" "$(said)" $ok

exit $FAILED
