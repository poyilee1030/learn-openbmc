#!/bin/bash
# 用 bitbake 編一份給 BMC 用的 bmcweb，原始碼用你自己改的那一份，不用重編整個 image。
#
#   scripts/build-bmcweb.sh 目錄 REPO 輸出的檔案
#
#   目錄   build-image.sh 編過 Romulus 的那個目錄。編譯器和函式庫都用那裡編好的，所以約十分鐘就好
#   REPO   bmcweb 的 git repo，例如 ~/openbmc-lab/upstream/bmcweb。照現在的檔案編，還沒 commit 的也算
#
# 編好的執行檔可以給 scripts/compare-bmcweb.sh。只能放進同一種板子，Romulus 的 CPU 比 AST2600 舊。
# 不會改到目錄裡的設定檔，下次用 build-image.sh 編 image 時，還是用 openbmc 自己寫的那個版本。
#
# 結束碼：0 = 編好了，1 = 沒編成，2 = 用法或環境有問題
set -u

usage() { sed -n '2,/^set/s/^# \{0,1\}//p' "$0" >&2; exit 2; }
bad_env() { echo "$*" >&2; exit 2; }
if [ $# -ne 3 ] || [[ $1 == -* ]]; then usage; fi
WORK=$(cd "$1" 2> /dev/null && pwd) || bad_env "沒有這個目錄：$1"
REPO=$(cd "$2" 2> /dev/null && pwd) || bad_env "沒有這個目錄：$2"
[ -e "$REPO/redfish-core/lib/systems.hpp" ] || bad_env "$REPO 不像是 bmcweb 的 repo"
OUT=$(realpath -m "$3") || exit 2
[ -d "$WORK/openbmc/build/romulus/conf" ] || bad_env "$WORK 還沒有編過 Romulus，先執行 scripts/build-image.sh $WORK"
LOG=$WORK/bmcweb.log

# externalsrc 是 Yocto 自己的功能：不去下載，直接用這個目錄裡的原始碼。
# 寫在另外一個檔案，用 -R 這一次才讀，才不會留在設定裡，之後編的 image 悄悄用到改過的 bmcweb
cat > "$WORK/bmcweb.conf" << END || exit 2
INHERIT += "externalsrc"
EXTERNALSRC:pn-bmcweb = "$REPO"
END

cd "$WORK/openbmc" || exit 2
set +u # setup 會讀沒設定的變數
# shellcheck source=/dev/null
. ./setup romulus > /dev/null || bad_env "setup romulus 失敗"
set -u
# package 這一步會把除錯資訊拆出去，和放進 image 的那一支一樣大。沒有要它做後面的，所以中間的檔案還在
if ! bitbake -R "$WORK/bmcweb.conf" -c package bmcweb > "$LOG" 2>&1; then
    if grep -q 'User namespaces are not usable by BitBake' "$LOG"; then
        bad_env "bitbake 要用 user namespace，被 Ubuntu 的 AppArmor 擋下來了，做法見 docs/step06.html"
    fi
    grep -E '^ERROR|error:' "$LOG" | head -n 10 >&2
    echo "bitbake 失敗。全部的紀錄在 $LOG" >&2
    exit 1
fi
FOUND=$(find tmp/work/*/bmcweb -path '*/packages-split/bmcweb/usr/bin/bmcweb' 2> /dev/null)
[ "$(grep -c . <<< "$FOUND")" -eq 1 ] || { echo "bitbake 說成功，卻找不到編好的 bmcweb。紀錄在 $LOG" >&2; exit 1; }
mkdir -p "$(dirname "$OUT")" && cp "$FOUND" "$OUT" || exit 2
echo "bmcweb: $(git -C "$REPO" log -1 --format='%h %s' 2> /dev/null)"
echo "$OUT: $(stat -c %s "$OUT") byte，SHA-256 $(sha256sum < "$OUT" | cut -c1-12)"
