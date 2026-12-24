#!/bin/bash
# Step 15 的驗收：自己的 machine learn-board 是不是自己的，驅動是不是一定比讀溫度的服務早，
# 再把前面每一步的驗收在它上面跑一次。全部要一個半到兩個小時。結果是 Markdown 表格，印在 stdout。
#
#   scripts/accept-step15.sh [-c CHECKPATCH] [-s "步 步..."] QEMU 目錄
#
#   -s "步..."   只跑這幾個，例如 -s "15 8"。15 是這一步自己的檢查，約三分鐘；其他是那一步的驗收。
#                預設 "15 1 7 8 9 10 11 12 13 14"，Step 3 和 4 的在 7 裡面會跑到。
#                Step 2 和 5 只用到電腦，Step 6 是和官方的 Romulus 比，都和 machine 無關，不在這裡
#   -c CHECKPATCH   給 Step 14 的，見 scripts/accept-step14.sh
#
# 目錄裡要有 scripts/build-image.sh 編的 learn-board.static.mtd（-B）。Step 13 和 14 還要另外三種：
# learn-board-lm75、learn-board-no-lm75、learn-board-tmp105（-B -D lm75，依此類推）
# 需要：sudo apt install qemu-system-arm sshpass ipmitool curl g++ meson libgtest-dev linux-headers-generic
# 後面四個是 Step 9 和 14 的驗收用的，只跑別的就不用裝。給了 -c 也不用 linux-headers-generic
#
# 結束碼：0 = 全部符合，1 = 有任何一項不符合，2 = 用法或環境有問題，130 = 按了 Ctrl+C
set -u

usage() { sed -n '2,/^set/s/^# \{0,1\}//p' "$0" >&2; exit 2; }
HERE=$(cd "$(dirname "$0")" && pwd) || exit 2
STEPS="15 1 7 8 9 10 11 12 13 14"
STYLE=()
INSIDE=
while getopts c:s:x opt; do
    case $opt in
        c) STYLE=(-c "$OPTARG") ;;
        s) STEPS=$OPTARG ;;
        x) INSIDE=1 ;; # 內部用：BMC 已經開好了，由 boot-bmc.sh 帶著這個選項再叫一次自己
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
    [ $# -eq 2 ] || usage
    QEMU=$1
    BOARD=$2/learn-board
    need=
    tools="sshpass"
    for step in $STEPS; do
        case $step in
            15 | 1 | 3 | 4 | 7 | 8 | 9 | 10 | 11 | 12) need+=" $BOARD" ;;
            13) need+=" $BOARD-lm75 $BOARD-no-lm75 $BOARD-tmp105" ;;
            14) need+=" $BOARD-lm75 $BOARD" ;;
            *) usage ;;
        esac
    done
    [ -n "$need" ] || usage
    # Step 4、7 之後都用 curl 問 Redfish，Step 3 用 ipmitool，Step 9 要編函式庫
    [[ " $STEPS " =~ \ (3|7)\  ]] && tools+=" ipmitool curl"
    [[ " $STEPS " =~ \ (15|4|8|9|10|11|12|13|14)\  ]] && tools+=" curl"
    [[ " $STEPS " =~ \ 9\  ]] && tools+=" meson g++"
    for tool in $tools; do
        command -v "$tool" > /dev/null || { echo "找不到 $tool，要裝哪些套件見 $0 的開頭" >&2; exit 2; }
    done
    # 缺了哪個現在就說，不要等前面跑了兩個小時才知道
    for image in $need; do
        [ -r "$image.static.mtd" ] || { echo "找不到 image：$image.static.mtd" >&2; exit 2; }
    done
    DIR=$(mktemp -d) || exit 2
    trap 'rm -rf "$DIR"' EXIT
    trap 'exit 129' HUP
    trap 'exit 130' INT
    trap 'exit 143' TERM
    # learn-board 在 QEMU 裡用的是 ast2600-evb 這塊板子。Step 1、3、4 的驗收沒有 -M，靠這個環境變數
    export DIR BMC_MACHINE=ast2600-evb
    report() { # 到目前為止的表
        echo "CPU: $(sed -n 's/^model name.*: //p' /proc/cpuinfo | head -n 1)"
        echo "QEMU: $("$QEMU" --version 2> /dev/null | head -n 1)"
        echo "SHA-256: $(sha256sum < "$BOARD.static.mtd" 2> /dev/null | cut -d' ' -f1)"
        echo
        echo "| 檢查 | 結果 | 符合 |"
        echo "| --- | --- | --- |"
        cat "$DIR/table"
    }
    give_up() { # 環境有問題，後面不跑了。已經跑完的照樣印出來，那可能是一個小時的結果
        echo "Step $step 的環境有問題，停在這裡。原因在上面" >&2
        [ ! -s "$DIR/table" ] || report
        exit 2
    }

    for step in $STEPS; do
        echo "=== Step $step" >&2
        if [ "$step" = 15 ]; then
            "$HERE/boot-bmc.sh" -M ast2600-evb -q "$QEMU" "$BOARD.static.mtd" -- "$HERE/accept-step15.sh" -x >&2
            code=$?
            [ $code -ne 2 ] || give_up
            # 開不起來的話，表裡一列都沒有，所以一定要有這一列
            said="到了 Ready，沒有服務失敗"
            [ $code -eq 0 ] || said="沒到 Ready、有服務失敗，或 QEMU 關不掉"
            row "這次開機順利" "$said" $code
            continue
        fi
        options=()
        images=("$BOARD.static.mtd")
        case $step in
            7 | 11) options=(-M ast2600-evb) ;;
            13) images=("$BOARD"-{lm75,no-lm75,tmp105}.static.mtd) ;;
            14) options=("${STYLE[@]}") images=("$BOARD"{-lm75,}.static.mtd) ;;
        esac
        "$HERE/accept-step$(printf %02d "$step").sh" "${options[@]}" "$QEMU" "${images[@]}" > "$DIR/said"
        code=$?
        cat "$DIR/said" >&2
        [ $code -ne 2 ] || give_up
        good=$(grep -c '| ✅ |' "$DIR/said")
        # 一項都沒有卻說通過，也不算
        [ $code -eq 0 ] && [ "$good" -gt 0 ]
        ok=$?
        row "Step $step 的驗收" "$good 項符合，$(grep -c '| ❌ |' "$DIR/said") 項不符合" $ok
    done

    report
    ! grep -q '❌' "$DIR/table"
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
SERVICE=xyz.openbmc_project.hwmontempsensor
driver() { bmc "readlink $CHIP/driver | sed 's|.*/||'; grep -c '^learn_lm75 ' /proc/modules" | xargs; }
feel() { # feel <溫度>：四層都看到這個溫度。服務剛啟動時，感測器要過一陣子才出現，所以多試幾次
    for _ in {1..6}; do
        "$HERE/../tools/sensor-path" "$1" >&2 && return 0
        sleep 5
    done
    return 1
}

# shellcheck disable=SC2016 # 在 BMC 上展開
said=$(bmc '. /etc/os-release; echo $OPENBMC_TARGET_MACHINE; hostname' | xargs)
[ "$said" = "learn-board learn-board" ]
ok=$?
row "說自己是誰" "OPENBMC_TARGET_MACHINE 和主機名稱：${said:-問不到}" $ok

# 每一項的結尾是一個 0，換成空白
said=$(bmc "cat /proc/device-tree/model /proc/device-tree/compatible | tr '\\000' ' '" | xargs)
[ "$said" = "Learn Board BMC poyilee1030,learn-board aspeed,ast2600" ]
ok=$?
row "自己的 device tree" "${said:-問不到}" $ok

said=$(bmc "ls /sys/class/net; ls -d /sys/bus/i2c/devices/i2c-*" | sed 's|.*/||' | xargs)
[ "$said" = "eth0 lo i2c-7 i2c-8" ]
ok=$?
row "只有板子上有的" "網路和 I2C：${said:-問不到}" $ok

said=$(bmc busctl get-property io.github.poyilee1030.BootCounter /io/github/poyilee1030/boot_counter \
    io.github.poyilee1030.BootCounter Count)
[ "$said" = "t 1" ]
ok=$?
row "開機計數器" "Count 是 ${said#t }" $ok

said=$(driver)
[ "$said" = "learn-lm75 1" ] && feel 42.3
ok=$?
row "自己的驅動，溫度走到 Redfish" "管那顆晶片的，和載入了幾支：${said:-問不到}" $ok

# 讀溫度的服務啟動時只找一次晶片。兩個時間都從 kernel 啟動算起：驅動的在 kernel 的 log，服務的由 systemd 記
loaded=$(bmc dmesg | sed -n 's/^\[ *\([0-9.]*\)\] learn_lm75: .*/\1/p' | head -n 1)
started=$(bmc systemctl show $SERVICE -p ExecMainStartTimestampMonotonic --value)
before=$(bmc systemctl show $SERVICE -p ExecStartPre --value)
[[ $before = *"/sbin/modprobe learn-lm75 "*"status=0"* ]] &&
    awk -v a="${loaded:-x}" -v b="${started:-x}" 'BEGIN { exit !(a + 0 > 0 && b + 0 > 0 && a * 1e6 < b) }'
ok=$?
row "驅動比服務早" "驅動第 ${loaded:-？} 秒載入，服務第 $(awk -v b="${started:-0}" 'BEGIN { printf "%.1f", b / 1e6 }') 秒啟動$([ -n "$before" ] || echo "，沒有先請 modprobe")" $ok

# 上面那次可能只是剛好。把驅動拿掉，只重新啟動服務，沒有人幫忙載入：不靠運氣的話，它自己會回來
gone=$(bmc "rmmod learn_lm75 && test ! -L $CHIP/driver && echo gone")
bmc systemctl restart $SERVICE
code=$?
said=$(driver)
[ "$gone" = gone ] && [ $code -eq 0 ] && [ "$said" = "learn-lm75 1" ] && feel 61.5
ok=$?
row "重新啟動服務，驅動就回來" "$([ "$gone" = gone ] && echo "rmmod 之後重新啟動" || echo "rmmod 沒有成功")，管那顆晶片的，和載入了幾支：${said:-問不到}" $ok

# 有服務失敗，或問不到，都算開機不順利。要在下一項之前看：主機開不起來，會留下失敗的服務
failed=$(bmc 'systemctl --failed --no-legend --no-pager') || failed=問不到

# 這塊板子沒有接主機，開機一定失敗。要看的是之後要先關電、再重試的時候，管主機狀態的程式還在不在。
# 當掉的會被 systemd 拉起來，--failed 看不出來，所以看它重新啟動過幾次
ran() { bmc systemctl show phosphor-wait-power-off@0 -p ExecMainExitTimestampMonotonic --value; }
before=$(ran) # 開機途中可能就有人跑過它，那次不算
bmc obmcutil poweron >&2
for _ in {1..20}; do
    said=$(ran)
    [ "${said:-0}" = "${before:-0}" ] || break
    sleep 3
done
[ "${said:-0}" != "${before:-0}" ] || said=0
again=$(bmc systemctl show xyz.openbmc_project.State.Host@0 -p NRestarts --value)
[ "${said:-0}" != 0 ] && [ "$again" = 0 ]
ok=$?
row "主機開機失敗，程式沒有當掉" "關電的服務$([ "${said:-0}" != 0 ] && echo 跑過了 || echo 沒有跑)，管主機狀態的重新啟動過 ${again:-？} 次" $ok

# 這次開機的結束碼。上面的檢查有沒有過，看表就知道
[ -z "$failed" ] || { echo "失敗的服務：$failed" >&2; exit 1; }
