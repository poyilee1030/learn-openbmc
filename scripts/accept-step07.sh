#!/bin/bash
# Step 7 的驗收：image 裡的開機計數器會不會自己啟動、重開機記不記得、當掉和斷電時對不對，
# 再和沒有它的 image 比內容、大小和開機時間。約五十分鐘。結果是 Markdown 表格，印在 stdout。
#
#   scripts/accept-step07.sh [-n 次數] [-c 幾處] QEMU 沒有它的IMAGE 有它的IMAGE
#
#   scripts/accept-step07.sh -M MACHINE [-n 次數] [-c 幾處] QEMU IMAGE
#
#   -M MACHINE   換一塊板子，和 boot-bmc.sh 的相同。自己的 machine 一定有計數器，沒有「沒有它的」可以比，
#             所以只給一個 image，不比內容、大小和開機時間，其他的都一樣
#   -n 次數   比開機時間時，兩個各開機幾次，預設 3
#   -c 幾處   Reset 途中的斷電要試幾個位置，最少 2。預設每一筆寫入前後都試，約二十處，一處要開機一次
#
# 兩個 image 都用 scripts/build-image.sh 編，有它的加 -L。QEMU 要有 blklogwrites，Ubuntu 的和 Jenkins 的都有。
# 需要：sudo apt install qemu-system-arm sshpass ipmitool curl squashfs-tools
#
# 結束碼：0 = 全部符合，1 = 有任何一項不符合，2 = 用法或環境有問題，130 = 按了 Ctrl+C
set -u

# 容差來自 docs/baseline.md 的 Step 1，單位是秒，只在同一台機器上有意義
LOGIN_SLACK=2.5
READY_SLACK=15
SIZE_LIMIT=65536 # 服務最多讓唯讀的根目錄大多少 byte，見 docs/baseline.md 的 Step 7

SERVICE=boot-counter
NAME=io.github.poyilee1030.BootCounter
OBJECT=/io/github/poyilee1030/boot_counter
# 加了 layer 之後，應該剛好多這幾個檔案，照名稱排。第一個是 systemctl enable 建的連結，
# preset 是 systemd.bbclass 產生的，內容是「預設要啟用這支服務」
ADDED="/etc/systemd/system/multi-user.target.wants/$SERVICE.service
/usr/bin/$SERVICE
/usr/lib/systemd/system-preset/98-$SERVICE.preset
/usr/lib/systemd/system/$SERVICE.service
/usr/share/dbus-1/system.d/$NAME.conf
/usr/share/www/redfish/v1/JsonSchemas/poyilee1030_github_io_BootCounter.v1_0_0.json
/usr/share/www/redfish/v1/schema/poyilee1030_github_io_BootCounter_v1.xml"
# Step 11 起，layer 也改了 bmcweb：上面最後兩個是它的，它自己的執行檔也會不同。別人的檔案都不能動到
CHANGED=/usr/bin/bmcweb

usage() { sed -n '2,/^set/s/^# \{0,1\}//p' "$0" >&2; exit 2; }
HERE=$(cd "$(dirname "$0")" && pwd) || exit 2
REPLAY=$HERE/../tools/flash-replay

# ---------------------------------------------------------------------------
# 第二部分：BMC 已經開好了，由 boot-bmc.sh 帶著 -x 再叫一次自己。每一行輸出是「名稱: 值」
# ---------------------------------------------------------------------------
bmc() { # 選項的理由見 boot-bmc.sh
    timeout --foreground 60 sshpass -p 0penBmc ssh -F /dev/null -p 2222 -o StrictHostKeyChecking=no \
        -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR -o PubkeyAuthentication=no -o ConnectTimeout=10 \
        root@127.0.0.1 "$@" < /dev/null
}
count() { bmc busctl get-property $NAME $OBJECT $NAME Count | sed -n 's/^t //p'; }
unit() { bmc systemctl show $SERVICE -p "$1" --value; }
boot_id() { bmc cat /proc/sys/kernel/random/boot_id 2> /dev/null; }

try() { # try <次數> <指令...>：一直試到成功，每次隔一秒
    local i
    for ((i = 0; i < $1; i++)); do
        "${@:2}" && return 0
        sleep 1
    done
    return 1
}
# 下面兩個由 try 呼叫
# shellcheck disable=SC2317
rebooted() { # rebooted <舊的開機編號>：編號換了，而且到了 Ready
    local id
    id=$(boot_id)
    [ -n "$id" ] && [ "$id" != "$1" ] && bmc obmcutil state 2> /dev/null | grep -q 'BMCState\.Ready$'
}
# shellcheck disable=SC2317
restarted() { # restarted <舊的 PID>：換了一個 process，而且名稱已經登記好
    local pid
    pid=$(unit MainPID)
    [ -n "$pid" ] && [ "$pid" != 0 ] && [ "$pid" != "$1" ] && [ "$(unit ActiveState)" = active ]
}

in_the_bmc() {
    local id pid
    echo "count: $(count)"
    # systemd 從 kernel 啟動算起的時間，單位是微秒
    echo "started: $(unit ExecMainStartTimestampMonotonic) $(unit ActiveEnterTimestampMonotonic)"
    # 次數是 1 有三種可能：歸零之後的第一次、全新的 flash、檔案壞了從頭數。用這兩個分辨：
    # machine-id 在第一次開機時產生，存在 flash；檔案壞了會留下 count.corrupt
    echo "flash: $(bmc cat /etc/machine-id)"
    echo "files: $(bmc ls /var/lib/$SERVICE | paste -sd' ')"
    [ "$1" = session ] || return 0

    for _ in 1 2; do
        id=$(boot_id)
        bmc reboot > /dev/null 2>&1 # 連線會斷，結束碼沒有意義
        try 300 rebooted "$id" || { echo "重開機之後沒有到 Ready" >&2; return 1; }
        echo "count: $(count)"
    done

    pid=$(unit MainPID)
    bmc kill -9 "$pid"
    try 30 restarted "$pid" || { echo "kill -9 之後沒有再啟動：$(unit ActiveState)" >&2; return 1; }
    echo "killed: $(count) $(unit NRestarts)"

    echo "before: $("$REPLAY" "$WRITE_LOG")"
    bmc busctl call $NAME $OBJECT $NAME Reset || { echo "Reset 失敗" >&2; return 1; }
    # 斷電：QEMU 沒有機會收尾。寫進 flash 的已經在檔案裡，還在 BMC 記憶體裡的就不見了。
    # 沒砍到就要說。不然之後正常關機，資料好好地寫完，看起來也是「通過」
    kill -KILL "$(cat "$QEMU_PID")" || { echo "QEMU 沒有砍到" >&2; return 1; }
    echo "after: $("$REPLAY" "$WRITE_LOG")"
}
if [ "${1:-}" = -x ]; then
    in_the_bmc "$2"
    exit
fi

# ---------------------------------------------------------------------------
# 第一部分
# ---------------------------------------------------------------------------
RUNS=3
CUTS=999
MACHINE=romulus-bmc
while getopts M:n:c: opt; do
    case $opt in
        M) MACHINE=$OPTARG ;;
        n) RUNS=$OPTARG ;;
        c) CUTS=$OPTARG ;;
        *) usage ;;
    esac
done
shift $((OPTIND - 1))
PLAIN=
if [ "$MACHINE" = romulus-bmc ]; then
    [ $# -eq 3 ] || usage
    PLAIN=$2
    LEARN=$3
else
    [[ $# -eq 2 && -n $MACHINE ]] || usage
    LEARN=$2
fi
[[ $RUNS =~ ^[1-9][0-9]*$ && $CUTS =~ ^[1-9][0-9]*$ && $CUTS -ge 2 ]] || usage
QEMU=$1
export BMC_MACHINE=$MACHINE # boot-bmc.sh 會看它，後面 Step 3 和 4 的驗收也就跟著換
# 後面幾步的驗收才用到的也先看，不然要等前面都跑完才知道少了什麼
for tool in sshpass ipmitool curl; do
    command -v $tool > /dev/null || { echo "找不到 $tool，要裝哪些套件見 $0 的開頭" >&2; exit 2; }
done
for image in ${PLAIN:+"$PLAIN"} "$LEARN"; do
    [ -f "$image" ] || { echo "找不到 image：$image" >&2; exit 2; }
done
[ -z "$PLAIN" ] || [ ! "$PLAIN" -ef "$LEARN" ] || { echo "兩個 image 是同一個檔案" >&2; exit 2; }

DIR=$(mktemp -d) || exit 2
trap 'rm -rf "$DIR"' EXIT
trap 'exit 129' HUP
trap 'exit 130' INT
trap 'exit 143' TERM
FAILED=0
TABLE=
# 要傳 $? 的時候先存進變數：同一行前面有 $(...) 的話，$? 會變成那個指令的結束碼
row() { # row <檢查> <結果> <符不符合，0 是符合>
    local mark=✅
    [ "$3" -eq 0 ] || { mark=❌; FAILED=1; }
    TABLE+="| $1 | $2 | $mark |"$'\n'
    echo "$mark $1：$2" >&2
}

boot() { # boot <名稱> <boot-bmc.sh 的參數...>：開機，輸出接到 $DIR/名稱
    "$HERE/boot-bmc.sh" "${@:2}" > "$DIR/now"
    local code=$?
    cat "$DIR/now" >> "$DIR/$1"
    cat "$DIR/now" >&2
    [ $code -ne 2 ] || exit 2 # port 被佔住、少了工具，後面不用跑了
    return $code
}
# 不用 paste -sd'、'：它一次只拿一個 byte 當分隔，中文的符號會被拆成亂碼
join() { awk '{ printf "%s%s", (NR > 1 ? "、" : ""), $0 }'; }
said() { sed -n "s/^$2: //p" "$DIR/$1" | join; } # said <名稱> <欄位>
seconds() { sed -n "s/^$2: \([0-9.]*\) 秒/\1/p" "$DIR/$1" | sort -n; } # seconds <名稱> <欄位>：由快到慢
median() { seconds "$@" | awk '{ v[NR] = $1 } END { if (NR) print (v[int((NR + 1) / 2)] + v[int(NR / 2) + 1]) / 2 }'; }
list() { seconds "$@" | paste -sd' '; }
# within <欄位> <容差>：兩邊的中位數差多少。不比最慢的一次，因為同一個 image 偶爾就會慢十幾秒，
# 開三次碰到一次，不代表是這支服務害的。對照的數據在 docs/baseline.md 的 Step 7
within() {
    # shellcheck disable=SC2046
    set -- "$2" $(median plain "$1") $(median learn "$1")
    [ $# -eq 3 ] && awk -v slack="$1" -v a="$2" -v b="$3" 'BEGIN { d = a - b; exit !(d <= slack + 1e-6 && -d <= slack + 1e-6) }'
}

# 1. 內容先比，只要幾秒。少了工具或拿錯檔案，不用等開完機才知道
if [ -n "$PLAIN" ]; then
    "$HERE/../tools/image-diff" "$PLAIN" "$LEARN" | tee "$DIR/diff" >&2
    [ "${PIPESTATUS[0]}" -ne 2 ] || exit 2
    more=$(sed -n 's/^只在後者  \([^ ]*\).*/\1/p' "$DIR/diff" | LC_ALL=C sort)
    other=$(sed -n 's/^\(不同\|只在前者\)  \([^ ]*\).*/\2/p' "$DIR/diff" | paste -sd' ')
    [ "$more" = "$ADDED" ] && [ "$other" = "$CHANGED" ]
    ok=$?
    row "多了哪些檔案" "$(paste -sd' ' <<< "$more")；原本就有卻不同的：${other:-沒有}" $ok

    # squashfs 的開頭寫著自己用了多大。整個 image 永遠是 32 MiB，看不出來
    used() { od -An -t u8 -j $((4864 * 1024 + 40)) -N 8 "$1" | tr -d ' '; }
    grown=$(($(used "$LEARN") - $(used "$PLAIN")))
    [ $grown -ge 0 ] && [ $grown -le $SIZE_LIMIT ]
    ok=$?
    row "image 大了多少" "根目錄從 $(used "$PLAIN") 變成 $(used "$LEARN") byte，多 $grown" $ok
fi

# 2. 輪流開機：機器忽快忽慢時，兩邊會一起受影響
plain=0
learn=0
for ((i = 1; i <= RUNS; i++)); do
    [ -z "$PLAIN" ] || { boot plain -q "$QEMU" "$PLAIN" -- true && plain=$((plain + 1)); }
    boot learn -q "$QEMU" "$LEARN" -- "$HERE/accept-step07.sh" -x look && learn=$((learn + 1))
done
if [ -n "$PLAIN" ]; then
    [ "$plain" -eq "$RUNS" ] && [ "$learn" -eq "$RUNS" ] && within login $LOGIN_SLACK && within Ready $READY_SLACK
    ok=$?
    row "開機時間" "登入提示：沒有它 $(list plain login)，有它 $(list learn login)；Ready：沒有它 $(list plain Ready)，有它 $(list learn Ready)" $ok
else
    [ "$learn" -eq "$RUNS" ]
    ok=$?
    row "每次都開得起來" "$RUNS 次裡有 $learn 次；登入提示 $(list learn login)，Ready $(list learn Ready)" $ok
fi
own=$(sed -n 's/^started: //p' "$DIR/learn" | awk 'NF == 2 { printf "第 %.1f 秒啟動，%.2f 秒後登記好名稱\n", $1 / 1e6, ($2 - $1) / 1e6 }')
[ "$(grep -c . <<< "$own")" -eq "$RUNS" ]
ok=$?
row "它自己花的時間" "$(join <<< "$own")" $ok
[ "$(grep -c '^count: 1$' "$DIR/learn")" -eq "$RUNS" ]
ok=$?
row "第一次開機" "Count 是 $(said learn count)" $ok

# 3. 同一塊 flash：重開機兩次、kill -9、Reset 之後馬上斷電
# 用一層 wrapper 把 -drive 換掉，請 QEMU 把每一筆寫進 flash 的都另外記下來
export REAL_QEMU=$QEMU FLASH=$DIR/flash.mtd WRITE_LOG=$DIR/writes QEMU_PID=$DIR/pid
cat > "$DIR/qemu" << 'END' || exit 2
#!/bin/bash
args=()
for arg in "$@"; do
    [ "$arg" != "file=$FLASH,format=raw,if=mtd" ] ||
        arg="if=mtd,driver=blklogwrites,file.driver=file,file.filename=$FLASH,log.driver=file,log.filename=$WRITE_LOG,log-super-update-interval=1"
    args+=("$arg")
done
echo $$ > "$QEMU_PID" # exec 之後還是同一個 PID
exec "$REAL_QEMU" "${args[@]}"
END
chmod +x "$DIR/qemu" || exit 2
cp "$LEARN" "$FLASH" || exit 2
: > "$WRITE_LOG"
boot session -k -q "$DIR/qemu" "$FLASH" -- "$HERE/accept-step07.sh" -x session
[ "$(said session count)" = 1、2、3 ]
ok=$?
row "重開機兩次" "Count 是 $(said session count)" $ok
[ "$(said session killed)" = "3 1" ]
ok=$?
row "kill -9 之後" "Count 和 systemd 重新啟動它的次數：$(said session killed)" $ok

before=$(said session before)
after=$(said session after)
# 一筆都沒寫就說成功了，也算沒有做到
if [ "${after:-0}" -gt "${before:-0}" ]; then
    # Reset 說成功了，就要已經在 flash 裡：從 0 開始，這次開機是 1
    boot again -k -q "$QEMU" "$FLASH" -- "$HERE/accept-step07.sh" -x look
    [ "$(said again count)" = 1 ] && [ "$(said again flash)" = "$(said session flash)" ] && ! grep -q '^files:.*corrupt' "$DIR/again"
    ok=$?
    row "Reset 之後馬上斷電" "再開機，Count 是 $(said again count)" $ok

    # 4. 把 flash 還原成寫到第幾筆時的樣子，各開一次機。舊的是 3，再開機是 4；新的是 0，再開機是 1
    writes=$((after - before))
    [ "$CUTS" -le $((writes + 1)) ] || CUTS=$((writes + 1))
    for ((i = 0; i < CUTS; i++)); do
        "$REPLAY" "$WRITE_LOG" "$LEARN" $((before + i * writes / (CUTS - 1))) "$DIR/cut.mtd" || exit 2
        boot cut -q "$QEMU" "$DIR/cut.mtd" -- "$HERE/accept-step07.sh" -x look
    done
    [[ $(said cut count) =~ ^(4、)+1(、1)*$ ]] && [ "$(grep -c '^count: ' "$DIR/cut")" -eq "$CUTS" ] &&
        [ "$(sed -n 's/^flash: //p' "$DIR/cut" | sort -u)" = "$(said session flash)" ] && ! grep -q '^files:.*corrupt' "$DIR/cut"
    ok=$?
    row "在 Reset 的每一筆寫入之間斷電" "寫了 $writes 筆，斷在 $CUTS 個位置再開機，Count 是 $(said cut count)" $ok
else
    row "Reset 之後馬上斷電" "沒有做到這裡" 1
fi

# 5. 前幾步的驗收，一個字都不改，只換 image
for step in 3 4; do
    "$HERE/accept-step0$step.sh" "$QEMU" "$LEARN" > "$DIR/step"
    code=$?
    cat "$DIR/step" >&2
    [ $code -ne 2 ] || exit 2
    row "Step $step 的驗收" "$(grep -c '✅' "$DIR/step") 項符合，$(grep -c '❌' "$DIR/step") 項不符合" $code
done

echo "CPU: $(sed -n 's/^model name.*: //p' /proc/cpuinfo | head -n 1)"
grep -h '^QEMU: ' "$DIR/learn" | head -n 1
echo "SHA-256: ${PLAIN:+沒有它 $(sha256sum < "${PLAIN:-/dev/null}" | cut -c1-12)，}有它 $(sha256sum < "$LEARN" | cut -c1-12)"
echo
echo "| 檢查 | 結果 | 符合 |"
echo "| --- | --- | --- |"
printf %s "$TABLE"
exit $FAILED
