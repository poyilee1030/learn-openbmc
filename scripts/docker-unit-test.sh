#!/bin/bash
# 用 OpenBMC 官方 CI 的 Docker 流程測開機計數器：單元測試、valgrind、sanitizer、靜態分析和排版。
#
#   scripts/docker-unit-test.sh 目錄
#
# 第一次要在 Docker 裡把 OpenBMC 常用的函式庫全部編一遍，約四十分鐘、十幾 GB。同一個星期裡再跑，
# 用的是同一個 image，幾分鐘就好；每個星期，或官方改了 image 的內容時，會重編一次。
# 目錄裡會放官方的腳本，和一份只有開機計數器的 git repo，因為官方的流程是一個套件一個 repo。
#
# 那個 image 裡的工具和函式庫都是上游最新的，和 boot-counter/subprojects 釘住的版本不同。
# 所以這裡紅了，也可能是上游改了，不是這裡改壞了。每個 PR 都跑的檢查沒有它。
#
# 需要：Docker，自己的帳號要能用，還有 sudo apt install git python3-sh
#
# 結束碼：0 = 全過，1 = 沒過，2 = 用法或環境有問題
set -u

usage() { sed -n '2,/^set/s/^# \{0,1\}//p' "$0" >&2; exit 2; }
bad_env() { echo "$*" >&2; exit 2; }
if [ $# -ne 1 ] || [[ $1 == -* ]]; then usage; fi
REPO=$(cd "$(dirname "$0")/.." && pwd) || exit 2
command -v docker > /dev/null || bad_env "找不到 docker"
said=$(docker info 2>&1) || bad_env "Docker 不能用：$(tail -n 1 <<< "$said")"
# 官方文件沒寫要裝這個，少了它會停在 ModuleNotFoundError
python3 -c 'import sh' 2> /dev/null || bad_env "找不到 Python 的 sh 套件，Ubuntu 用 sudo apt install python3-sh"

mkdir -p "$1" || exit 2
WORKSPACE=$(cd "$1" && pwd) || exit 2
SCRIPTS=$WORKSPACE/openbmc-build-scripts
PACKAGE=$WORKSPACE/boot-counter
MARK=$WORKSPACE/.boot-counter-is-a-copy
if [ -e "$PACKAGE" ] && [ ! -e "$MARK" ]; then bad_env "$PACKAGE 已經有東西了，不是這支腳本放的，換一個目錄"; fi
if [ -e "$SCRIPTS" ] && [ ! -e "$SCRIPTS/.git" ]; then # git 會往上找，更新到別的 repo
    bad_env "$SCRIPTS 不是完整的 git repo，刪掉它再跑一次"
elif [ -e "$SCRIPTS" ]; then
    git -C "$SCRIPTS" pull -q --ff-only || echo "官方的腳本更新不了，用上次的" >&2
else
    git clone -q https://github.com/openbmc/openbmc-build-scripts "$SCRIPTS" || bad_env "下載不到官方的腳本"
fi

# 只拿 git 管的檔案，下載回來的 subprojects 不要。.clang-format 在這個 repo 是放在最上面那一層
touch "$MARK" && rm -rf "$PACKAGE" && mkdir "$PACKAGE" || exit 2
(cd "$REPO" && git ls-files -z boot-counter .clang-format | xargs -0 cp --parents -t "$PACKAGE") &&
    mv "$PACKAGE"/boot-counter/* "$PACKAGE" && rmdir "$PACKAGE/boot-counter" || exit 2
# 排版檢查也會看 commit 訊息，作者的名稱要有兩個字
(cd "$PACKAGE" && git init -q && git add -A &&
    git -c user.name="Unit Test" -c user.email=unit-test@example.com -c commit.gpgsign=false commit -q \
        -m "Import the boot counter" -m "The scripts want one repository for each package.") || exit 2

echo "openbmc-build-scripts: $(git -C "$SCRIPTS" log -1 --format='%H %cs')"
export WORKSPACE UNIT_TEST_PKG=boot-counter
LOG=$WORKSPACE/boot-counter.log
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
