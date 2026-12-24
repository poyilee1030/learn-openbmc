#!/bin/bash
# 在這台電腦上編 bmcweb 的單元測試，加上 meta-learn 的 patch 之後執行。不用 bitbake，也不用開 BMC。
#
#   scripts/test-bmcweb.sh 目錄 [測試的名稱...]
#
#   目錄       放原始碼和編譯結果。留著的話，下次只編改過的
#   測試的名稱   預設是 boot_counter_test（這個 repo 加的）和 openbmc_managers_test（同一頁的另一個 Oem 欄位）
#
# bmcweb 的版本就是 image/openbmc.commit 那版 openbmc 用的。函式庫由 Meson 自動下載，也開 ASan 和 UBSan。
# 需要：sudo apt install git curl g++ meson cmake pkg-config libssl-dev libpam0g-dev libsystemd-dev zlib1g-dev \
#       python3-yaml python3-mako python3-inflection python3-jsonschema
#
# 結束碼：0 = 全過，1 = 編不過或有測試沒過，2 = 用法或環境有問題
set -u

usage() { sed -n '2,/^set/s/^# \{0,1\}//p' "$0" >&2; exit 2; }
bad_env() { echo "$*" >&2; exit 2; }
[ $# -ge 1 ] && [[ $1 != -* ]] || usage
REPO=$(cd "$(dirname "$0")/.." && pwd) || exit 2
for tool in git curl meson; do
    command -v $tool > /dev/null || bad_env "找不到 $tool，要裝哪些套件見 $0 的開頭"
done
mkdir -p "$1" || bad_env "建不出目錄：$1"
SOURCE=$(cd "$1" && pwd)/bmcweb || exit 2
shift
[ $# -gt 0 ] || set -- boot_counter_test openbmc_managers_test

# 版本去問 openbmc 的 recipe，不另外抄一份。換了 openbmc 的 commit，這裡就跟著換
RECIPE=https://raw.githubusercontent.com/openbmc/openbmc/$(cat "$REPO/image/openbmc.commit")/meta-phosphor/recipes-phosphor/interfaces/bmcweb_git.bb
COMMIT=$(curl -sSfL "$RECIPE" | sed -n 's/^SRCREV = "\([0-9a-f]\{40\}\)"$/\1/p')
[ -n "$COMMIT" ] || bad_env "問不到 bmcweb 的版本：$RECIPE"

[ -e "$SOURCE" ] || git init -q "$SOURCE" || exit 2
cd "$SOURCE" || exit 2
git cat-file -e "$COMMIT^{commit}" 2> /dev/null ||
    git fetch -q --depth 1 https://github.com/openbmc/bmcweb.git "$COMMIT" || bad_env "bmcweb 下載失敗"
# 每次都從乾淨的那一版開始套，不會套兩次。先在另一份索引裡組好，再一次換過去：
# 內容沒變的檔案不會動到，也就不用重編
export GIT_INDEX_FILE=.git/next
git read-tree "$COMMIT" || exit 2
for patch in "$REPO"/meta-learn/recipes-phosphor/interfaces/bmcweb/*.patch; do
    git apply --cached "$patch" || { echo "套不上去：$patch" >&2; exit 1; }
done
# sdbusplus 用 openbmc 的那一版，和 Step 5 相同。bmcweb 自己寫的是 HEAD，每天都可能不同
WRAP=$(git hash-object -w "$REPO/boot-counter/subprojects/sdbusplus.wrap") &&
    git update-index --cacheinfo "100644,$WRAP,subprojects/sdbusplus.wrap" && TREE=$(git write-tree) || exit 2
unset GIT_INDEX_FILE
git read-tree --reset -u "$TREE" || exit 2

# 關掉 LTO：image 裡為了小才開，測試只要編得快
[ -e build/build.ninja ] || meson setup build -Dtests=enabled --buildtype=debug -Db_lto=false \
    -Db_sanitize=address,undefined || exit 1
meson compile -C build "$@" || exit 1
# 沒有這個變數的話，UBSan 只印訊息，結束碼還是 0
UBSAN_OPTIONS=halt_on_error=1 meson test -C build --no-rebuild --print-errorlogs "$@"
