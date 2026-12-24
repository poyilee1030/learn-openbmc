#!/bin/bash
# Step 10 的驗收：開一台 EEPROM 是空的 evb-ast2600，寫進不同的 FRU，看 BMC 認不認得這塊板子。
# 認得的話，溫度感測器才會出現。最後重開機一次，看它自己認不認得。約七分鐘。
# 結果是 Markdown 表格，印在 stdout。
#
#   scripts/accept-step10.sh QEMU IMAGE
#
# IMAGE 是 scripts/build-image.sh -E 編出來的 evb-learn.static.mtd
# 需要：sudo apt install qemu-system-arm sshpass curl
#
# 結束碼：0 = 全部符合，1 = 有任何一項不符合，2 = 用法或環境有問題，130 = 按了 Ctrl+C
set -u

usage() { sed -n '2,/^set/s/^# \{0,1\}//p' "$0" >&2; exit 2; }
HERE=$(cd "$(dirname "$0")" && pwd) || exit 2
FRU=$HERE/../tools/fru
INSIDE=
while getopts x opt; do
    case $opt in
        x) INSIDE=1 ;; # 內部用：BMC 已經開好了，由 boot-bmc.sh 帶著這個選項再叫一次自己
        *) usage ;;
    esac
done
shift $((OPTIND - 1))

if [ -z "$INSIDE" ]; then
    [ $# -eq 2 ] || usage
    command -v curl > /dev/null || { echo "找不到 curl，Ubuntu 用 sudo apt install curl" >&2; exit 2; }
    # 開機、等 Ready、關機都交給 Step 1 的腳本。-e none：不要先幫忙寫 FRU，這裡自己寫。
    # exec 讓 Ctrl+C 和結束碼直接歸它管
    exec "$HERE/boot-bmc.sh" -M ast2600-evb -e none -q "$1" "$2" -- "$HERE/accept-step10.sh" -x
fi

# --- 從這裡開始，BMC 已經到 Ready ---
WORK=$(mktemp -d) || exit 2
trap 'rm -rf "$WORK"' EXIT
FAILED=0
TABLE=
# 要傳 $? 的時候先存進變數：同一行前面有 $(...) 的話，$? 會變成那個指令的結束碼
row() { # row <檢查> <結果> <符不符合，0 是符合>
    local mark=✅
    [ "$3" -eq 0 ] || { mark=❌; FAILED=1; }
    TABLE+="| $1 | $2 | $mark |"$'\n'
    echo "$mark $1：$2" >&2
}
bmc() { # 選項的理由見 boot-bmc.sh。INPUT 是要送進去的檔案，沒設就什麼都不送
    timeout --foreground 60 sshpass -p 0penBmc ssh -F /dev/null -p 2222 -o StrictHostKeyChecking=no \
        -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR -o PubkeyAuthentication=no -o ConnectTimeout=20 \
        root@127.0.0.1 "$@" < "${INPUT:-/dev/null}"
}
redfish() { curl -sk -m 60 -o /dev/null -w '%{http_code}' -u root:0penBmc "https://127.0.0.1:2443$1"; }

EEPROM=/sys/bus/i2c/devices/7-0050/eeprom
MANAGER="xyz.openbmc_project.FruDevice /xyz/openbmc_project/FruDevice xyz.openbmc_project.FruDeviceManager"
BOARD=/redfish/v1/Chassis/QEMU_Board
SENSOR=$BOARD/Sensors/temperature_QEMU_Temp

look() { # 一次問完三支服務現在有哪些物件，放進 SEEN。連不上就回失敗，不能當成「沒有」
    SEEN=$(bmc 'busctl tree --list xyz.openbmc_project.FruDevice && busctl tree --list xyz.openbmc_project.EntityManager &&
        busctl tree --list xyz.openbmc_project.HwmonTempSensor')
}
has() { grep -qx "$1" <<< "$SEEN"; }
fru_there() { grep -q 'FruDevice/[A-Z]' <<< "$SEEN"; } # 沒有 FRU 的 I2C 裝置也會列在這裡，名稱是數字，例如 4_29
SENSOR_PATH=/xyz/openbmc_project/sensors/temperature/QEMU_Temp
BOARD_PATH=/xyz/openbmc_project/inventory/system/board/QEMU_Board
TOOK=0
wait_until() { # wait_until <條件...>：最多等 40 秒，TOOK 是等了幾秒
    local began=${EPOCHREALTIME/[.,]/}
    local ok=1
    while [ $ok -ne 0 ] && [ $((${EPOCHREALTIME/[.,]/} - began)) -lt 40000000 ]; do
        look && "$@"
        ok=$?
    done
    TOOK=$(((${EPOCHREALTIME/[.,]/} - began) / 100000))
    TOOK=$((TOOK / 10)).$((TOOK % 10))
    return $ok
}
# 下面這幾個由 wait_until 呼叫，shellcheck 看不出來
# shellcheck disable=SC2317
recognised() { has "$BOARD_PATH" && has "$SENSOR_PATH"; }
unrecognised() { ! has "$BOARD_PATH" && ! has "$SENSOR_PATH"; }
# shellcheck disable=SC2317
is_other() { has /xyz/openbmc_project/FruDevice/Other_Board && unrecognised; }
# shellcheck disable=SC2317
reads_nothing() { ! fru_there; }
stays_unrecognised() { # 多等一下再看。認得的時候通常 7 秒內就有感測器，但 BMC 忙的時候量過一次 16 秒
    sleep 30
    look && unrecognised && [ "$(redfish $BOARD) $(redfish $SENSOR)" = "404 404" ]
}

write() { # write <檔案>：請 fru-device 寫進 EEPROM。它會先檢查，寫完自己再看一次
    # od 在這台電腦上跑，把每個 byte 變成一個數字，直接放進指令裡
    bmc "busctl call $MANAGER WriteFru qyay 7 80 $(stat -c %s "$1") $(od -An -v -tu1 "$1" | tr -s ' \n' ' ')"
}
burn() { INPUT=$1 bmc "cat > $EEPROM && busctl call $MANAGER ReScan"; } # 直接寫，壞的也寫得進去
content() { bmc "dd if=$EEPROM bs=256 count=1 2> /dev/null"; }           # device tree 說它有 1024 byte，只有前 256 是真的

make() { "$FRU" -o "$WORK/$1.bin" "${@:2}" || exit 2; }
broken() { # broken <名稱> <第幾個 byte>：從對的那一份改壞一個 byte
    python3 -c 'import sys; d = bytearray(open(sys.argv[1], "rb").read()); d[int(sys.argv[2])] ^= 0xff
open(sys.argv[3], "wb").write(d)' "$WORK/right.bin" "$2" "$WORK/$1.bin" || exit 2
}
make right
make other BOARD_PRODUCT_NAME="Other Board"
make longer BOARD_PRODUCT_NAME="QEMU Learn Board 2"
broken header 7                                              # 開頭的 checksum
broken length 9                                              # BOARD 這一區的長度
broken area $((8 + $(od -An -tu1 -j 9 -N 1 "$WORK/right.bin") * 8 - 1)) # BOARD 這一區的 checksum
FRU_PATH=/xyz/openbmc_project/FruDevice/QEMU_Learn_Board

# 1. 空的 EEPROM
stays_unrecognised && ! fru_there
ok=$?
row "EEPROM 是空的，沒有感測器" "D-Bus 上 $(grep -c "^$BOARD_PATH\|^$SENSOR_PATH" <<< "$SEEN") 個，Redfish 回 $(redfish $SENSOR)" $ok

# 2. 寫進這塊板子的 FRU，每個欄位都要從 D-Bus 讀得到，內容和工具說的相同
write "$WORK/right.bin" && wait_until has "$FRU_PATH"
ok=$?
named=$TOOK
[ $ok -eq 0 ] && wait_until recognised
ok=$?
appeared=$TOOK
fields=$("$FRU" "$WORK/right.bin")
names=$(awk '{ print $1 }' <<< "$fields" | xargs)
said=$(bmc "busctl get-property xyz.openbmc_project.FruDevice $FRU_PATH xyz.openbmc_project.FruDevice $names")
# shellcheck disable=SC2001
expected=$(sed 's/^[^ ]*  *\(.*\)/s "\1"/' <<< "$fields")
[ -n "$said" ] && [ "$said" = "$expected" ]
same=$?
[ $same -eq 0 ] || diff <(echo "$expected") <(echo "$said") >&2
row "自己寫的產品名稱出現在 D-Bus" "$(sed -n 's/^s //p' <<< "$said" | grep Board)，$(grep -c . <<< "$said") 個欄位都和工具寫的比過" $same
code=$(redfish $SENSOR)
[ $ok -eq 0 ] && [ "$code" = 200 ]
ok=$?
row "名稱對，感測器出現" "寫完 $named 秒後有名稱，再過 $appeared 秒有感測器，Redfish 回 $code" $ok
content > "$WORK/seen.bin"
cmp "$WORK/right.bin" "$WORK/seen.bin" >&2
ok=$?
row "EEPROM 裡就是那 256 個 byte" "讀回來 $(stat -c %s "$WORK/seen.bin") byte" $ok

# 3. 別的名稱。等到 D-Bus 上是新的名稱，才知道 BMC 看過了
write "$WORK/other.bin" && wait_until is_other
ok=$?
gone=$TOOK
[ $ok -eq 0 ] && stays_unrecognised
ok=$?
row "換成別的名稱，感測器不見" "寫完之後 $gone 秒，Redfish 回 $(redfish $SENSOR)" $ok
# entity-manager 的比對是 regular expression，只要有一段符合就算。名稱裡有我們的，也不能認成我們的
write "$WORK/longer.bin" && wait_until has /xyz/openbmc_project/FruDevice/QEMU_Learn_Board_2 && stays_unrecognised
ok=$?
row "名稱後面多一個 2，也不認" "Redfish 回 $(redfish $SENSOR)" $ok

# 4. 壞掉的。工具三種都說有問題，BMC 不是，所以照實際的反應寫死。上游改了的話會紅，文件也要跟著改
found=
for kind in header length area; do
    "$FRU" "$WORK/$kind.bin" > /dev/null 2>&1
    [ $? -ne 1 ] || found+="$kind "
done
[ "$found" = "header length area " ]
ok=$?
row "工具看得出三種都壞了" "開頭的 checksum、長度、一區的 checksum" $ok
refused() { # refused <名稱>：WriteFru 不收，EEPROM 也沒有被動到
    local before
    before=$(content | sha256sum)
    ! write "$WORK/$1.bin" 2> /dev/null && [ "$(content | sha256sum)" = "$before" ]
}
# 每一種之前都先放回對的，後面「不見了」才有意義
write "$WORK/right.bin" && wait_until recognised && write "$WORK/header.bin" && wait_until reads_nothing && stays_unrecognised
ok=$?
row "開頭的 checksum 錯" "WriteFru 照樣寫進去，之後 D-Bus 上就沒有 FRU，Redfish 回 $(redfish $SENSOR)" $ok
write "$WORK/right.bin" && wait_until recognised && refused length && burn "$WORK/length.bin" &&
    wait_until reads_nothing && stays_unrecognised
ok=$?
row "長度錯" "WriteFru 不收；直接寫進去的話，D-Bus 上沒有 FRU，Redfish 回 $(redfish $SENSOR)" $ok
refused area && burn "$WORK/area.bin" && wait_until recognised
ok=$?
row "一區的 checksum 錯" "WriteFru 不收；直接寫進去的話，BMC 還是認了，Redfish 回 $(redfish $SENSOR)" $ok

# 5. 重開機。真的板子是開機前就有 FRU，沒有人在旁邊寫
# 先放好記號再重開，而且要確定放好了：沒有記號就當成重開過，所以不能把「沒放成功」也算進去
burn "$WORK/right.bin" && bmc 'touch /run/before-reboot'
marked=$?
[ $marked -ne 0 ] || bmc reboot 2> /dev/null # 連線會被它自己切斷，結束碼不能用
back=1
for ((i = 0; marked == 0 && i < 100; i++)); do
    # /run 在記憶體裡，那個檔案不見了，才是重開過
    if bmc 'test ! -e /run/before-reboot && obmcutil state' 2> /dev/null | grep -q 'BMCState\.Ready'; then
        back=0
        break
    fi
    sleep 3
done
[ $back -eq 0 ] && wait_until recognised && content | cmp "$WORK/right.bin" - >&2
ok=$?
row "重開機之後，沒有人寫也認得" "Redfish 回 $(redfish $SENSOR)" $ok

echo "| 檢查 | 結果 | 符合 |"
echo "| --- | --- | --- |"
printf %s "$TABLE"
exit $FAILED
