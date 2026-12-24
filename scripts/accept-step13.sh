#!/bin/bash
# Step 13 的驗收：三個 image 只差在 device tree，看 kernel 的 I2C bus 8 上有沒有那顆溫度感測器、是誰加的、一格幾度。
# 開機四次，約九分鐘。結果是 Markdown 表格，印在 stdout。
#
#   scripts/accept-step13.sh QEMU LEARN NO_LM75 TMP105
#
# 三個 image 是 scripts/build-image.sh 編出來的：-E 的 evb-learn.static.mtd、
# -D no-lm75 的 evb-no-lm75.static.mtd、-D tmp105 的 evb-tmp105.static.mtd
# 需要：sudo apt install qemu-system-arm sshpass curl
#
# 結束碼：0 = 全部符合，1 = 有任何一項不符合，2 = 用法或環境有問題，130 = 按了 Ctrl+C
set -u

usage() { sed -n '2,/^set/s/^# \{0,1\}//p' "$0" >&2; exit 2; }
HERE=$(cd "$(dirname "$0")" && pwd) || exit 2
INSIDE=
while getopts x: opt; do
    case $opt in
        x) INSIDE=$OPTARG ;; # 內部用：BMC 已經開好了，由 boot-bmc.sh 帶著這個選項再叫一次自己。值是要做哪一組檢查
        *) usage ;;
    esac
done
shift $((OPTIND - 1))

if [ -z "$INSIDE" ]; then
    [ $# -eq 4 ] || usage
    for image in "${@:2}"; do
        [ -r "$image" ] || { echo "找不到 image：$image" >&2; exit 2; }
    done
    command -v curl > /dev/null || { echo "找不到 curl，Ubuntu 用 sudo apt install curl" >&2; exit 2; }
    TABLE=$(mktemp) || exit 2
    OTHER=$(mktemp) || exit 2
    trap 'rm -f "$TABLE" "$OTHER"' EXIT
    trap 'exit 129' HUP
    trap 'exit 130' INT
    trap 'exit 143' TERM
    export TABLE OTHER
    # 別的板子的 FRU，第三次開機時用。先做好，做不出來就不用開機
    "$HERE/../tools/fru" -o "$OTHER" BOARD_PRODUCT_NAME="Other Board" >&2 || exit 2
    QEMU=$1
    BAD= # 哪幾次開機的結束碼不是 0
    boot() { # boot <哪一組檢查> <boot-bmc.sh 的選項和 image...>
        local code
        echo "=== $1" >&2
        "$HERE/boot-bmc.sh" -M ast2600-evb -q "$QEMU" "${@:2}" -- "$HERE/accept-step13.sh" -x "$1" >&2
        code=$?
        [ $code -ne 2 ] || exit 2
        [ $code -eq 0 ] || BAD+=" $1"
    }
    # -e none：EEPROM 是空的，entity-manager 就不認得這塊板子，Step 8 的 JSON 等於不在。
    # 這樣 kernel 裡有什麼，全部是 device tree 說的
    boot learn -e none "$2"
    boot by-hand -e none "$3"
    boot by-itself "$3"
    boot tmp105 "$4"
    echo "| 檢查 | 結果 | 符合 |"
    echo "| --- | --- | --- |"
    cat "$TABLE"
    # 沒開起來的那一次，表裡就沒有它的那幾列，所以一定要有這一列
    if [ -z "$BAD" ]; then
        echo "| 每一次開機都順利 | 4 次都到了 Ready，沒有服務失敗 | ✅ |"
    else
        echo "| 每一次開機都順利 | 不順利的：${BAD# } | ❌ |"
    fi
    ! grep -q '❌' "$TABLE" && [ -z "$BAD" ]
    exit
fi

# --- 從這裡開始，BMC 已經到 Ready ---
# 要傳 $? 的時候先存進變數：同一行前面有 $(...) 的話，$? 會變成那個指令的結束碼
row() { # row <檢查> <結果> <符不符合，0 是符合>
    local mark=✅
    [ "$3" -eq 0 ] || mark=❌
    echo "| $1 | $2 | $mark |" | tee -a "$TABLE"
}
bmc() { # 選項的理由見 boot-bmc.sh。INPUT 是要送進去的檔案，沒設就什麼都不送
    timeout --foreground 60 sshpass -p 0penBmc ssh -F /dev/null -p 2222 -o StrictHostKeyChecking=no \
        -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR -o PubkeyAuthentication=no -o ConnectTimeout=20 \
        root@127.0.0.1 "$@" < "${INPUT:-/dev/null}"
}
redfish() { curl -sk -m 60 -o /dev/null -w '%{http_code}' -u root:0penBmc "https://127.0.0.1:2443$1"; }
SENSOR=/redfish/v1/Chassis/QEMU_Board/Sensors/temperature_QEMU_Temp
DEVICES=/sys/bus/i2c/devices

look() { # 問 kernel 一次，放進兩個變數。連不上時兩個都是空的，不會和「沒有」混在一起
    # DEVICE：裝置的名稱，和它在 device tree 裡的 compatible。沒有 of_node 就是開機之後才有人加的，寫成 by-hand
    # NODE：device tree 裡 bus 8 底下有沒有寫位址 0x4d 的東西
    local said
    # 在 BMC 上展開。compatible 的結尾有一個 0，要去掉。先看 i2c-8 在不在：bus 不見了，不能當成裝置不見了
    said=$(bmc "cd $DEVICES/i2c-8/of_node/ && cd $DEVICES/ && if [ ! -e 8-004d ]; then echo none
        elif [ -e 8-004d/of_node ]; then echo \$(cat 8-004d/name) \$(tr -d '\\000' < 8-004d/of_node/compatible)
        else echo \$(cat 8-004d/name) by-hand; fi && for node in i2c-8/of_node/*@4d; do [ ! -e \$node ] || echo \${node##*/}; done && echo end")
    DEVICE=
    NODE=
    [[ $said = *end ]] || return 1
    DEVICE=$(head -n 1 <<< "$said")
    NODE=$(sed '1d;$d' <<< "$said")
    NODE=${NODE:-none}
}
is() { look; [ "$DEVICE" = "$1" ]; }
wait_until() { # wait_until <條件...>：最多等 40 秒，TOOK 是等了幾秒
    local began=${EPOCHREALTIME/[.,]/}
    local ok=1
    while [ $ok -ne 0 ] && [ $((${EPOCHREALTIME/[.,]/} - began)) -lt 40000000 ]; do
        "$@"
        ok=$?
    done
    TOOK=$(((${EPOCHREALTIME/[.,]/} - began) / 100000))
    TOOK=$((TOOK / 10)).$((TOOK % 10))
    return $ok
}
add() { bmc "echo $1 0x4d > $DEVICES/i2c-8/new_device"; }
delete() { bmc "echo 0x4d > $DEVICES/i2c-8/delete_device"; }
# 不收的時候要由 BMC 自己說，不能只看結束碼：斷線也是失敗，那樣根本沒有試到
refuses_to_delete() { [ "$(bmc "echo 0x4d 2> /dev/null > $DEVICES/i2c-8/delete_device || echo refused")" = refused ]; }
# 這版的 lm75 驅動認得 12 bit 的型號，設定晶片的那一行卻有 bug，沒有設進去，晶片照開機時的 9 bit 量（kernel 6.18.68，
# 上游在 05aaac8746c5 修好了）。寫 update_interval 走的是另一條路，設得進去；220 毫秒量一次，就是 12 bit。
# 哪一天「還是 0.5 度一格」那兩列紅了，就是 kernel 裡的這個 bug 修好了，不用再寫
sharpen() { bmc "cd $DEVICES/8-004d/hwmon/hwmon* && echo 220 > update_interval"; }
# 設成不在格子上的溫度，才看得出是幾個 bit。42 度在兩種格子上都有
feel() { # feel <tools/sensor-path 的參數...>：READ 是 BMC 這邊讀到的值，每一層都相同就只寫一次
    local said code
    said=$("$HERE/../tools/sensor-path" "$@")
    code=$?
    echo "$said" >&2
    READ=$(awk '/^(sysfs|D-Bus|Redfish) / && !seen[$2]++ { printf "%s%s", sep, $2; sep = "、" }' <<< "$said")
    READ=${READ:-沒有}
    return $code
}

case $INSIDE in
    learn)
        sleep 30 # 認得板子的話，這段時間裡感測器就會出現，見 docs/baseline.md 的 Step 10
        look
        code=$(redfish $SENSOR)
        [ "$DEVICE/$NODE/$code" = "lm75 national,lm75/lm75@4d/404" ]
        ok=$?
        row "device tree 有寫，裝置就在" "sysfs 是 $DEVICE；entity-manager 不認得板子，Redfish 回 $code" $ok
        refuses_to_delete && look && [ "$DEVICE" = "lm75 national,lm75" ]
        ok=$?
        row "device tree 加的，用 delete_device 拿不掉" "sysfs 還是 $DEVICE" $ok
        ;;
    by-hand)
        sleep 30
        look
        code=$(redfish $SENSOR)
        [ "$DEVICE/$NODE/$code" = none/none/404 ]
        ok=$?
        row "device tree 沒寫，就沒有裝置" "sysfs 是 $DEVICE，device tree 裡是 $NODE" $ok
        said=$(bmc 'i2cget -y 8 0x4d 0 w && ! i2cget -y 8 0x4e 0 w')
        ok=$?
        row "晶片其實還在" "直接問 0x4d，回 $(head -n 1 <<< "${said:-不出來}")；旁邊的 0x4e 沒有人回答" $ok
        READ=沒有
        add lm75 && is "lm75 by-hand" && feel --sysfs 42.3
        ok=$?
        row "手動加回來，kernel 就有了" "sysfs 是 $DEVICE，42.3 度讀到 $READ" $ok
        delete && is none
        ok=$?
        row "手動加的，拿得掉" "sysfs 是 $DEVICE" $ok
        READ=沒有
        add tmp105 && is "tmp105 by-hand" && feel --sysfs 42.3
        ok=$?
        row "型號寫成 tmp105，還是 0.5 度一格" "sysfs 是 $DEVICE，42.3 度讀到 $READ" $ok
        READ=沒有
        is "tmp105 by-hand" && sharpen && feel --sysfs --step 0.0625 42.3
        ok=$?
        row "手動加的，寫了 update_interval 就是 0.0625 度一格" "42.3 度讀到 $READ" $ok
        # 先確定重開之前它在，再放好記號。/run 在記憶體裡，記號不見了才是重開過
        [ "$DEVICE" = "tmp105 by-hand" ] && bmc 'touch /run/before-reboot'
        marked=$?
        [ $marked -ne 0 ] || bmc reboot 2> /dev/null # 連線會被它自己切斷，結束碼不能用
        back=1
        # 用時間算，不用次數：BMC 卡住的時候，問一次就可能要一分鐘
        deadline=$((SECONDS + 300))
        while [ $marked -eq 0 ] && [ $SECONDS -lt $deadline ]; do
            if bmc 'test ! -e /run/before-reboot && obmcutil state' 2> /dev/null | grep -q 'BMCState\.Ready'; then
                back=0
                break
            fi
            sleep 3
        done
        said="300 秒內沒有回到 Ready"
        [ $back -eq 0 ] && is none
        ok=$?
        [ $back -ne 0 ] || said="sysfs 是 $DEVICE"
        row "重開機之後，手動加的就不見了" "$said" $ok
        ;;
    by-itself)
        wait_until is "tmp75 by-hand"
        ok=$?
        [ $ok -eq 0 ] && [ "$NODE" = none ]
        ok=$?
        row "認得板子的話，裝置自己回來" "等了 $TOOK 秒，sysfs 是 $DEVICE，device tree 裡是 $NODE" $ok
        # 先讀一次，是等 dbus-sensors 把感測器放上去：它可能還會把裝置拿掉重加，太早寫就白寫了
        feel 42.3
        READ=沒有
        is "tmp75 by-hand" && sharpen && feel --step 0.0625 42.3 -10.3
        ok=$?
        row "自己回來的，寫了 update_interval，四層都是 0.0625 度一格" "42.3 和 -10.3 度，讀到 $READ" $ok
        TOOK=0
        [ "$DEVICE" = "tmp75 by-hand" ] && INPUT=$OTHER bmc "cat > $DEVICES/7-0050/eeprom && busctl call xyz.openbmc_project.FruDevice \
            /xyz/openbmc_project/FruDevice xyz.openbmc_project.FruDeviceManager ReScan" && wait_until is none
        ok=$?
        row "換成別的板子，裝置又不見" "等了 $TOOK 秒，sysfs 是 $DEVICE" $ok
        ;;
    tmp105)
        READ=沒有
        look
        [ "$DEVICE/$NODE" = "tmp105 ti,tmp105/lm75@4d" ] && feel 42.3
        ok=$?
        row "device tree 裡的型號換了，kernel 跟著換，還是 0.5 度一格" "sysfs 是 $DEVICE，42.3 度讀到 $READ" $ok
        READ=沒有
        is "tmp105 ti,tmp105" && sharpen && feel --step 0.0625 42.3 -10.3
        ok=$?
        row "device tree 加的，寫了 update_interval，四層都是 0.0625 度一格" "42.3 和 -10.3 度，讀到 $READ" $ok
        ;;
    *) usage ;;
esac

# 這次開機的結束碼：有服務失敗，或問不到，都算不順利。上面的檢查有沒有過，看表就知道
failed=$(bmc 'systemctl --failed --no-legend --no-pager') || failed=問不到
[ -z "$failed" ] || { echo "失敗的服務：$failed" >&2; exit 1; }
