#!/bin/bash
# Step 5 的驗收：編譯 boot-counter/，跑單元測試，再放到一條臨時的 D-Bus 上，
# 用 busctl 從外面檢查：讀次數、歸零、假裝重開機、弄壞次數檔、存到一半砍掉它。
# 不會碰到你桌面正在用的 D-Bus。結果是 Markdown 表格，印在 stdout。
#
#   scripts/accept-step05.sh [編譯目錄]
#
# 給了編譯目錄就留著它，下次不用從頭編。沒給就用暫存目錄，結束時刪掉。
# 第一次會從 GitHub 下載 sdbusplus 和 stdexec。
#
# 需要：sudo apt install git g++ meson pkg-config libsystemd-dev libgtest-dev \
#           nlohmann-json3-dev python3-yaml python3-mako python3-inflection \
#           python3-jsonschema dbus strace
#
# 結束碼：0 = 全部符合，1 = 有任何一項不符合，2 = 用法或環境有問題，130 = 按了 Ctrl+C
set -u
export LC_ALL=C.UTF-8

usage() { sed -n '2,/^set/s/^# \{0,1\}//p' "$0" >&2; exit 2; }
HINT="需要的套件寫在 $0 的開頭"
SRC=$(cd "$(dirname "$0")/../boot-counter" && pwd) || exit 2

NAME=io.github.poyilee1030.BootCounter
OBJECT=/io/github/poyilee1030/boot_counter

# ---------------------------------------------------------------------------
# 第二部分：在臨時的 bus 上執行。下面的第一部分會用 dbus-run-session 叫起自己
# ---------------------------------------------------------------------------
row() { # row <名稱> <結果> <符不符合，0 是符合>
    local mark=✅
    [ "$3" -eq 0 ] || mark=❌
    echo "| $1 | $2 | $mark |" | tee -a "$DIR/table" >&2
}

bus() { busctl --user "$@"; }
count() { bus get-property $NAME $OBJECT $NAME Count 2>&1; } # 例如印出「t 3」
reset() { bus call $NAME $OBJECT $NAME Reset 2>&1; }
ready() { bus status $NAME > /dev/null 2>&1; }

SERVER=
start() { # start <次數檔> <開機編號>，等到 D-Bus 上看得到它
    echo "$2" > "$DIR/boot_id"
    "$BIN" "$1" "$DIR/boot_id" 2> "$DIR/stderr" &
    SERVER=$!
    local i
    for ((i = 0; i < 100; i++)); do
        ready && return 0
        kill -0 $SERVER 2> /dev/null || return 1
        sleep 0.1
    done
    return 1
}
stop() { # 用 kill -9，它沒有機會收尾，和突然當掉一樣
    [ -n "$SERVER" ] || return 0
    kill -9 "$SERVER" 2> /dev/null
    wait "$SERVER" 2> /dev/null
    SERVER=
    while ready; do sleep 0.05; done
}

on_the_bus() { # on_the_bus <列名稱前面加的字>
    local label=$1 work=$DIR/work a b c d code i

    rm -rf "$work"
    mkdir "$work"

    # --- 介面和 YAML 寫的一樣 ---
    if ! start "$work/count" boot-a; then
        # 每次都要等到逾時，後面的也不用試了
        cat "$DIR/stderr" >&2
        row "${label}D-Bus 上看得到的介面" "服務沒有出現在 D-Bus 上" 1
        stop
        return
    fi
    bus introspect $NAME $OBJECT $NAME | awk '{print $1, $2, $3, $NF}' > "$DIR/log" 2>&1
    grep -qx '.Reset method - -' "$DIR/log" &&
        grep -qx '.Count property t emits-change' "$DIR/log" &&
        grep -qx '.Cleared signal t -' "$DIR/log"
    code=$?
    [ $code -eq 0 ] || cat "$DIR/log" >&2
    row "${label}D-Bus 上看得到的介面" "Count、Reset、Cleared" $code

    # --- 加一的規則 ---
    a=$(count)
    stop
    start "$work/count" boot-a
    b=$(count)
    stop
    start "$work/count" boot-b
    c=$(count)
    stop
    start "$work/count" boot-c
    d=$(count)
    [ "$a,$b,$c,$d" = "t 1,t 1,t 2,t 3" ]
    row "${label}第一次啟動、kill -9 後重啟、重開機兩次" "Count 是 ${a#t }、${b#t }、${c#t }、${d#t }" $?

    # --- 只能讀 ---
    bus set-property $NAME $OBJECT $NAME Count t 99 > "$DIR/log" 2>&1
    code=$?
    [ $code -ne 0 ] && grep -q "'Count' is not writable" "$DIR/log" && [ "$(count)" = "t 3" ]
    row "${label}從外面改 Count" "被拒絕，還是 3" $?

    # --- Reset 和 signal ---
    # monitor 連上 bus 要一點時間，先一直 Ping 到它聽得見才開始
    # 這裡不用上面的 bus()：函式放到背景會多一層 shell，kill 只會關掉外面那一層
    busctl --user monitor --json=short $NAME > "$DIR/monitor" 2> /dev/null &
    local monitor=$!
    for ((i = 0; i < 100; i++)); do
        bus call $NAME $OBJECT org.freedesktop.DBus.Peer Ping
        grep -q '"Ping"' "$DIR/monitor" && break
        sleep 0.1
    done
    a=$(reset)
    code=$?
    b=$(count)
    for ((i = 0; i < 50; i++)); do
        grep -q '"member":"Cleared"' "$DIR/monitor" && break
        sleep 0.1
    done
    kill $monitor
    wait $monitor 2> /dev/null
    [ $code -eq 0 ] && [ "$b" = "t 0" ] && [ "$(cat "$work/count")" = "0 boot-c" ]
    row "${label}呼叫 Reset" "Count 變成 ${b#t }，次數檔也是" $?
    grep '"member":"Cleared"' "$DIR/monitor" | grep -qF '"type":"t","data":[3]'
    code=$?
    grep '"member":"PropertiesChanged"' "$DIR/monitor" | grep -qF '"Count":{"type":"t","data":0}' || code=1
    [ $code -eq 0 ] || cat "$DIR/monitor" >&2
    row "${label}monitor 看到的 signal" "Cleared 帶著歸零前的 3，PropertiesChanged 說 Count 是 0" $code
    stop
    start "$work/count" boot-c
    a=$(count)
    stop
    start "$work/count" boot-d
    b=$(count)
    [ "$a,$b" = "t 0,t 1" ]
    row "${label}歸零之後重啟、再重開機" "Count 是 ${a#t }、${b#t }" $?

    # --- 無法寫入 ---
    # 在暫存檔的位置放一個目錄。用 root 跑的時候，拿掉權限擋不住寫入
    mkdir "$work/count.tmp"
    a=$(reset)
    code=$?
    b=$(count)
    [ $code -ne 0 ] && [[ $a == *"could not be saved"* ]] && [ "$b" = "t 1" ]
    row "${label}無法寫入時呼叫 Reset" "回報錯誤，Count 還是 ${b#t }，服務還在" $?
    stop
    start "$work/count" boot-e
    a=$(count)
    [ "$a" = "t 2" ] && [ "$(cat "$work/count")" = "1 boot-d" ] && grep -q '次數沒有存成' "$DIR/stderr"
    row "${label}無法寫入時重開機" "Count 是 ${a#t }，stderr 有說沒存成" $?
    stop
    rmdir "$work/count.tmp"

    # --- 內容損壞 ---
    printf '12 boo' > "$work/count"
    start "$work/count" boot-f
    a=$(count)
    [ "$a" = "t 1" ] && [ "$(cat "$work/count.corrupt")" = "12 boo" ] && [ "$(cat "$work/count")" = "1 boot-f" ]
    row "${label}次數檔內容損壞" "從 ${a#t } 開始，壞掉的檔案留在 count.corrupt" $?
    stop

    # --- 讀不到 ---
    mkdir "$work/dir"
    # 應該馬上結束。它要是跑起來了，timeout 會停掉它，結束碼是 124。
    # --foreground 讓它留在同一個 process group，按 Ctrl+C 時才會一起關掉
    timeout --foreground 10 "$BIN" "$work/dir" 2> "$DIR/stderr"
    code=$?
    [ $code -eq 1 ] && grep -qF "$work/dir" "$DIR/stderr" && ! ready
    row "${label}次數檔讀不到" "不啟動，結束碼 $code" $?
}

killed_while_saving() { # 在存檔的每一步各砍一次，次數檔都要是完整的，不是舊的就是新的
    local work=$DIR/cut step code=0 seen=""
    mkdir "$work"
    # strace 可以指定在哪一個系統呼叫送 SIGKILL，比隨機的時間點可靠：
    # 直接改寫檔案的話，檔案是空的時間只有幾微秒，隨機砍很難碰到。
    # openat 的前兩次是讀舊的次數檔和打開目錄，第三次才是建立暫存檔
    for step in openat:when=3 write:when=1 fsync:when=1 rename:when=1 fsync:when=2; do
        printf '7 boot-a\n' > "$work/count"
        echo boot-b > "$DIR/boot_id"
        timeout --foreground 10 strace -I 1 --kill-on-exit -o /dev/null -P "$work/count" -P "$work/count.tmp" -P "$work" \
            -e trace=openat,write,fsync,rename -e "inject=${step%%:*}:signal=KILL:${step#*:}" \
            "$BIN" "$work/count" "$DIR/boot_id" 2> /dev/null
        # 137 是被 SIGKILL 結束。那一步沒有發生的話，它會一直跑到 timeout，是 124。
        # 用了 -o 的 strace 預設不理 timeout 送的 SIGTERM，-I 1 讓它理。
        # 它自己結束時，服務會留下來繼續跑，--kill-on-exit 讓服務跟著結束
        [ $? -eq 137 ] || code=1
        seen+="$(cut -d' ' -f1 "$work/count" | paste -sd,) "
        case $(cat "$work/count"; echo end) in
            $'7 boot-a\nend' | $'8 boot-b\nend') ;;
            *) code=1 ;;
        esac
        start "$work/count" boot-b
        [ "$(count)" = "t 8" ] || code=1
        stop
    done
    row "在存檔的五個步驟各砍一次" "次數檔裡是 ${seen% }，再啟動都是 8" $code
}

failed_fsync() { # 讓 Reset 途中的 fsync 失敗。回報的結果要和次數檔裡的相同
    local work=$DIR/fsync i a b code=0 result=""
    mkdir "$work"
    echo boot-a > "$DIR/boot_id"
    # 啟動時存一次檔，用掉兩次 fsync。Reset 的第三次是暫存檔，第四次是目錄
    for i in 3 4; do
        rm -f "$work/count"
        strace --kill-on-exit -o /dev/null -e trace=fsync -e inject=fsync:error=EIO:when=$i \
            "$BIN" "$work/count" "$DIR/boot_id" 2> "$DIR/stderr" &
        SERVER=$!
        for ((a = 0; a < 100; a++)); do ready && break; sleep 0.1; done
        reset > /dev/null
        b=$?
        a=$(count)
        [ "$(cut -d' ' -f1 "$work/count")" = "${a#t }" ] || code=1
        case $i in
            3) [ "$b,$a" = "1,t 1" ] || code=1 ;;
            4) [ "$b,$a" = "0,t 0" ] || code=1
               grep -q '斷電後可能變回舊的' "$DIR/stderr" || code=1 ;;
        esac
        result+="${a#t } "
        stop
    done
    [ $code -eq 0 ] || cat "$DIR/stderr" >&2
    row "Reset 途中 fsync 失敗，暫存檔和目錄各一次" "Count 是 ${result% }，都和次數檔相同" $code
}

save_order() { # 用 strace 看真正發生的順序：寫暫存檔、fsync、改名、fsync 目錄
    local work=$DIR/order order code i
    mkdir "$work"
    echo boot-a > "$DIR/boot_id"
    strace --kill-on-exit -y -e trace=write,fsync,rename,renameat,renameat2 -o "$DIR/strace" \
        "$BIN" "$work/count" "$DIR/boot_id" 2> /dev/null &
    SERVER=$!
    for ((i = 0; i < 100; i++)); do ready && break; sleep 0.1; done
    stop
    order=$(sed -n \
        -e "s|^write([0-9]*<$work/count.tmp>.*|write|p" \
        -e "s|^fsync([0-9]*<$work/count.tmp>) *= 0|fsync|p" \
        -e "s|^rename.*\"$work/count.tmp\".*\"$work/count\".* = 0|rename|p" \
        -e "s|^fsync([0-9]*<$work>) *= 0|fsync目錄|p" "$DIR/strace" | paste -sd' ')
    [ "$order" = "write fsync rename fsync目錄" ]
    code=$?
    [ $code -eq 0 ] || cat "$DIR/strace" >&2
    row "存檔的順序" "${order:-沒有看到}" $code
}

saved_later() { # 沒存成的，十秒後會再試一次。要真的等，所以兩種情況同時開始
    local one=$DIR/later work=$DIR/cancelled first a code i
    mkdir -p "$one/count.tmp" "$work/count.tmp"
    # 一支什麼都不做，等它自己補存。後來的那支會把 D-Bus 上的名稱搶過去，不過這裡只看它的次數檔
    start "$one/count" boot-a
    first=$SERVER
    # 另一支在等的時候呼叫 Reset，而且存成了。約好的時間到了，不能當掉，也不能把舊的次數寫回去（Step 16）
    echo boot-b > "$DIR/boot_id"
    "$BIN" "$work/count" "$DIR/boot_id" 2> "$DIR/stderr2" & # 第一支還在寫 stderr
    SERVER=$!
    for ((i = 0; i < 100; i++)); do [ "$(bus status $NAME 2> /dev/null | sed -n 's/^PID=//p')" = $SERVER ] && break; sleep 0.1; done
    rmdir "$one/count.tmp" "$work/count.tmp"
    reset > /dev/null
    code=$?
    for ((i = 0; i < 130; i++)); do
        kill -0 $SERVER 2> /dev/null || break
        sleep 0.1
    done
    a=$(cat "$one/count" 2>&1)
    [ "$a" = "1 boot-a" ]
    row "無法寫入，之後又可以了" "自己補存，次數檔是 ${a% *}" $?
    a=$(count)
    if ! kill -0 $SERVER 2> /dev/null; then
        cat "$DIR/stderr2" >&2
        row "等著再存的時候呼叫 Reset" "服務在第 $((i / 10)) 秒結束了" 1
    else
        [ $code -eq 0 ] && [ "$a" = "t 0" ] && [ "$(cat "$work/count")" = "0 boot-b" ]
        row "等著再存的時候呼叫 Reset" "十三秒後服務還在，Count 是 ${a#t }，次數檔也是" $?
    fi
    kill -9 "$first" 2> /dev/null
    wait "$first" 2> /dev/null
    stop
}

if [ "${1:-}" = --on-the-bus ]; then
    DIR=$2
    # 沒有這行，不是在桌面登入的環境會連到 system bus。
    # dbus-run-session 啟動時會清掉它，所以要在裡面設
    export DBUS_STARTER_BUS_TYPE=session
    trap stop EXIT
    BIN=$3/boot-counter
    on_the_bus ""
    save_order
    killed_while_saving
    failed_fsync
    BIN=$4/boot-counter
    on_the_bus "ASan 和 UBSan："
    saved_later
    exit 0
fi

# ---------------------------------------------------------------------------
# 第一部分：編譯和單元測試
# ---------------------------------------------------------------------------
if [ $# -gt 1 ] || [[ ${1:-} == -* ]]; then usage; fi
for tool in git g++ meson pkg-config busctl dbus-run-session strace mktemp; do
    command -v $tool > /dev/null || { echo "找不到 $tool。$HINT" >&2; exit 2; }
done
DIR=$(mktemp -d) || exit 2
INNER= # 在臨時的 bus 上跑的那一半。它有自己的 process group，離開時整組關掉
# 由下面的 trap 呼叫
# shellcheck disable=SC2317
cleanup() {
    if [ -n "$INNER" ]; then
        kill -- "-$INNER" 2> /dev/null
        wait "$INNER" 2> /dev/null
    fi
    rm -rf "$DIR"
}
trap cleanup EXIT
trap 'exit 129' HUP
trap 'exit 130' INT
trap 'exit 143' TERM
BUILD=${1:-$DIR/build}
mkdir -p "$BUILD" || exit 2
BUILD=$(cd "$BUILD" && pwd)
: > "$DIR/table"

finish() {
    echo "| 檢查 | 結果 | 符合 |"
    echo "| --- | --- | --- |"
    cat "$DIR/table"
    ! grep -q '❌ |$' "$DIR/table"
    exit
}

build() { # build <子目錄> <meson setup 的選項...>，編譯的輸出印在 stderr
    local out=$BUILD/$1
    shift
    # 停在 setup 代表少了套件，或下載不到 sdbusplus。程式還沒編，不能說它不對
    if [ ! -f "$out/build.ninja" ]; then
        meson setup "$out" "$SRC" "$@" >&2 || { echo "meson setup 失敗。$HINT" >&2; exit 2; }
    fi
    meson compile -C "$out" >&2
}

unit_tests() { # unit_tests <列的名稱> <子目錄>
    local code passed
    # 測試自己會清掉暫存目錄，但當掉的話來不及，所以放在 $DIR 裡，一起清
    TMPDIR=$DIR "$BUILD/$2/boot-counter-test" > "$DIR/log" 2>&1 && "$BUILD/$2/event-loop-test" >> "$DIR/log" 2>&1
    code=$?
    passed=$(grep -c '^\[ *OK \]' "$DIR/log")
    [ $code -eq 0 ] && [ "$passed" -gt 0 ]
    code=$?
    [ $code -eq 0 ] || cat "$DIR/log" >&2
    row "$1" "過 $passed 條" $code
}

export UBSAN_OPTIONS=halt_on_error=1:print_stacktrace=1
if ! build plain --buildtype=debugoptimized || ! build sanitized --buildtype=debug -Db_sanitize=address,undefined; then
    row "-Wall -Wextra -Werror 編譯" "編不過" 1
    finish
fi
unit_tests "單元測試" plain
unit_tests "單元測試，開 ASan 和 UBSan" sanitized

# 放到背景再 wait，收到 Ctrl+C 才能馬上處理。setsid 讓它自己一組，
# 不然背景的程式不理 Ctrl+C，會留在那裡繼續跑
setsid dbus-run-session -- "$0" --on-the-bus "$DIR" "$BUILD/plain" "$BUILD/sanitized" &
INNER=$!
wait $INNER
code=$?
INNER=
[ $code -eq 0 ] || row "臨時的 D-Bus" "中途停下，結束碼 $code" 1
finish
