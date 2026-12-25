#!/bin/bash
# 開一台 BMC，看它是不是好的，約三分鐘。每個 PR 都會跑。結果是 Markdown 表格，印在 stdout。
#
#   scripts/verify-boot.sh QEMU IMAGE [開機計數器]
#
#   開機計數器   scripts/cross-build.sh 編出來的執行檔。給了就換掉 image 裡的那一支，讓 BMC 重開機，
#                檢查的就是這次改的程式，不用重編 image。IMAGE 不會被改到
#
# 要開哪一塊板子看環境變數 BMC_MACHINE，learn-board 和 evb-ast2600 都是 ast2600-evb。
# 需要：sudo apt install sshpass ipmitool curl
#
# 結束碼：0 = 全部符合，1 = 有任何一項不符合，2 = 用法或環境有問題，130 = 按了 Ctrl+C
set -u

usage() { sed -n '2,/^set/s/^# \{0,1\}//p' "$0" >&2; exit 2; }
HERE=$(cd "$(dirname "$0")" && pwd) || exit 2
SERVICE=boot-counter
NAME=io.github.poyilee1030.BootCounter
OBJECT=/io/github/poyilee1030/boot_counter
WEB=https://127.0.0.1:2443

# 要傳 $? 的時候先存進變數：同一行前面有 $(...) 的話，$? 會變成那個指令的結束碼
row() { # row <檢查> <結果> <符不符合，0 是符合>
    local mark=✅
    [ "$3" -eq 0 ] || mark=❌
    echo "| $1 | $2 | $mark |" | tee -a "$DIR/table" >&2
}
bmc() { # 選項的理由見 boot-bmc.sh。INPUT 是要送進去的檔案，沒設就什麼都不送
    timeout --foreground 60 sshpass -p 0penBmc ssh -F /dev/null -p 2222 -o StrictHostKeyChecking=no \
        -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR -o PubkeyAuthentication=no -o ConnectTimeout=20 \
        root@127.0.0.1 "$@" < "${INPUT:-/dev/null}"
}
show() { bmc systemctl show $SERVICE -p "$1" --value; }
count() { bmc busctl get-property $NAME $OBJECT $NAME Count | sed -n 's/^t //p'; }
redfish() { # redfish <路徑> <欄位...>：印出那個欄位，沒有就什麼都不印。文字的 "5" 會連引號一起印
    curl -sk --max-time "${LIMIT:-60}" -u root:0penBmc "$WEB$1" | python3 -c '
import json, sys
value = json.load(sys.stdin)
for name in sys.argv[1:]:
    value = value[name]
print(json.dumps(value))' "${@:2}" 2> /dev/null
}
power() { timeout 30 ipmitool -C 17 -I lanplus -H 127.0.0.1 -p 2623 -U root -P 0penBmc power status 2>&1; }
try() { # try <次數> <指令...>：每三秒試一次。有設 UNTIL 的話，SECONDS 到了那個數字也停
    local i times=$1
    shift
    for ((i = 0; i < times && SECONDS < ${UNTIL:-SECONDS + 1}; i++)); do
        "$@" && return 0
        sleep 3
    done
    return 1
}
# 下面三個由 try 呼叫
# shellcheck disable=SC2317
rebooted() { # rebooted <舊的開機編號>：編號換了，而且到了 Ready
    local id
    id=$(bmc cat /proc/sys/kernel/random/boot_id 2> /dev/null)
    [ -n "$id" ] && [ "$id" != "$1" ] && bmc obmcutil state 2> /dev/null | grep -q 'BMCState\.Ready$'
}
# shellcheck disable=SC2317
restarted() { # restarted <舊的 PID>：換了一個 process，而且問得到次數
    local pid
    pid=$(show MainPID)
    [ -n "$pid" ] && [ "$pid" != 0 ] && [ "$pid" != "$1" ] && [ -n "$(count 2> /dev/null)" ]
}

# shellcheck disable=SC2317
answering() { # 下面 whole_bmc 要問的，每一項都說得出來了，不管說得對不對
    [ -n "$(redfish /redfish/v1 RedfishVersion)" ] && [ -n "$(redfish /redfish/v1/Managers/bmc FirmwareVersion)" ] &&
        [ -n "$(redfish /redfish/v1/Systems/system PowerState)" ] && power | grep -q '^Chassis Power is '
}

install_and_reboot() { # 換上這次編的，先只重新啟動服務，再讓整台重開機。BEFORE 是重開機之前的次數
    local id a b new code
    new=$(sha256sum < "$COUNTER" | cut -c1-12)
    # 先寫到旁邊再改名：正在執行的程式不能直接覆蓋
    INPUT=$COUNTER bmc "cat > /usr/bin/$SERVICE.new && chmod 755 /usr/bin/$SERVICE.new &&
        mv /usr/bin/$SERVICE.new /usr/bin/$SERVICE && sync"
    a=$(bmc sha256sum /usr/bin/$SERVICE | cut -c1-12)
    [ "$a" = "$new" ]
    code=$?
    row "換上這次編的開機計數器" "SHA-256 ${a:-問不到}，要的是 $new" $code
    [ $code -eq 0 ] || return 1

    # 同一次開機，次數不能變。少了這一項的話，拿錯開機編號的會漏掉：flash 上記的是舊的那支存的編號，
    # 新的看到不一樣就加一，接著重開機的那一次剛好是對的
    a=$(count)
    bmc systemctl restart $SERVICE
    b=$(count)
    [ -n "$a" ] && [ "$a" = "$b" ]
    code=$?
    row "換上後重新啟動服務" "Count ${a:-問不到} → ${b:-問不到}" $code
    BEFORE=$b

    # 只重新啟動服務的話，看不出開機途中起不起得來
    id=$(bmc cat /proc/sys/kernel/random/boot_id)
    bmc reboot > /dev/null 2>&1 # 連線會斷，結束碼沒有意義
    try 80 rebooted "$id" && return 0
    row "重開機" "一直沒有到 Ready" 1
    return 1
}

whole_bmc() {
    local a b code machine version
    # Ready 是服務都啟動了，不是每一項都問得到了。機器忙的時候會再晚幾秒，那不算壞。
    # 一分鐘後還是說不出來的，由下面那一項自己去紅
    LIMIT=10 UNTIL=$((SECONDS + 60)) try 20 answering

    a=$(bmc 'grep -E "^(OPENBMC_TARGET_MACHINE|VERSION_ID)=" /etc/os-release | tr -d "\""')
    machine=$(sed -n 's/^OPENBMC_TARGET_MACHINE=//p' <<< "$a")
    version=$(sed -n 's/^VERSION_ID=//p' <<< "$a")

    a=$(bmc systemctl --failed --no-legend --no-pager --plain) || a="問不到"
    a=$(cut -d' ' -f1 <<< "$a" | paste -sd' ')
    [ -z "$a" ]
    code=$?
    row "失敗的服務" "${a:-沒有}" $code

    a=$(curl -sk --max-time 60 "$WEB/redfish/v1" | sed -n 's/.*"RedfishVersion": *"\([^"]*\)".*/\1/p')
    [ -n "$a" ]
    code=$?
    row "Redfish 首頁，不用登入" "RedfishVersion ${a:-沒有回答}" $code

    a=$(redfish /redfish/v1/Managers/bmc FirmwareVersion)
    [ -n "$version" ] && [ "$a" = "\"$version\"" ]
    code=$?
    row "韌體版本" "Redfish 說 ${a:-沒有}，BMC 上是 ${version:-沒有}（${machine:-不知道哪一塊板子}）" $code

    a=$(curl -sk --max-time 60 -u root:wrong -o /dev/null -w '%{http_code}' "$WEB/redfish/v1/Managers/bmc")
    [ "$a" = 401 ]
    code=$?
    row "密碼不對" "HTTP $a" $code

    a=$(redfish /redfish/v1/Systems/system PowerState)
    b=$(power)
    [ "$a" = '"Off"' ] && [ "$b" = "Chassis Power is off" ]
    code=$?
    row "主機的電源" "Redfish 說 ${a:-沒有}，IPMI 說 ${b#Chassis Power is }" $code
}

counter() { # counter <重開機之前的次數>，沒有重開機就是空的
    local a code pid now
    now=$(count)
    if [ -n "$COUNTER" ]; then
        # NRestarts：當掉之後又被 systemd 拉起來的話，上面「失敗的服務」看不出來
        a=$(show NRestarts)
        [ -n "$1" ] && [ "${now:-0}" = $(($1 + 1)) ] && [ "$a" = 0 ]
        code=$?
        row "重開機" "Count ${1:-問不到} → ${now:-問不到}，自己重來過 ${a:-？} 次" $code
    fi

    a=$(redfish /redfish/v1/Managers/bmc Oem poyilee1030_github_io BootCount)
    [ -n "$now" ] && [ "$a" = "$now" ]
    code=$?
    row "Redfish 的 BootCount" "${a:-沒有}，D-Bus 上是 ${now:-問不到}" $code

    pid=$(show MainPID)
    bmc kill -9 "$pid"
    try 10 restarted "$pid"
    code=$?
    a=$(count)
    [ $code -eq 0 ] && [ -n "$now" ] && [ "$a" = "$now" ]
    code=$?
    row "kill -9" "Count ${now:-問不到} → ${a:-問不到}" $code

    bmc busctl call $NAME $OBJECT $NAME Reset
    code=$?
    a=$(count)
    [ $code -eq 0 ] && [ "$a" = 0 ]
    code=$?
    row "Reset" "Count ${a:-問不到}" $code
}

if [ "${1:-}" = -x ]; then # 內部用：BMC 已經開好了，由 boot-bmc.sh 帶著這個選項再叫一次自己
    COUNTER=$2
    if ! bmc systemctl cat $SERVICE > /dev/null 2>&1; then
        [ -z "$COUNTER" ] || { touch "$DIR/no-service"; exit 0; }
        echo "這個 image 沒有開機計數器，不檢查它。" > "$DIR/notes"
        whole_bmc
        exit 0
    fi
    BEFORE=
    if [ -n "$COUNTER" ]; then
        install_and_reboot || exit 0
    fi
    whole_bmc
    counter "$BEFORE"
    exit 0
fi

if [[ ${1:-} == -* || $# -lt 2 || $# -gt 3 ]]; then usage; fi
for file in "${@:2}"; do
    [[ -f $file && -r $file ]] || { echo "找不到 $file" >&2; exit 2; }
done
for tool in sshpass ipmitool curl python3; do
    command -v $tool > /dev/null || { echo "找不到 $tool，要裝哪些套件見 $0 的開頭" >&2; exit 2; }
done
DIR=$(mktemp -d) || exit 2
export DIR
trap 'rm -rf "$DIR"' EXIT
trap 'exit 129' HUP
trap 'exit 130' INT
trap 'exit 143' TERM
: > "$DIR/table"
: > "$DIR/notes"

"$HERE/boot-bmc.sh" -q "$1" "$2" -- "$HERE/verify-boot.sh" -x "${3:-}" > "$DIR/boot"
code=$?
cat "$DIR/boot" >&2
[ $code -ne 2 ] || exit 2
if [ -e "$DIR/no-service" ]; then
    echo "這個 image 沒有開機計數器，換上去也沒有人會啟動它" >&2
    exit 2
fi
ready=$(sed -n 's/^Ready: //p' "$DIR/boot")
if [ $code -eq 0 ]; then ready="$ready到 Ready，QEMU 也關得掉"; else ready="沒到 Ready，或 QEMU 關不掉"; fi
row "開機" "$ready" $code

echo "CPU: $(sed -n 's/^model name.*: //p' /proc/cpuinfo | head -n 1)"
grep -E '^(QEMU|SHA-256|VERSION_ID): ' "$DIR/boot"
cat "$DIR/notes"
echo
echo "| 檢查 | 結果 | 符合 |"
echo "| --- | --- | --- |"
cat "$DIR/table"
! grep -q '❌ |$' "$DIR/table"
