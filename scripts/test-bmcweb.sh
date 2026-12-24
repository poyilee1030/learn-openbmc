#!/bin/bash
# 在這台電腦上編 bmcweb 的單元測試，加上 meta-learn 的 patch 之後執行。不用 bitbake，也不用開 BMC。
#
#   scripts/test-bmcweb.sh 目錄 [測試的名稱...]
#
#   目錄       放原始碼和編譯結果。留著的話，下次只編改過的。想改 patch 就改這裡的 bmcweb/，再執行一次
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
[[ $# -ge 1 && $1 != -* ]] || usage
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

# 應該長什麼樣子，先在另一份索引裡組好。工作目錄這時還沒有動到
PATCHES=("$REPO"/meta-learn/recipes-phosphor/interfaces/bmcweb/*.patch)
WRAP=$(git hash-object -w "$REPO/boot-counter/subprojects/sdbusplus.wrap") || exit 2
export GIT_INDEX_FILE=.git/next
# sdbusplus 用 openbmc 的那一版，和 Step 5 相同。bmcweb 自己寫的是 HEAD，每天都可能不同
git read-tree "$COMMIT" && git update-index --cacheinfo "100644,$WRAP,subprojects/sdbusplus.wrap" &&
    BASE=$(git write-tree) || exit 2
git apply --cached "${PATCHES[@]}" || { echo "patch 套不上去" >&2; exit 1; }
TREE=$(git write-tree) || exit 2
unset GIT_INDEX_FILE

READY=$(cat .git/ready 2> /dev/null) # 上次放好的樣子
now=$(git rev-parse -q --verify 'HEAD^{tree}')
if [ "$TREE" = "$READY" ]; then
    # 你可能正在這裡改 patch，所以不動任何檔案，照現在的樣子測
    [ "$now" = "$TREE" ] && [ -z "$(git status --porcelain)" ] || echo "$SOURCE 裡有你改過的，照改過的測" >&2
else
    # patch 或版本換過了，要重新放。你改的還沒存起來的話就停，不能默默蓋掉
    if [ -n "$READY" ] && { [ -n "$(git status --porcelain)" ] || [[ $now != "$READY" && $now != "$TREE" ]]; }; then
        bad_env "$SOURCE 裡有你改過的，但 meta-learn 的 patch 或版本也換過了。先把改的存到別的地方，再刪掉這個目錄重來"
    fi
    # 函式庫的版本換過的話，下載過的和編過的都不能沿用，Meson 不會自己發現
    [ -z "$READY" ] || git diff --quiet "$READY" "$TREE" -- subprojects ||
        { rm -rf build && git clean -qfdx subprojects; } || exit 2
    # patch 是最後一個 commit，改完可以 git commit --amend，再 git format-patch -1 拿出來
    me=(-c user.name=learn-openbmc -c user.email=learn-openbmc@localhost -c commit.gpgsign=false)
    git checkout -q --detach "$(git "${me[@]}" commit-tree -p "$COMMIT" -m "Use the sdbusplus of openbmc" "$BASE")" &&
        git "${me[@]}" am -q "${PATCHES[@]}" && echo "$TREE" > .git/ready || exit 2
fi

# 關掉 LTO：image 裡為了小才開，測試只要編得快
[ -e build/build.ninja ] || meson setup build -Dtests=enabled --buildtype=debug -Db_lto=false \
    -Db_sanitize=address,undefined || exit 1
meson compile -C build "$@" || exit 1
# 沒有這個變數的話，UBSan 只印訊息，結束碼還是 0
UBSAN_OPTIONS=halt_on_error=1 meson test -C build --no-rebuild --print-errorlogs "$@"
