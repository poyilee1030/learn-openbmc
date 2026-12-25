#!/bin/bash
# Step 16 的驗收：讓開機計數器在 BMC 上真的當掉，看 gdb 指到的是不是出錯的那一行，再確認修好的不會當掉。
# 約八分鐘。結果是 Markdown 表格，印在 stdout。
#
#   scripts/accept-step16.sh QEMU 目錄
#
# 目錄裡要有 scripts/build-image.sh 編的三個檔案：
#   learn-board.static.mtd                  -B 編的，修好的
#   learn-board-crash.static.mtd            -g -B -D crash 編的，把 bug 放回去的
#   learn-board-crash.debug.tar.zst         同一次編的除錯資訊，第一次會解開在旁邊
# 需要：sudo apt install qemu-system-arm sshpass gdb-multiarch zstd
#
# 結束碼：0 = 全部符合，1 = 有任何一項不符合，2 = 用法或環境有問題，130 = 按了 Ctrl+C
set -u

usage() { sed -n '2,/^set/s/^# \{0,1\}//p' "$0" >&2; exit 2; }
HERE=$(cd "$(dirname "$0")" && pwd) || exit 2
SERVICE=boot-counter
NAME=io.github.poyilee1030.BootCounter
OBJECT=/io/github/poyilee1030/boot_counter
STATE=/var/lib/$SERVICE

# 要傳 $? 的時候先存進變數：同一行前面有 $(...) 的話，$? 會變成那個指令的結束碼
row() { # row <檢查> <結果> <符不符合，0 是符合>
    local mark=✅
    [ "$3" -eq 0 ] || mark=❌
    echo "| $1 | $2 | $mark |" | tee -a "$DIR/table" >&2
}
bmc() { # 選項的理由見 boot-bmc.sh
    timeout --foreground 100 sshpass -p 0penBmc ssh -F /dev/null -p 2222 -o StrictHostKeyChecking=no \
        -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR -o PubkeyAuthentication=no -o ConnectTimeout=20 \
        root@127.0.0.1 "$@" < /dev/null
}
show() { bmc systemctl show "$1" -p "$2" --value; } # show <服務> <哪一項>
count() { bmc busctl get-property $NAME $OBJECT $NAME Count | sed -n 's/^t //p'; }

# block：讓次數存不進去，等服務說好十秒後再試，然後又可以存了，再呼叫 Reset。
# 暫存檔的位置放一個目錄，就寫不進去。要連著做完，中間不能超過十秒，所以放在同一次 SSH
block() {
    bmc "mkdir $STATE/count.tmp && rm $STATE/count && systemctl reset-failed $SERVICE &&
        systemctl restart $SERVICE && rmdir $STATE/count.tmp && busctl call $NAME $OBJECT $NAME Reset" >&2
}

restarted() { # restarted <服務>：等它當掉又被 systemd 拉起來，最多一分半鐘
    local i
    for ((i = 0; i < 30; i++)); do
        [[ $(show "$1" NRestarts) =~ ^[1-9] ]] && return 0
        sleep 3
    done
    return 1
}
stored() { # stored：最後一次當掉的有沒有存到 core
    local i
    # 還在收的話，清單裡最後一個是上一次的。收一個要七到九秒
    for ((i = 0; i < 20; i++)); do
        [ -n "$(bmc systemctl list-units --plain --no-legend "'systemd-coredump@*'")" ] || break
        sleep 3
    done
    [[ $(bmc coredumpctl list --no-legend --no-pager | tail -n 1) != *" none "* ]]
}
trace() { # trace：最後一次當掉的，gdb 怎麼說。放在 $DIR/trace
    "$HERE/../tools/crash-trace" -d "$DEBUG" > "$DIR/trace"
    local code=$?
    cat "$DIR/trace" >&2
    return $code
}
# 「自己的程式」那一段，每一層一行：檔名:行號 函式
ours() { sed -n '/^自己的程式/,$s/^  \([^ ].*\)/\1/p' "$DIR/trace"; }

with_the_bug() {
    local a b code callback up before tries

    # --- 當掉 ---
    # 壞掉的長度偶爾會讓它配置很多記憶體，core 大到 flash 放不下，那就再來一次
    for tries in 1 2 3; do
        block && restarted $SERVICE
        code=$?
        stored && break
        echo "第 $tries 次沒有存到 core" >&2
    done
    a=$(bmc "journalctl -b -o cat -u $SERVICE" | sed -n 's/.*Main process exited, \(code=dumped, .*\)/\1/p' | tail -n 1)
    # 碰到還回去的記憶體之後會怎樣，看那裡剛好是什麼：多半是 SEGV，也可能丟出沒有人接的例外，變成 ABRT
    [ $code -eq 0 ] && [[ $a = "code=dumped, status=11/SEGV" || $a = "code=dumped, status=6/ABRT" ]]
    code=$?
    [ "$tries" -eq 1 ] || a+="，前 $((tries - 1)) 次的 core 太大，沒有存到"
    row "等著再存的時候呼叫 Reset" "${a:-沒有當掉}" $code

    # 只看表面的話，什麼事都沒有：這就是要會看 core 的原因
    up=$(show $SERVICE ActiveState)
    a=$(count)
    b=$(bmc systemctl --failed --no-legend --no-pager) || b=問不到
    [ "$up,$a,$b" = "active,0," ]
    code=$?
    row "當掉之後，從外面看" "服務是 $up，Count 是 $a，失敗的服務：${b:-沒有}" $code

    # --- gdb 指到哪裡。答案從原始碼找，不寫死行號 ---
    # 最後停在哪一行每次可能不同，但一定是從這個 callback 進去的，寫錯的也是它
    trace
    code=$?
    callback=$(line '[this] { run(); }')
    [ $code -eq 0 ] && [ -n "$callback" ] && grep -q '^程式：/usr/bin/boot-counter，.*和除錯資訊相同' "$DIR/trace" &&
        ours | grep -q "^src/counter.cpp:$callback .*lambda"
    code=$?
    row "gdb 指到的檔案和行號" "$(ours | cut -d' ' -f1 | uniq | awk '{ printf "%s%s", (NR > 1 ? " ← " : ""), $0 }')；出錯的 callback 在第 ${callback:-？} 行" $code

    # 後續清單的問題：core 十幾秒後就不見了，去了哪裡
    a=$(bmc ls /var/lib/systemd/coredump | xargs)
    b=$(sed -n 's/^core：//p' "$DIR/trace")
    [ -z "$a" ] && [[ $b = */obmcdump_* ]]
    code=$?
    row "core 檔案去了哪裡" "原來的位置：${a:-空的}；在 ${b##*/} 裡" $code

    # --- 30 秒內第三次啟動 ---
    # shellcheck disable=SC2016 # 在 BMC 上展開
    a=$(bmc 'S='$SERVICE'; state() { systemctl show $S -p ActiveState --value; }
        systemctl reset-failed $S; systemctl restart $S
        for i in 1 2 3 4; do
            kill -9 $(systemctl show $S -p MainPID --value); sleep 1
            for j in 1 2 3 4 5 6 7 8; do [ $(state) != activating ] && break; sleep 1; done
            [ $(state) = active ] || break
        done
        echo $i $(state) $(systemctl show $S -p Result --value)
        systemctl start $S 2> /dev/null; echo $?
        systemctl reset-failed $S; systemctl start $S; echo $? $(state)' | xargs)
    [ "$a" = "2 failed start-limit-hit 1 0 active" ]
    code=$?
    row "連續結束兩次之後" "${a:-問不到}（第幾次之後不再啟動、狀態、原因；直接 start 的結束碼；reset-failed 之後 start 的結束碼、狀態）" $code

    # --- 一個真的 crash：拿掉 Step 15 補上的那支服務，主機開機失敗時，管主機狀態的程式會當掉 ---
    # 它的例外碰到 sdbusplus 的 noexcept 才結束，丟出來的那幾層已經收掉，不在 backtrace 裡（所以 crash-trace 的結束碼是 1），
    # 要從 stack 的殘留找。為什麼會丟，看 log
    before=xyz.openbmc_project.State.Host@0
    bmc "rm /usr/lib/systemd/system/phosphor-wait-power-off@.service && systemctl daemon-reload && obmcutil poweron" >&2 &&
        restarted $before
    code=$?
    trace
    a=$(sed -n 's/^例外往外傳的時候\(.*\)結束的.*/，\1結束/p' "$DIR/trace")
    b=$(bmc "journalctl -b -o cat -u $before" | sed -n 's/.*what():.*\(NoSuchUnit: .*\)/，\1/p' | tail -n 1)
    up=$(sed -n '/^stack 上/,/^$/s/^  \(host_state_manager.cpp:[0-9]*\)  .*executeTransition.*/\1/p' "$DIR/trace" | head -n 1)
    [ $code -eq 0 ] && grep -q '^程式：.*/phosphor-host-state-manager，.*和除錯資訊相同' "$DIR/trace" && grep -q '^原因：SIGABRT' "$DIR/trace" &&
        [ -n "$a" ] && [ -n "$up" ] && [[ $b = *phosphor-wait-power-off@0.service* ]]
    code=$?
    row "別人的程式當掉" "$(sed -n 's/^原因：//p' "$DIR/trace")${a:-，看不出怎麼結束的}；stack 的殘留裡，丟例外的是 ${up:-（找不到）}${b:-，log 沒有說原因}" $code
}

without_the_bug() {
    local a b pid code
    # --- 一模一樣的步驟 ---
    block
    code=$?
    pid=$(show $SERVICE MainPID)
    sleep 30 # BMC 的時鐘比較慢，它的 10 秒大約是這裡的 12 秒
    a=$(count)
    b=$(bmc cat $STATE/count)
    [ $code -eq 0 ] && [ -n "$pid" ] && [ "$(show $SERVICE MainPID)" = "$pid" ] && [ "$(show $SERVICE NRestarts)" = 0 ] &&
        [ "$a" = 0 ] && [[ $b = "0 "* ]]
    code=$?
    row "修好的，同樣的步驟" "三十秒後是同一個 process，Count 是 $a，次數檔是 ${b%% *}" $code

    # --- 沒有人呼叫 Reset 的話，它要自己補存。十秒後再試的那一次也讓它失敗，要再過二十秒才存得進去 ---
    bmc "mkdir $STATE/count.tmp && rm $STATE/count && systemctl reset-failed $SERVICE &&
        systemctl restart $SERVICE && sleep 15 && rmdir $STATE/count.tmp && ! test -e $STATE/count" >&2
    code=$?
    for _ in {1..20}; do
        b=$(bmc "cat $STATE/count 2> /dev/null")
        [ -z "$b" ] || break
        sleep 3
    done
    [ $code -eq 0 ] && [[ $b = "1 "* ]]
    code=$?
    row "再試一次也存不進去，之後又可以了" "自己補存，次數檔是 ${b%% *}" $code

    a=$(bmc 'coredumpctl list --no-legend --no-pager 2> /dev/null | wc -l; systemctl --failed --no-legend --no-pager | wc -l' | xargs)
    [ "$a" = "0 0" ]
    code=$?
    row "修好的，這次開機" "當掉過幾次、有幾個服務失敗：${a:-問不到}" $code
}

if [ "${1:-}" = -x ]; then # 內部用：BMC 已經開好了，由 boot-bmc.sh 帶著這個選項再叫一次自己
    line() { grep -nF "$1" "$DIR/source/src/counter.cpp" | cut -d: -f1; }
    case $2 in
        crash) with_the_bug ;;
        fixed) without_the_bug ;;
    esac
    exit 0
fi

[ $# -eq 2 ] || usage
QEMU=$1
export DEBUG=$2/learn-board-crash.debug.tar.zst
for tool in sshpass gdb-multiarch zstd git; do
    command -v $tool > /dev/null || { echo "找不到 $tool，要裝哪些套件見 $0 的開頭" >&2; exit 2; }
done
for file in "$2"/learn-board.static.mtd "$2"/learn-board-crash.static.mtd "$DEBUG"; do
    [ -r "$file" ] || { echo "找不到 $file，怎麼編見 $0 的開頭" >&2; exit 2; }
done
DIR=$(mktemp -d) || exit 2
export DIR
trap 'rm -rf "$DIR"' EXIT
trap 'exit 129' HUP
trap 'exit 130' INT
trap 'exit 143' TERM
: > "$DIR/table"
# 有 bug 的那一份原始碼，用來找答案在第幾行
if ! { cp -r "$HERE/../boot-counter" "$DIR/source" && (cd "$DIR/source" && git apply "$HERE/../image/learn-board-crash.patch"); }; then
    echo "image/learn-board-crash.patch 套不上去" >&2
    exit 2
fi

for part in "learn-board-crash crash 有" "learn-board fixed 沒有"; do
    read -r image checks bug <<< "$part"
    echo "=== $image" >&2
    "$HERE/boot-bmc.sh" -M ast2600-evb -q "$QEMU" "$2/$image.static.mtd" -- "$HERE/accept-step16.sh" -x "$checks" >&2
    code=$?
    [ $code -ne 2 ] || exit 2
    said="到了 Ready，也關得掉"
    [ $code -eq 0 ] || said="沒到 Ready，或 QEMU 關不掉"
    row "$bug bug 的 image" "$said" $code
done

echo "CPU: $(sed -n 's/^model name.*: //p' /proc/cpuinfo | head -n 1)"
echo "QEMU: $("$QEMU" --version 2> /dev/null | head -n 1)"
echo "SHA-256: 有 bug $(sha256sum < "$2/learn-board-crash.static.mtd" | cut -c1-12)，修好的 $(sha256sum < "$2/learn-board.static.mtd" | cut -c1-12)"
echo
echo "| 檢查 | 結果 | 符合 |"
echo "| --- | --- | --- |"
cat "$DIR/table"
! grep -q '❌' "$DIR/table"
