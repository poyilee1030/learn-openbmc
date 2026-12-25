#!/bin/bash
# 從原始碼編出 Romulus、evb-ast2600 或自己的 learn-board 的 image。openbmc 固定在 image/openbmc.commit 寫的那個 commit。
#
#   scripts/build-image.sh [-g] [-H | -L | -E | -D 名稱 | -B [-D 名稱]] 目錄
#
#   目錄   放原始碼、下載的檔案、快取和編好的 image，要很大（見 docs/baseline.md 的 Step 6）
#   -H     編 Hello World 版：用 devtool 把 image/hello.patch 套進 phosphor-state-manager，編完就收掉
#   -L     加上這個 repo 的 meta-learn，多了開機計數器。下次沒有 -L 時會把它拿掉
#   -E     換成 evb-ast2600，一樣加上 meta-learn，多了 Step 8 的感測器設定
#   -D 名稱   和 -E 一樣，但先用 devtool 把 image/evb-名稱.patch 套進 kernel 的 device tree，編完就收掉。
#          no-lm75 拿掉溫度感測器，tmp105 換掉它的型號，learn-lm75 交給自己寫的驅動。每次都要重編整個 kernel
#   -B     換成自己的 machine learn-board，在 meta-learn-board。device tree 是自己的，也用自己寫的驅動
#   -B -D 名稱   和 -B 一樣，但先套 image/learn-board-名稱.patch。lm75 換回 kernel 內建的驅動，no-lm75、tmp105 同上。
#          crash 改的不是 kernel，是把 Step 16 修好的 bug 放回開機計數器
#   -g     另外留一份除錯資訊，給 tools/crash-trace 用。執行檔和除錯資訊要是同一次編的，才對得上。可以和上面的一起用
#
# 編好的 image 是 目錄/romulus.static.mtd，-H 的是 romulus-hello.static.mtd，-L 的是 romulus-learn.static.mtd，
# -E 的是 evb-learn.static.mtd，-D 的是 evb-名稱.static.mtd，
# -B 的是 learn-board.static.mtd，再加 -D 是 learn-board-名稱.static.mtd。後面這兩個 machine 的 image 要簽章，第一次會產生一把私鑰放在 目錄/signing，不要給別人。
# 有 -g 的話，旁邊同名的 .debug.tar.zst 是除錯資訊，裡面也有 image 的全部檔案。
# 旁邊同名的 .txt 是時間、磁碟和核心數，和印在 stdout 的一樣；.log 是 bitbake 說的全部的話。
# 第一次要好幾個小時，之後靠 目錄/sstate 的快取。中斷了就再執行一次，編好的部分不用重來。
#
# 不會改你電腦的設定。Ubuntu 24.04 預設擋住 bitbake，做法見 docs/step06.html。
#
# 結束碼：0 = 編好了，1 = 沒編成，2 = 用法或環境有問題，130、143 = 被 INT、TERM 中斷
set -u

NAME=romulus
MACHINE=romulus
usage() { sed -n '2,/^set/s/^# \{0,1\}//p' "$0" >&2; exit 2; }
bad_env() { echo "$*" >&2; exit 2; }

REPO=$(cd "$(dirname "$0")/.." && pwd) || exit 2
IMAGE_DIR=$REPO/image
# 要先改原始碼的，才有下面這三個：改哪個 recipe、套哪個 patch、收掉時多給 devtool 什麼選項
RECIPE=
PATCH=
RESET=()
BOARD=evb # -D 用哪塊板子的 patch
SYMBOLS=
while getopts gHLEBD: opt; do
    [ "$opt" != g ] || { SYMBOLS=1; continue; }
    # 這幾個選項只能選一個，只有 -B 後面可以再接 -D
    [ "$NAME" = romulus ] || [ "$NAME$opt" = learn-boardD ] || usage
    case $opt in
        H) NAME=romulus-hello RECIPE=phosphor-state-manager PATCH=hello.patch ;;
        L) NAME=romulus-learn ;;
        E) NAME=evb-learn MACHINE=evb-ast2600 ;;
        B) NAME=learn-board MACHINE=learn-board BOARD=learn-board ;;
        # -r：連原始碼一起刪。不加的話 devtool 會搬去 attic 留著，kernel 的一份有好幾 GB
        D) [ $BOARD != evb ] || MACHINE=evb-ast2600
            NAME=$BOARD-$OPTARG RECIPE=linux-aspeed PATCH=$BOARD-$OPTARG.patch RESET=(-r)
            [ "$OPTARG" != crash ] || RECIPE=boot-counter ;;
        *) usage ;;
    esac
done
shift $((OPTIND - 1))
[ $# -eq 1 ] || usage
if [ -n "$PATCH" ] && [ ! -r "$IMAGE_DIR/$PATCH" ]; then
    bad_env "沒有 ${PATCH%.patch} 這一種。-D 可以選的有：$(cd "$IMAGE_DIR" && printf '%s\n' "$BOARD"-*.patch | sed "s/^$BOARD-//; s/\.patch\$//" | xargs)"
fi
COMMIT=$(cat "$IMAGE_DIR/openbmc.commit") || exit 2
# bitbake 的設定檔要絕對路徑
mkdir -p "$1" || bad_env "建不出目錄：$1"
WORK=$(cd "$1" && pwd) || exit 2
SOURCE=$WORK/openbmc
LOG=$WORK/$NAME.log
command -v git > /dev/null || bad_env "找不到 git，要裝哪些套件見 docs/step06.html"

# --- 原始碼 ---
if [ ! -e "$SOURCE" ]; then
    echo "下載 openbmc" >&2
    # 要完整的 clone，不能加 --depth：image 的版本號由 git describe 算，要有 tag 和中間的歷史。
    # 先放在別的名稱，好了才改名，下載到一半的才不會被當成已經有了
    rm -rf "$SOURCE.part"
    if ! { git clone -q --no-checkout "${OPENBMC_URL:-https://github.com/openbmc/openbmc.git}" "$SOURCE.part" &&
        git -C "$SOURCE.part" checkout -q --detach "$COMMIT" && mv "$SOURCE.part" "$SOURCE"; }; then
        rm -rf "$SOURCE.part"
        bad_env "openbmc 下載失敗"
    fi
fi
[ "$(git -C "$SOURCE" rev-parse HEAD)" = "$COMMIT" ] ||
    bad_env "$SOURCE 不在 ${COMMIT:0:10}。要編它的話，先執行 git -C $SOURCE checkout $COMMIT"
# learn-board 的範本裡，自己的 layer 寫的是 openbmc 底下的 meta-learn-openbmc，和 openbmc 其他的 layer 一樣。
# 這裡不用再 clone 一份，放一個連結指到這個 repo。每次重放，搬過 repo 也沒關係
LINK=$SOURCE/meta-learn-openbmc
if [ $MACHINE = learn-board ]; then
    if [ -e "$LINK" ] && [ ! -L "$LINK" ]; then
        bad_env "$LINK 已經在了，不是這支腳本放的。要用這支腳本編的話，先把它搬走"
    fi
    ln -sfn "$REPO" "$LINK" || bad_env "放不了連結：$LINK"
    # 告訴 git 不用管它，不然下面會當成有改過的檔案
    grep -qx /meta-learn-openbmc "$SOURCE/.git/info/exclude" 2> /dev/null ||
        { mkdir -p "$SOURCE/.git/info" && echo /meta-learn-openbmc >> "$SOURCE/.git/info/exclude"; } || exit 2
fi
# 有改過的檔案時，編出來的就不是那個 commit 了
[ -z "$(git -C "$SOURCE" status --porcelain)" ] || bad_env "$SOURCE 裡有改過的檔案，用 git status 看是哪些"
BUILD=$SOURCE/build/$MACHINE
for append in "$BUILD"/workspace/appends/*.bbappend; do
    [ ! -e "$append" ] || bad_env "還有用 devtool 改到一半的：$(basename "$append" .bbappend)。先收掉：devtool reset"
done
# 有原始碼、沒有 bbappend：可能是你自己留的，不能刪。devtool modify 看到它也不肯做
[ -z "$RECIPE" ] || [ ! -e "$BUILD/workspace/sources/$RECIPE" ] ||
    bad_env "$BUILD/workspace/sources/$RECIPE 已經在了。裡面沒有要留的東西的話，刪掉它再跑一次"

# --- 編譯環境 ---
# setup 會讀沒設定的變數，set -u 之下會直接結束
set +u
cd "$SOURCE" || exit 2
if [ $MACHINE = learn-board ]; then
    # setup 找 machine 時不跟著連結走，所以直接做它最後那一步：說範本在哪裡，請 oe-init-build-env 準備好編譯目錄
    mkdir -p build/$MACHINE || exit 2
    # shellcheck source=/dev/null
    TEMPLATECONF=meta-learn-openbmc/meta-learn-board/conf/templates/default . ./oe-init-build-env build/$MACHINE > /dev/null ||
        bad_env "準備不了 $MACHINE 的編譯目錄"
    # 範本只在第一次抄過來。之後改了範本，編得過，用的卻是舊的
    while read -r layer; do
        grep -q "/$layer " conf/bblayers.conf ||
            bad_env "範本裡有 $layer，$BUILD/conf/bblayers.conf 沒有。你沒有改過它的話，刪掉再跑一次，會照範本重做"
    done < <(sed -n 's|^ *##OEROOT##/\([^ ]*\) .*|\1|p' "$REPO/meta-learn-board/conf/templates/default/bblayers.conf.sample")
else
    # shellcheck source=/dev/null
    . ./setup $MACHINE > /dev/null || bad_env "setup $MACHINE 失敗"
fi
set -u
# auto.conf 是 bitbake 留給腳本寫的設定檔，你自己的 local.conf 不會被動到
cat > "$BUILD/conf/auto.conf" << END || exit 2
# 由 scripts/build-image.sh 產生，每次都會重寫
# 編完一個 recipe 就刪掉它的中間檔案，不然磁碟要多好幾倍
INHERIT += "rm_work"
DL_DIR = "$WORK/downloads"
SSTATE_DIR = "$WORK/sstate"
# 記錄「內容相同、可以沿用」的資料庫，要和快取放在一起，搬到別台時才有用
BB_HASHSERVE_DB_DIR = "$WORK/sstate"
END
if [ $MACHINE != romulus ]; then
    # openbmc 附的私鑰是公開的，這兩個 machine 不准用它簽 image，要有自己的。
    # 檔名帶著公鑰的 SHA-256：bitbake 只看檔名，不看內容。名稱固定的話，換了一把私鑰，它會沿用快取裡舊的公鑰
    KEY=$(find "$WORK/signing" -name 'evb-lab-*.pem' 2> /dev/null | sort | head -n 1)
    if [ -z "$KEY" ]; then
        # 目錄 700、檔案 600。先放在別的名稱，產生到一半的才不會被當成好的
        if ! { (umask 077 && mkdir -p "$WORK/signing" && openssl genrsa -out "$WORK/signing/new" 2048 2> /dev/null) &&
            openssl pkey -in "$WORK/signing/new" -pubout -out "$WORK/signing/public"; }; then
            bad_env "產生不出簽章用的私鑰，Ubuntu 用 sudo apt install openssl"
        fi
        KEY=$WORK/signing/evb-lab-$(sha256sum < "$WORK/signing/public" | cut -c1-12).pem
        rm "$WORK/signing/public"
        mv "$WORK/signing/new" "$KEY" || exit 2
    fi
    echo "SIGNING_KEY = \"$KEY\"" >> "$BUILD/conf/auto.conf" || exit 2
fi
if [ $MACHINE = evb-ast2600 ]; then
    # 換掉預設的 phosphor-hwmon 和 phosphor-inventory-manager，那兩個不看 entity-manager 的 JSON。
    # learn-board 的寫在自己的 machine 設定裡
    cat >> "$BUILD/conf/auto.conf" << END || exit 2
VIRTUAL-RUNTIME_obmc-sensors-hwmon = "dbus-sensors"
VIRTUAL-RUNTIME_obmc-inventory-manager = "entity-manager"
END
fi
if [ -n "$SYMBOLS" ]; then
    # 執行檔裡的除錯資訊平常會拆出來，不放進 image。第一行請 bitbake 把它們另外收成一份，
    # 最後一行把 image 的內容也放進去，gdb 只要指到一個目錄
    cat >> "$BUILD/conf/auto.conf" << END || exit 2
IMAGE_GEN_DEBUGFS = "1"
IMAGE_FSTYPES_DEBUGFS = "tar.zst"
IMAGE_CLASSES += "image-combined-dbg"
END
fi
# 有哪些 layer 寫在 bblayers.conf，一行一個。每次都先拿掉 meta-learn 再決定要不要加，
# 所以不會重複，搬過 repo 也不會留下舊的位置。效果和 bitbake-layers add-layer、remove-layer 一樣，
# 那兩個每次都要先啟動 bitbake。learn-board 的範本裡本來就有，不用動
if [ $MACHINE != learn-board ]; then
    sed -i '\,^[^#]*/meta-learn/\?\([ "]\|$\),d' conf/bblayers.conf || exit 2
    [[ $NAME != *-learn && $MACHINE != evb-ast2600 ]] || echo "BBLAYERS += \"$REPO/meta-learn\"" >> conf/bblayers.conf || exit 2
fi

# --- 跑一個指令，邊跑邊記磁碟 ---
JOB= # 空的是沒有在跑，starting 是正要開始，不然是它的 pid
STOP=0
stop() { # stop <結束碼>：請正在跑的停下來。bitbake 收到 INT 會先等手上的做完，再按一次才會馬上停
    STOP=$1
    case $JOB in
        "") exit "$STOP" ;;
        starting) ;; # 還不知道 pid，run 拿到之後會再叫一次
        *) kill -INT -- "-$JOB" 2> /dev/null ;;
    esac
}
trap 'stop 130' INT
trap 'stop 143' TERM
MODIFIED=
cleanup() {
    [ -n "$MODIFIED" ] || return
    devtool reset "${RESET[@]}" "$RECIPE" >> "$LOG" 2>&1
    # devtool modify 先放好原始碼，最後才寫 bbappend。停在中間的話，reset 不認得它，要自己收。
    # 開始之前確定過沒有這個目錄，所以是這一次放的
    compgen -G "$BUILD/workspace/appends/${RECIPE}_*.bbappend" > /dev/null || rm -rf "$BUILD/workspace/sources/${RECIPE:?}"
}
trap cleanup EXIT

used_mb() { df -BM --output=used "$WORK" | tail -n 1 | tr -dc 0-9; }
BEFORE=$(used_mb)
PEAK=$BEFORE
run() { # run <指令...>：輸出放進 LOG，每分鐘說一次做到哪裡
    local tick said=$SECONDS now code who
    # setsid 讓它自成一組，Ctrl+C 不會直接打到，由上面的 stop 送一次就好
    # env --default-signal：背景的指令預設不理 INT，要改回來
    JOB=starting
    setsid env --default-signal=INT,QUIT "$@" >> "$LOG" 2>&1 < /dev/null &
    JOB=$!
    [ "$STOP" -eq 0 ] || stop "$STOP"
    while true; do
        sleep 2 &
        tick=$!
        who=
        wait -n -p who "$JOB" "$tick"
        code=$?
        kill $tick 2> /dev/null # 不是它叫醒的話，它還在睡
        # 被訊號叫醒時，wait 會把 who 整個拿掉，所以要給預設值
        if [ "${who:-}" = "$JOB" ]; then break; fi
        now=$(used_mb)
        [ "$now" -le "$PEAK" ] || PEAK=$now
        if [ $((SECONDS - said)) -ge 60 ]; then
            said=$SECONDS
            echo "$(date +%T) 磁碟多用了 $(((PEAK - BEFORE) / 1024)) GB，$(grep -oE 'Running (setscene )?task [0-9]+ of [0-9]+' "$LOG" | tail -n 1)" >&2
        fi
    done
    JOB=
    [ "$STOP" -eq 0 ] || exit "$STOP"
    return $code
}

give_up() {
    # devtool 也會先跑 bitbake，所以兩種失敗都要看
    if grep -q 'User namespaces are not usable by BitBake' "$LOG"; then
        bad_env "bitbake 要用 user namespace，被 Ubuntu 的 AppArmor 擋下來了。
這支腳本不會替你改設定。docs/step06.html 有四種做法：在 GitHub 上編、只放行 bitbake、放在 Docker 裡、整台電腦關掉限制"
    fi
    grep -E '^ERROR' "$LOG" | head -n 10 >&2
    echo "$1。全部的紀錄在 $LOG" >&2
    exit 1
}

# 舊的不能留著，不然沒編成時會被當成新的。除錯資訊也是，它只認得同一次編的執行檔
rm -f "$WORK/$NAME.static.mtd" "$WORK/$NAME.txt" "$WORK/$NAME.debug.tar.zst"
: > "$LOG"
START=$SECONDS

if [ -n "$RECIPE" ]; then
    MODIFIED=1
    # -O：照現在這塊板子的設定，把 patch 全部套好。沒有的話，寫了 :learn-board 的 patch 會放在另一個分支，
    # 拿到的原始碼裡沒有自己的 device tree
    run devtool modify -O "$RECIPE" || give_up "devtool modify 失敗"
    git -C "workspace/sources/$RECIPE" apply "$IMAGE_DIR/$PATCH" 2>> "$LOG" || give_up "$PATCH 套不上去"
fi

OUTPUT=$BUILD/tmp/deploy/images/$MACHINE/obmc-phosphor-image-$MACHINE.static.mtd
# 這裡不能先刪掉 OUTPUT。材料沒變時 bitbake 什麼都不做，不會發現檔案不見了，也就不會補回來
run bitbake obmc-phosphor-image || give_up "bitbake 失敗"
[ -s "$OUTPUT" ] || give_up "bitbake 說成功，卻找不到 $OUTPUT"
# 先放在別的名稱，複製到一半被中斷時才不會留下壞的。除錯資訊先放好，就不會只有 image
if [ -n "$SYMBOLS" ]; then
    # -L：它是連結，要複製的是它指到的檔案
    if ! { cp -L "${OUTPUT%.static.mtd}-dbg.tar.zst" "$WORK/$NAME.debug.part" && mv "$WORK/$NAME.debug.part" "$WORK/$NAME.debug.tar.zst"; }; then
        rm -f "$WORK/$NAME.debug.part"
        give_up "沒有編出除錯資訊，或複製失敗"
    fi
fi
if ! { cp "$OUTPUT" "$WORK/$NAME.part" && mv "$WORK/$NAME.part" "$WORK/$NAME.static.mtd"; }; then
    bad_env "複製 image 失敗"
fi

{
    echo "commit: $COMMIT"
    echo "版本: $(git -C "$SOURCE" describe --dirty)"
    echo "CPU: $(sed -n 's/^model name.*: //p' /proc/cpuinfo | head -n 1)，$(nproc) 核心"
    echo "時間: $(((SECONDS - START) / 60)) 分鐘"
    echo "磁碟: 最多比開始前多用了 $(((PEAK - BEFORE) / 1024)) GB"
    sed -n 's/.*Sstate summary: Wanted \([0-9]*\) Local \([0-9]*\) .*/沿用的快取: \2 項，總共需要 \1 項/p' "$LOG" | tail -n 1
    echo "image: $WORK/$NAME.static.mtd"
    echo "SHA-256: $(sha256sum < "$WORK/$NAME.static.mtd" | cut -d' ' -f1)"
    [ -z "$SYMBOLS" ] || echo "除錯資訊: $WORK/$NAME.debug.tar.zst，$(du -m "$WORK/$NAME.debug.tar.zst" | cut -f1) MB"
} | tee "$WORK/$NAME.txt"
