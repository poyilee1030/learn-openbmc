#!/bin/bash
# 用 OpenBMC 官方 CI 的 Docker 流程測開機計數器：單元測試、valgrind、sanitizer、靜態分析和排版。
# 也可以測上游的 repo，準備送 patch 的時候用。
#
#   scripts/docker-unit-test.sh 目錄 [REPO]
#
#   REPO   要測的 git repo，例如 ~/openbmc-lab/upstream/bmcweb。目錄的名稱要和 openbmc 底下的一樣，因為官方的腳本用它找
#          要哪些函式庫。測的是最後一個 commit，還沒 commit 的不算。沒給就是這裡的開機計數器
#
# 第一次要在 Docker 裡把 OpenBMC 常用的函式庫全部編一遍，約四十分鐘、十幾 GB。同一個星期裡再跑，
# 用的是同一個 image，幾分鐘就好；每個星期，或官方改了 image 的內容時，會重編一次。
# 目錄裡會放官方的腳本，和一份只有要測的東西的 git repo，因為官方的流程是一個套件一個 repo。
#
# 那個 image 裡的工具和函式庫都是上游最新的，和 boot-counter/subprojects 釘住的版本不同。
# 所以這裡紅了，也可能是上游改了，不是這裡改壞了。每個 PR 都跑的檢查沒有它。
#
# 記憶體：開機計數器很小。測 bmcweb 時，4 核心的機器用到 22 GB，記憶體加 swap 不夠的話，編到一半會被系統砍掉。
# 核心越多，同時編的檔案越多，用得也越多。
#
# 需要：Docker，自己的帳號要能用，還有 sudo apt install git python3-sh
#
# 結束碼：0 = 全過，1 = 沒過，2 = 用法或環境有問題
set -u

usage() { sed -n '2,/^set/s/^# \{0,1\}//p' "$0" >&2; exit 2; }
bad_env() { echo "$*" >&2; exit 2; }
if [ $# -lt 1 ] || [ $# -gt 2 ] || [[ $1 == -* ]]; then usage; fi
REPO=$(cd "$(dirname "$0")/.." && pwd) || exit 2
NAME=boot-counter
SOURCE=
if [ $# -eq 2 ]; then
    # 要指到 repo 的最上面那一層。給了裡面的目錄，git 會自己往上找，名稱就錯了
    SOURCE=$(cd "$2" 2> /dev/null && pwd -P) # -P：連結換成真的位置，下面才比得出是不是同一個
    if [ -z "$SOURCE" ] || [ ! -e "$SOURCE/.git" ]; then bad_env "$2 不是 git repo 最上面的那個目錄"; fi
    NAME=$(basename "$(cd "$2" && pwd)") # 名稱用你給的，不是連結指到的那個
    [ -z "$(git -C "$SOURCE" status --porcelain --untracked-files=no)" ] || bad_env "$SOURCE 裡有還沒 commit 的，測不到。先 commit"
    new=$(git -C "$SOURCE" ls-files --others --exclude-standard | head -n 5)
    [ -z "$new" ] || echo "這些檔案沒有 git add 過，不會測到："$'\n'"$new" >&2
fi
command -v docker > /dev/null || bad_env "找不到 docker"
said=$(docker info 2>&1) || bad_env "Docker 不能用：$(tail -n 1 <<< "$said")"
# 官方文件沒寫要裝這個，少了它會停在 ModuleNotFoundError
python3 -c 'import sh' 2> /dev/null || bad_env "找不到 Python 的 sh 套件，Ubuntu 用 sudo apt install python3-sh"

mkdir -p "$1" || exit 2
WORKSPACE=$(cd "$1" && pwd -P) || exit 2
SCRIPTS=$WORKSPACE/openbmc-build-scripts
PACKAGE=$WORKSPACE/$NAME
MARK=$WORKSPACE/.$NAME-is-a-copy
[ "$SOURCE" != "$PACKAGE" ] || bad_env "$SOURCE 就在 $WORKSPACE 裡，會被當成舊的複本刪掉。換一個目錄"
if [ -e "$PACKAGE" ] && [ ! -e "$MARK" ]; then bad_env "$PACKAGE 已經有東西了，不是這支腳本放的，換一個目錄"; fi
if [ -e "$SCRIPTS" ] && [ ! -e "$SCRIPTS/.git" ]; then # git 會往上找，更新到別的 repo
    bad_env "$SCRIPTS 不是完整的 git repo，刪掉它再跑一次"
elif [ -e "$SCRIPTS" ]; then
    git -C "$SCRIPTS" pull -q --ff-only || echo "官方的腳本更新不了，用上次的" >&2
else
    git clone -q https://github.com/openbmc/openbmc-build-scripts "$SCRIPTS" || bad_env "下載不到官方的腳本"
fi

touch "$MARK" && rm -rf "$PACKAGE" && mkdir "$PACKAGE" || exit 2
if [ -n "$SOURCE" ]; then
    # commit 要原封不動：排版檢查也看最後一個 commit 的訊息
    (cd "$PACKAGE" && git init -q && git fetch -q --update-shallow "$SOURCE" HEAD && git checkout -q -b master FETCH_HEAD) || exit 2
    echo "$NAME: $(git -C "$PACKAGE" log -1 --format='%H %s')"
else
    # 只拿 git 管的檔案，下載回來的 subprojects 不要。.clang-format 在這個 repo 是放在最上面那一層
    (cd "$REPO" && git ls-files -z boot-counter .clang-format | xargs -0 cp --parents -t "$PACKAGE") &&
        mv "$PACKAGE"/boot-counter/* "$PACKAGE" && rmdir "$PACKAGE/boot-counter" || exit 2
    # 排版檢查也會看 commit 訊息，作者的名稱要有兩個字
    (cd "$PACKAGE" && git init -q && git add -A &&
        git -c user.name="Unit Test" -c user.email=unit-test@example.com -c commit.gpgsign=false commit -q \
            -m "Import the boot counter" -m "The scripts want one repository for each package.") || exit 2
fi

echo "openbmc-build-scripts: $(git -C "$SCRIPTS" log -1 --format='%H %cs')"
export WORKSPACE UNIT_TEST_PKG=$NAME
LOG=$WORKSPACE/$NAME.log
"$SCRIPTS/run-unit-test-docker.sh" 2>&1 | tee "$LOG" >&2
if [ "${PIPESTATUS[0]}" -eq 0 ]; then
    echo "結果: 全過"
elif grep -q '^Executing docker image' "$LOG"; then
    echo "結果: 沒過，原因在 $LOG"
    exit 1
else
    # 測試還沒開始。常見的是下載 Ubuntu 時被擋：public.ecr.aws 有流量限制，過一陣子再試，
    # 或設 DOCKER_REG 換別的地方，例如 DOCKER_REG=docker.io/library
    bad_env "Docker image 沒有建好，還沒測到程式。原因在 $LOG"
fi
