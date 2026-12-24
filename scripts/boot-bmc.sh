#!/bin/bash
# 在 QEMU 開一台 BMC，等它回報 Ready，然後關機。
#
#   scripts/boot-bmc.sh [-k] [-M MACHINE] [-e FRU] [-q QEMU] [-t 秒] IMAGE [-- 指令...]
#
#   -k        直接用 IMAGE 開機，BMC 寫進 flash 的東西會留在裡面，下次開機還在。
#             沒有它就用複本，每次都從同樣的內容開始。要先自己複製一份，乾淨的才不會被改掉
#   -M MACHINE   QEMU 要模擬哪一塊板子，要和 IMAGE 是同一種。Step 8 起用 ast2600-evb，learn-board 也是。
#             沒給的話看環境變數 BMC_MACHINE，也沒有就是 romulus-bmc
#   -e FRU    只有 ast2600-evb 能用：執行指令之前，把這個檔案寫進板子的 EEPROM。沒給的話是 tools/fru 產生的
#             那一份，真的板子出廠時就燒好了。-e none 是留空
#   -q QEMU   QEMU 執行檔，預設用 PATH 裡的 qemu-system-arm
#   -t 秒     最多等幾秒，預設 300
#   -- 指令   到 Ready 之後，在這台電腦上執行的指令，跑完才關機。
#             例如 -- bash 會開一個 shell，離開它就關機。
#             環境變數 BMC_QMP 是 QEMU 的控制 socket，用 QMP 可以改模擬的硬體，例如感測器的溫度。
#             BMC_CONSOLE 是 console 的內容，每一行前面是啟動 QEMU 之後的秒數，給 tools/boot-timeline 看
#
# 開機後的連線方式（只聽 127.0.0.1，帳號 root，密碼 0penBmc）：
#   SSH 2222、HTTPS（Redfish）2443、IPMI 2623/udp
#
# 結束碼：0 = 到了 Ready，而且指令成功
#         1 = 沒到 Ready、指令失敗，或 QEMU 關不掉
#         2 = 用法或環境有問題，QEMU 還沒開始跑
#         129、130、143 = 被 HUP、INT、TERM 中斷，一樣會先關掉 QEMU
#
# 擋不住的情況：對這支腳本 kill -9。它沒有機會清理，要自己 pkill qemu-system-arm。

# 不用 set -e：等開機時「連不上」是正常情況，每個失敗都自己判斷
set -u

PASSWORD=0penBmc
QEMU=qemu-system-arm
MACHINE=${BMC_MACHINE:-romulus-bmc}
FRU=
LIMIT=300
KEEP=
WORK=    # 暫存目錄，建立之後才有值
QPID=    # QEMU 的 PID，也是它的 process group 編號（見下面的 setsid）
CMD=     # -- 後面那個指令的 PID
CLOCK=   # 替 console 每一行記時間的那支程式的 PID

usage() { sed -n '2,/^$/s/^# \{0,1\}//p' "$0" >&2; exit 2; }
bad_env() { echo "$*" >&2; exit 2; }

while getopts kM:e:q:t: opt; do
    case $opt in
        k) KEEP=1 ;;
        M) MACHINE=$OPTARG ;;
        e) FRU=$OPTARG; [ -n "$FRU" ] || usage ;; # 空的下面會當成沒給，變數打錯字時，就會悄悄寫成對的身分
        q) QEMU=$OPTARG ;;
        t) LIMIT=$OPTARG ;;
        *) usage ;;
    esac
done
shift $((OPTIND - 1))
[ $# -ge 1 ] || usage
[ -n "$MACHINE" ] || usage
[[ $LIMIT =~ ^[1-9][0-9]*$ ]] || bad_env "-t 要給正整數秒數：$LIMIT"
IMAGE=$1
shift
if [ $# -gt 0 ]; then
    [ "$1" = -- ] || usage
    shift
fi
# 剩下的 "$@" 就是到 Ready 之後要跑的指令，可能是空的

[[ -f $IMAGE && -r $IMAGE ]] || bad_env "找不到 image：$IMAGE"
[[ -z $FRU || $MACHINE = ast2600-evb ]] || bad_env "-e 只有 -M ast2600-evb 能用"
[[ -z $FRU || $FRU = none || ( -f $FRU && -r $FRU ) ]] || bad_env "找不到 FRU 的檔案：$FRU"
[[ -z $KEEP || -w $IMAGE ]] || bad_env "-k 要能寫入：$IMAGE"
for tool in ssh sshpass; do
    command -v $tool > /dev/null || bad_env "找不到 $tool，Ubuntu 用 sudo apt install openssh-client sshpass"
done
# 先跑一次 --version：找不到執行檔、少了 libfdt.so.1，都在這裡就看得到原因
version=$("$QEMU" --version 2>&1) ||
    bad_env "QEMU 跑不起來：$version
Ubuntu 用 sudo apt install qemu-system-arm；如果是缺 libfdt.so.1，用 sudo apt install libfdt1"

# 毫秒。EPOCHREALTIME 是 bash 內建的「秒.微秒」，拿掉小數點就是微秒
now_ms() { local t=${EPOCHREALTIME/[.,]/}; echo $((t / 1000)); }
seconds_since_start() {
    local ms=$(($(now_ms) - START))
    printf '%d.%d' $((ms / 1000)) $((ms % 1000 / 100))
}

qemu_running() { kill -0 "$QPID" 2> /dev/null; }
# 負的 PID 代表整個 process group：QEMU 如果是包了一層的 wrapper，底下的也算
group_running() { qemu_running || kill -0 -- "-$QPID" 2> /dev/null; }

cleanup() {
    local code=$?
    trap '' HUP INT TERM # 清理到一半不要再被打斷
    # 訊號可能剛好落在「QEMU 已經在背景跑」和「QPID=$!」之間，所以再拿一次 $!
    QPID=${QPID:-${!:-}}
    if [ -n "$CMD" ]; then
        # 互動的 bash 不理 TERM，但收到 HUP（終端機關掉）會結束，所以兩個都送
        kill -HUP "$CMD" 2> /dev/null
        kill "$CMD" 2> /dev/null
    fi
    if [ -n "$QPID" ]; then
        # 剛 fork 出來、setsid 還沒執行時，group 還不存在，所以 PID 本身也送一次
        kill -- "-$QPID" 2> /dev/null
        kill "$QPID" 2> /dev/null
        for _ in {1..50}; do
            group_running || break
            sleep 0.1
        done
        kill -KILL -- "-$QPID" 2> /dev/null # 5 秒還不走就強制結束
        wait "$QPID" 2> /dev/null
        if group_running; then
            echo "QEMU 關不掉，PID $QPID" >&2
            code=1
        fi
    fi
    [ -z "$CLOCK" ] || kill "$CLOCK" 2> /dev/null
    if [ -n "$WORK" ]; then
        rm -f "$WORK/run.mtd"
        # 沒開起來才留下 console，路徑在 fail 裡印過了
        [ -e "$WORK/keep" ] || rm -rf "$WORK"
    fi
    exit "$code"
}
trap cleanup EXIT
# bash 收到訊號時，會等前景的那個指令結束才執行 trap。所以會跑很久的，都放到背景再 wait：
# wait 一收到訊號就會返回
trap 'exit 129' HUP
trap 'exit 130' INT
trap 'exit 143' TERM

fail() {
    touch "$WORK/keep"
    {
        echo "$1"
        cat "$WORK/qemu.err" "$WORK/ssh.err" 2> /dev/null
        echo "--- console 最後 15 行，全部在 $WORK/console.log"
        tail -n 15 "$WORK/console.log" | tr -d '\r'
        echo # console 常停在沒有換行的提示符號，例如 U-Boot 的 ast#
    } >&2
    exit 1
}

qemu_died() {
    if grep -q 'host forwarding rule' "$WORK/qemu.err"; then
        # 和 image 無關，是環境的問題，所以是 2 不是 1
        cat "$WORK/qemu.err" >&2
        bad_env "port 2222、2443 或 2623 已經有人在用，可能是另一台 BMC。用 pgrep -a qemu-system-arm 找找看"
    fi
    ! grep -q 'unsupported machine type' "$WORK/qemu.err" || bad_env "$(cat "$WORK/qemu.err")"
    fail "QEMU 在第 $(seconds_since_start) 秒自己結束了"
}

# bmc <秒> <指令>：在 BMC 上執行指令，最多等幾秒
bmc() {
    local limit=$1
    shift
    # -F /dev/null 和關掉金鑰：不受你自己的 ~/.ssh 設定影響
    # 不記 host key：每次都從乾淨的 image 開機，BMC 每次都會產生新的
    # timeout 要加 --foreground，不然 Ctrl+C 送不到底下的 ssh
    # INPUT 是要送進去的檔案，沒設就什麼都不送
    timeout --foreground "$limit" sshpass -p "$PASSWORD" ssh -F /dev/null -p 2222 \
        -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR \
        -o PubkeyAuthentication=no -o ConnectTimeout="$limit" \
        root@127.0.0.1 "$@" < "${INPUT:-/dev/null}"
}

echo "QEMU: ${version%%$'\n'*}"
echo "SHA-256: $(sha256sum < "$IMAGE" | cut -d' ' -f1)"

WORK=$(mktemp -d) || bad_env "建不出暫存目錄"
# QEMU 會把 BMC 寫進 flash 的東西寫回檔案，所以給它一份複本，每次都從同樣的內容開機
FLASH=$IMAGE
if [ -z "$KEEP" ]; then
    FLASH=$WORK/run.mtd
    cp "$IMAGE" "$FLASH" || bad_env "複製 image 失敗"
fi
: > "$WORK/console.log"

# Romulus 的板子是 256 MiB。別的 machine 用 QEMU 預設的，那就是板子的大小
MEMORY=()
[ "$MACHINE" != romulus-bmc ] || MEMORY=(-m 256)
# 控制 socket 放在暫存目錄裡，只有自己進得去：連得上它的人，可以對這台 QEMU 做任何事
export BMC_QMP=$WORK/qmp
QMP=(-qmp "unix:${BMC_QMP//,/,,},server=on,wait=off")
if [ "$(printf %s "$BMC_QMP" | wc -c)" -gt 107 ]; then
    # Linux 的 socket 路徑最多 107 byte，太長的 QEMU 不肯開機
    echo "暫存目錄的路徑太長，這次不能改 QEMU 裡的硬體，其他的不受影響。要用的話，把 TMPDIR 設短一點" >&2
    QMP=()
    unset BMC_QMP
fi

# evb-ast2600 的 EEPROM 在 I2C bus 7、位址 0x50。QEMU 自己放的那顆，BMC 一重開機就清成 0，和真的不一樣。
# 在同一個位置再放一顆會留著的：QEMU 找 I2C 裝置時，後放的先被找到
EEPROM=()
if [ "$MACHINE" = ast2600-evb ]; then
    EEPROM=(-device "at24c-eeprom,bus=aspeed.i2c.bus.7,address=0x50,rom-size=256")
    if [ -z "$FRU" ]; then
        FRU=$WORK/fru.bin
        "$(dirname "$0")/../tools/fru" -o "$FRU" || bad_env "產生不了 FRU"
    fi
fi

# console 上只有 kernel 之後的行有時間，而且是 BMC 自己的時鐘。所以另外記一份：每一行出現時，外面是第幾秒
if command -v python3 > /dev/null; then
    export BMC_CONSOLE=$WORK/console.times
    "$(dirname "$0")/../tools/boot-timeline" --follow "$WORK/console.log" < /dev/null > "$BMC_CONSOLE" 2> "$WORK/clock.err" &
    CLOCK=$!
    # 它說好了才開 QEMU，不然 python 還在啟動時，前面那幾行就過去了
    for _ in {1..500}; do
        if [ -s "$BMC_CONSOLE" ] || ! kill -0 "$CLOCK" 2> /dev/null; then break; fi
        sleep 0.01
    done
    if [ ! -s "$BMC_CONSOLE" ]; then
        echo "這次不記 console 每一行的時間，其他的不受影響：$(tail -n 1 "$WORK/clock.err")" >&2
        unset BMC_CONSOLE
    fi
else
    echo "找不到 python3，這次不記 console 每一行的時間，其他的不受影響" >&2
fi

START=$(now_ms)
# file= 裡的逗號寫兩次，QEMU 才知道那是檔名的一部分。
# setsid 讓 QEMU 自成一個 process group：終端機的 Ctrl+C 不會直接打到它，清理時也能整組一起關
setsid "$QEMU" -M "$MACHINE" "${MEMORY[@]}" \
    -drive "file=${FLASH//,/,,},format=raw,if=mtd" \
    -net nic \
    -net user,hostfwd=:127.0.0.1:2222-:22,hostfwd=:127.0.0.1:2443-:443,hostfwd=udp:127.0.0.1:2623-:623,hostname=qemu \
    -display none -monitor none -serial "file:$WORK/console.log" \
    "${QMP[@]}" "${EEPROM[@]}" \
    < /dev/null > /dev/null 2> "$WORK/qemu.err" &
QPID=$!

login=
state=還沒問到
while true; do
    # 每一圈都先確認是「我們的」QEMU 還活著。port 被別台 BMC 佔住時，它會馬上結束，
    # 少了這個檢查，下面的 ssh 會連到那一台，把別人的 Ready 當成自己的
    qemu_running || qemu_died
    left=$((LIMIT - ($(now_ms) - START) / 1000))
    [ $left -gt 0 ] || fail "等了 $LIMIT 秒還沒到 Ready。登入提示：${login:-沒出現}；最後的狀態：$state"
    if [ -z "$login" ]; then
        # 登入提示都比 Ready 早出現，在那之前不用問。-a：console 裡有非文字的 byte 也照樣找
        if grep -aq ' login: ' "$WORK/console.log"; then
            login="$(seconds_since_start) 秒"
            echo "login: $login"
        fi
    else
        # 上限給 40 秒：開機途中問一次要 8 秒多，太短會在快問到時被砍掉重來
        bmc $((left < 40 ? left : 40)) obmcutil state > "$WORK/state" 2> "$WORK/ssh.err" &
        wait $!
        answer=$(sed -n 's/^CurrentBMCState *: *//p' "$WORK/state")
        state=${answer:-$state}
        case $answer in
            *.BMCState.Ready) break ;;
            # 進了 Quiesced，除了重開 BMC 就出不來，不用等到時限
            *.BMCState.Quiesced) fail "BMC 有服務失敗，狀態是 $answer" ;;
        esac
    fi
    sleep 0.5
done
ready=$(seconds_since_start)
qemu_running || qemu_died

echo "Ready: $ready 秒"
echo "CurrentBMCState: $state"
# 上面的 Ready 從啟動 QEMU 算起，還包含最後一次 SSH（開機途中 BMC 很忙，實測要 8 秒多）。
# 這裡印 systemd 自己記的時間，從 kernel 啟動算起，不含 U-Boot 和 SSH。
# 兩個一起看，才分得出是 BMC 變慢，還是 SSH 變慢
entered=$(bmc 20 systemctl show multi-user.target -p ActiveEnterTimestampMonotonic --value)
if [[ $entered =~ ^[0-9]+$ ]]; then
    echo "multi-user: $((entered / 1000000)).$((entered / 100000 % 10)) 秒"
else
    echo "multi-user: 讀不到"
fi
# 單引號：$VERSION_ID 要在 BMC 上展開，不是在這台電腦上
# shellcheck disable=SC2016
echo "VERSION_ID: $(bmc 20 '. /etc/os-release; echo "$VERSION_ID"')"

if [ $# -gt 0 ] && [[ -n $FRU && $FRU != none ]]; then
    # 直接寫 EEPROM，不經過 fru-device 的 WriteFru：它會擋下壞的，那樣就看不到 BMC 碰到壞的會怎樣。
    # 寫完要叫 fru-device 再看一次，不然它只在開機時讀。這裡不等它看完，感測器還要幾秒才會出現
    INPUT=$FRU bmc 40 "cat > /sys/bus/i2c/devices/7-0050/eeprom && busctl call xyz.openbmc_project.FruDevice \
        /xyz/openbmc_project/FruDevice xyz.openbmc_project.FruDeviceManager ReScan" 2> "$WORK/ssh.err" ||
        { echo "FRU 寫不進 EEPROM：$(cat "$WORK/ssh.err")" >&2; exit 1; }
    echo "FRU: 寫進 EEPROM 了"
fi

if [ $# -gt 0 ]; then
    # <&0：背景的指令預設讀不到鍵盤，把這支腳本的輸入接給它
    # env --default-signal：背景的指令預設會忽略 Ctrl+C，改回正常
    env --default-signal=INT,QUIT "$@" <&0 &
    CMD=$!
    wait "$CMD" || { echo "指令失敗，結束碼 $?：$*" >&2; exit 1; }
    CMD=
fi
