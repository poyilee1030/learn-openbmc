#!/bin/bash
# Step 14 的驗收：同一顆溫度感測器，一次用 kernel 內建的 lm75，一次用自己寫的驅動，讀到的要一樣。
# 再用自己的驅動跑一次 Step 8 的驗收，和檢查寫法。開機三次，約十分鐘。結果是 Markdown 表格，印在 stdout。
#
#   scripts/accept-step14.sh [-c CHECKPATCH] QEMU LEARN LEARN_LM75
#
#   -c CHECKPATCH   kernel 原始碼裡的 scripts/checkpatch.pl。不給的話，用這台電腦的 linux-headers 附的
#
# 兩個 image 是 scripts/build-image.sh 編出來的：-E 的 evb-learn.static.mtd、-D learn-lm75 的 evb-learn-lm75.static.mtd
# 需要：sudo apt install qemu-system-arm sshpass curl
#
# 結束碼：0 = 全部符合，1 = 有任何一項不符合，2 = 用法或環境有問題，130 = 按了 Ctrl+C
set -u

# 十個溫度。四個在 0.5 度的格子上；其他的不在，看得出往哪邊捨去；頭尾是晶片存得下的上下限
TEMPS=(-128 -55 -10.3 -0.1 0 0.4 25 42.3 85.7 127.9)
# 寫進上下限的數字，單位是千分之一度：剛好在兩格中間的一正一負，和超出範圍的一正一負
LIMITS="80250 -10250 200000 -200000"

usage() { sed -n '2,/^set/s/^# \{0,1\}//p' "$0" >&2; exit 2; }
HERE=$(cd "$(dirname "$0")" && pwd) || exit 2
CHECKPATCH=
INSIDE=
while getopts c:x: opt; do
    case $opt in
        c) CHECKPATCH=$OPTARG ;;
        x) INSIDE=$OPTARG ;; # 內部用：BMC 已經開好了，由 boot-bmc.sh 帶著這個選項再叫一次自己。值是哪一支驅動
        *) usage ;;
    esac
done
shift $((OPTIND - 1))

# 要傳 $? 的時候先存進變數：同一行前面有 $(...) 的話，$? 會變成那個指令的結束碼
row() { # row <檢查> <結果> <符不符合，0 是符合>
    local mark=✅
    [ "$3" -eq 0 ] || mark=❌
    echo "| $1 | $2 | $mark |" | tee -a "$DIR/table" >&2
}

if [ -z "$INSIDE" ]; then
    [ $# -eq 3 ] || usage
    for image in "$2" "$3"; do
        [ -r "$image" ] || { echo "找不到 image：$image" >&2; exit 2; }
    done
    for tool in curl perl; do
        command -v $tool > /dev/null || { echo "找不到 $tool，Ubuntu 用 sudo apt install $tool" >&2; exit 2; }
    done
    if [ -z "$CHECKPATCH" ]; then
        CHECKPATCH=$(printf '%s\n' "${HEADERS:-/usr/src}"/linux-headers-*/scripts/checkpatch.pl | sort -V | tail -n 1)
    fi
    [ -r "$CHECKPATCH" ] ||
        { echo "找不到 checkpatch.pl。Ubuntu 用 sudo apt install linux-headers-generic，或用 -c 指定" >&2; exit 2; }
    DIR=$(mktemp -d) || exit 2
    trap 'rm -rf "$DIR"' EXIT
    trap 'exit 129' HUP
    trap 'exit 130' INT
    trap 'exit 143' TERM
    export DIR
    BAD= # 哪幾次開機的結束碼不是 0

    # --no-tree：這裡不是 kernel 的原始碼。-f：檢查整個檔案，不是 patch。
    # 它找到 error 或 warning 都回 1，要看的是總數；檔案一個一個給，才不會有哪個沒檢查到
    said=
    ok=0
    for file in learn-lm75.c convert.h; do
        full=$(perl "$CHECKPATCH" --no-tree -f "$HERE/../learn-lm75/$file")
        echo "$full" >&2
        total=$(grep '^total:' <<< "$full")
        [[ $total = "total: 0 errors,"* ]] || ok=1
        said+="${said:+；}$file：${total:-沒有結果}"
    done
    row "checkpatch.pl 沒有 error" "$said" $ok

    boot() { # boot <哪一支驅動> <image>
        local code
        echo "=== $1" >&2
        "$HERE/boot-bmc.sh" -M ast2600-evb -q "$QEMU" "$2" -- "$HERE/accept-step14.sh" -x "$1" >&2
        code=$?
        [ $code -ne 2 ] || exit 2
        [ $code -eq 0 ] || BAD+=" $1"
    }
    QEMU=$1
    boot built-in "$2"
    boot ours "$3"
    echo "=== Step 8 的驗收" >&2
    "$HERE/accept-step08.sh" "$1" "$3" > "$DIR/step08"
    code=$?
    cat "$DIR/step08" >&2
    [ $code -ne 2 ] || exit 2
    good=$(grep -c '| ✅ |$' "$DIR/step08")
    [ $code -eq 0 ] && [ "$good" -gt 0 ]
    ok=$?
    row "Step 8 的驗收，一個字不改" "$good 項符合，$(grep -c '| ❌ |$' "$DIR/step08") 項不符合" $ok

    echo "兩支驅動讀到的溫度，單位是度："
    echo
    echo "| 設成 | 內建的 lm75 | 自己的 | 相同 |"
    echo "| --- | --- | --- | --- |"
    for i in "${!TEMPS[@]}"; do
        a=$(sed -n "$((i + 1))p" "$DIR/built-in" 2> /dev/null)
        b=$(sed -n "$((i + 1))p" "$DIR/ours" 2> /dev/null)
        mark=❌
        [ -z "$a" ] || [ "$a" != "$b" ] || mark=✅
        echo "| ${TEMPS[i]} | ${a:-沒有} | ${b:-沒有} | $mark |"
    done
    echo
    echo "| 檢查 | 結果 | 符合 |"
    echo "| --- | --- | --- |"
    cat "$DIR/table"
    # 沒開起來的那一次，表裡就沒有它的那幾列，所以一定要有這一列
    if [ -z "$BAD" ]; then
        echo "| 每一次開機都順利 | 都到了 Ready，沒有服務失敗 | ✅ |"
    else
        echo "| 每一次開機都順利 | 不順利的：${BAD# } | ❌ |"
    fi
    ! grep -q '❌' "$DIR/table" && [ -z "$BAD" ]
    exit
fi

# --- 從這裡開始，BMC 已經到 Ready ---
export BMC_PASSWORD=0penBmc # 你的 shell 裡可能設了別台 BMC 的密碼
bmc() { # 選項的理由見 boot-bmc.sh
    timeout --foreground 60 sshpass -p 0penBmc ssh -F /dev/null -p 2222 -o StrictHostKeyChecking=no \
        -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR -o PubkeyAuthentication=no -o ConnectTimeout=20 \
        root@127.0.0.1 "$@" < /dev/null
}
CHIP=/sys/bus/i2c/devices/8-004d
who() { # 現在是誰在管這顆晶片：驅動的名稱，和 device tree 寫的型號。沒有驅動就是 none。問不到是空的
    # compatible 的結尾有一個 0，要去掉
    # shellcheck disable=SC2016 # 在 BMC 上展開
    bmc 'cd '$CHIP' || exit 1; d=$(readlink driver); d=${d##*/}; echo ${d:-none} $(tr -d "\000" < of_node/compatible)'
}
temperatures() { # 設成十個溫度，每個印一行 kernel 讀到的值。工具自己也會檢查是不是往下捨去到那一格
    local said code
    said=$("$HERE/../tools/sensor-path" --sysfs "${TEMPS[@]}")
    code=$?
    echo "$said" >&2
    awk '$1 == "sysfs" { print $2 }' <<< "$said" > "$DIR/$INSIDE"
    [ $code -eq 0 ] && [ "$(wc -l < "$DIR/$INSIDE")" -eq ${#TEMPS[@]} ]
}
limits() { # 寫進上下限再讀回來，兩個檔案各寫一輪
    bmc "cd $CHIP/hwmon/hwmon* && for f in temp1_max temp1_max_hyst; do
        for v in $LIMITS; do echo \$v > \$f && cat \$f || echo 寫不進去; done; done" | xargs
}

case $INSIDE in
    built-in)
        said=$(who)
        [ "$said" = "lm75 national,lm75" ]
        ok=$?
        row "對照組用的是內建的驅動" "${said:-問不到}" $ok
        temperatures
        ok=$?
        row "內建的，十個溫度都往下捨去到 0.5 度" "$(xargs < "$DIR/$INSIDE")" $ok
        limits > "$DIR/limits"
        ;;
    ours)
        said=$(who)
        # hwmon 的名稱是驅動自己取的，module 是真的載入的，不是編在 kernel 裡
        name=$(bmc "cat $CHIP/hwmon/hwmon*/name && grep -c '^learn_lm75 ' /proc/modules")
        [ "$said" = "learn-lm75 poyilee1030,learn-lm75" ] && [ "$(xargs <<< "$name")" = "learn_lm75 1" ]
        ok=$?
        [ $ok -eq 0 ] || said="${said:-問不到}；hwmon 的名稱，和載入了幾支：$(xargs <<< "$name")"
        row "開機就用自己的驅動，沒有人動手" "$said" $ok
        temperatures && cmp -s "$DIR/ours" "$DIR/built-in"
        ok=$?
        same=$(paste -d' ' "$DIR/built-in" "$DIR/ours" 2> /dev/null | awk 'NF == 2 && $1 == $2' | wc -l)
        row "十個溫度，和內建的相同" "$same 個相同" $ok
        said=$(limits)
        theirs=$(cat "$DIR/limits" 2> /dev/null)
        # 先確定是對的，兩邊錯得一樣不算相同
        right="80500 -10500 125000 -55000"
        [ "$said" = "$right $right" ] && [ "$said" = "$theirs" ]
        ok=$?
        [ $ok -eq 0 ] || right="${said:-沒有}，內建的是 ${theirs:-沒有}" # 前四個是 temp1_max，後四個是 temp1_max_hyst
        row "寫上下限，和內建的相同" "寫 $LIMITS，兩個檔案都讀回 $right" $ok
        # 卸載和載入。拿掉的是驅動，裝置還在，因為它是 device tree 加的
        gone=$(bmc "rmmod learn_lm75 && test ! -e $CHIP/hwmon && echo gone")
        "$HERE/../tools/sensor-path" --sysfs -t 5 >&2
        code=$?
        said=$(who)
        [ "$gone" = gone ] && [ $code -eq 2 ] && [ "$said" = "none poyilee1030,learn-lm75" ]
        ok=$?
        said="驅動是 $(cut -d' ' -f1 <<< "${said:-問不到}")"
        [ "$gone" = gone ] || said+="，rmmod 之後 hwmon 還在，或 rmmod 失敗"
        [ $code -ne 0 ] || said+="，溫度還讀得到"
        row "卸載之後，裝置還在，讀不到溫度" "$said" $ok
        bmc 'modprobe learn-lm75' && "$HERE/../tools/sensor-path" --sysfs 61.5 >&2
        code=$?
        said=$(who)
        [ $code -eq 0 ] && [ "$said" = "learn-lm75 poyilee1030,learn-lm75" ]
        ok=$?
        said="驅動是 $(cut -d' ' -f1 <<< "${said:-問不到}")"
        [ $code -eq 0 ] || said+="，modprobe 失敗，或 61.5 度讀不對"
        row "再載入就回來了" "$said" $ok
        ;;
    *) usage ;;
esac

# 這次開機的結束碼：有服務失敗，或問不到，都算不順利。上面的檢查有沒有過，看表就知道
failed=$(bmc 'systemctl --failed --no-legend --no-pager') || failed=問不到
[ -z "$failed" ] || { echo "失敗的服務：$failed" >&2; exit 1; }
