#!/bin/bash
# Step 18 的驗收：準備送給 bmcweb 的 patch，今天還能不能送。只看，什麼都不會送出去。
# 結果是 Markdown 表格，印在 stdout。
#
#   scripts/accept-step18.sh [-q] [-n 幾個] [-p PATCH的目錄] 目錄
#
#   目錄   放上游的原始碼和官方的腳本。留著的話，下次比較快
#   -q     不跑官方的 Docker 流程，約一分鐘。跑的話，每一個 commit 都會單獨測，第一次要好幾個小時
#          只想看格式和單元測試的話，前面加 TEST_ONLY=1，那是官方腳本的開關，不跑 valgrind、clang 和 sanitizer。
#          記憶體加 swap 要 24 GB 以上，見 docker-unit-test.sh
#   -n     只套前幾個 patch，Docker 流程也只測最後那一個。分給好幾台機器一起跑時用
#   -p     預設是這個 repo 的 upstream/bmcweb。自己簽過名、重新匯出的放在別的目錄時用
#
# Signed-off-by 是你的保證，別人不能代簽，所以還沒簽不算沒過，表格裡會寫 ⏳。
#
# 需要：git、python3。沒有 -q 的話，還要 docker-unit-test.sh 要的那些
#
# 結束碼：0 = 除了簽名都符合，1 = 有任何一項不符合，2 = 用法或環境有問題，或下載不到
set -u

usage() { sed -n '2,/^set/s/^# \{0,1\}//p' "$0" >&2; exit 2; }
bad_env() { echo "$*" >&2; exit 2; }
REPO=$(cd "$(dirname "$0")/.." && pwd) || exit 2
PATCHES=$REPO/upstream/bmcweb
QUICK=
FIRST=
while getopts qn:p: opt; do
    case $opt in
        q) QUICK=1 ;;
        n) FIRST=$OPTARG ;;
        p) PATCHES=$OPTARG ;;
        *) usage ;;
    esac
done
shift $((OPTIND - 1))
[ $# -eq 1 ] || usage
PATCHES=$(cd "$PATCHES" 2> /dev/null && pwd) || bad_env "沒有這個目錄：$PATCHES"
FILES=("$PATCHES"/*.patch)
[ -e "${FILES[0]}" ] || bad_env "$PATCHES 裡沒有 .patch"
if [ -n "$FIRST" ]; then
    [[ $FIRST =~ ^[1-9]$ && $FIRST -le ${#FILES[@]} ]] || bad_env "-n 要給 1 到 ${#FILES[@]}：$FIRST"
    FILES=("${FILES[@]:0:FIRST}")
fi

mkdir -p "$1" || exit 2
WORK=$(cd "$1" && pwd) || exit 2
SOURCE=$WORK/upstream/bmcweb
FILE=redfish-core/lib/systems.hpp
FAILED=0
TABLE=
row() { # row <檢查> <結果> <0 = 符合>
    local mark=✅
    [ "$3" -eq 0 ] || { mark=❌ FAILED=1; }
    TABLE+="| $1 | $2 | $mark |"$'\n'
}

finish() { # finish <結束碼>
    echo "| 檢查 | 結果 | 符合 |"
    echo "| --- | --- | --- |"
    printf %s "$TABLE"
    exit "$1"
}

# 每次都換成今天的 master。patch 只套在這一份，不會動到你自己的 clone
if [ ! -e "$SOURCE/.git" ]; then
    mkdir -p "$SOURCE" && git init -q "$SOURCE" || exit 2
fi
cd "$SOURCE" || exit 2
# 這一份只給這支腳本用。沒有名稱的話，git am 套不了，也收不掉
git config user.name "Your Name" && git config user.email you@example.com && git config commit.gpgsign false || exit 2
git am --abort 2> /dev/null # 上次套到一半的
git fetch -q "${OPENBMC_GIT:-https://github.com/openbmc}/bmcweb" master || bad_env "下載不到 bmcweb"
git checkout -q -f --detach FETCH_HEAD || exit 2
MASTER=$(git rev-parse HEAD)
row "上游的 master" "\`${MASTER:0:10}\`，$(git log -1 --format=%cd --date=format:%F)" 0

# 上游自己修好的話，就不用送了
git grep -qE '\) != EBADR \|\|$' HEAD -- $FILE
row "上游還有這個問題" "$FILE 的 \`!= EBADR \|\|\`" $?

APPLIED=()
for patch in "${FILES[@]}"; do
    if ! git am -q "$patch" >&2; then
        git am --abort 2> /dev/null
        break
    fi
    APPLIED+=("$(git rev-parse HEAD)")
done
if [ ${#APPLIED[@]} -eq ${#FILES[@]} ]; then
    row "套得上今天的 master" "${#FILES[@]} 個 patch" 0
else
    row "套得上今天的 master" "$(basename "${FILES[${#APPLIED[@]}]}") 套不上去" 1
fi

# 規定在 https://github.com/openbmc/docs/blob/master/CONTRIBUTING.md 的 Formatting Commit Messages。
# 官方的檢查（gitlint）放得比較寬，標題 72 個字以內就過，也不看有沒有 Tested
SIGNED=0
PLACEHOLDER=
for commit in "${APPLIED[@]}"; do
    said=$(git log -1 --format=%B "$commit" | python3 -c '
import re, sys
title, *rest = sys.stdin.read().rstrip("\n").split("\n")
wrong = []
if len(title) > 50:
    wrong.append(f"標題 {len(title)} 個字，最多 50")
trailer = re.compile(r"(Signed-off-by|Co-Authored-By|Assisted-by|Change-Id|Fixes): |\[\d+\]:? ")
body = [line for line in rest if not trailer.match(line)]
if long := [line for line in body if len(line) > 72]:
    wrong.append(f"有 {len(long)} 行超過 72 個字")
text = "\n".join(body)
if not re.search(r"(?m)^Tested:", text):
    wrong.append("沒有 Tested")
elif not text.split("Tested:")[0].strip():
    wrong.append("沒有說明為什麼要改")
if "TODO" in text:
    wrong.append("還有 TODO")
print("、".join(wrong))')
    title=$(git log -1 --format=%s "$commit")
    [ -z "$said" ]
    row "commit 訊息" "$title${said:+：$said}" $?
    if git log -1 --format=%B "$commit" | grep -qE '^Signed-off-by: .+ <.+@.+>$'; then
        SIGNED=$((SIGNED + 1))
        [ "$(git log -1 --format=%an "$commit")" != "Your Name" ] || PLACEHOLDER=1
    fi
done
if [ ${#APPLIED[@]} -eq 0 ]; then
    :
elif [ $SIGNED -eq 0 ]; then
    TABLE+="| Signed-off-by | 0／${#APPLIED[@]}，要你自己加 | ⏳ |"$'\n'
elif [ -n "$PLACEHOLDER" ]; then
    row "Signed-off-by" "簽了，但作者還是 Your Name" 1
else
    [ $SIGNED -eq ${#APPLIED[@]} ]
    row "Signed-off-by" "$SIGNED／${#APPLIED[@]}" $?
fi

# 還在審查、還沒合併的改動裡，有沒有人已經在改同一段。自己推上去之後，找到的就是自己的
said=$("$REPO/upstream/gerrit-mirror" -d "$WORK/gerrit" open bmcweb $FILE 'getStopBootOnFault|QuiesceOnHwError|\) != EBADR \|\|')
code=$?
if [ $code -gt 1 ]; then
    TABLE+="| 沒有別人在改同一段 | 沒有問到 | — |"$'\n'
    finish 2
fi
echo "$said" >&2
row "沒有別人在改同一段" "$(head -n 1 <<< "$said")" $code

# Gerrit 上每個 commit 是一個改動，官方的 CI 會一個一個測，所以這裡也是
if [ -n "$QUICK" ]; then
    TABLE+="| 官方的 Docker 流程 | 沒跑 | — |"$'\n'
elif [ ${#APPLIED[@]} -eq ${#FILES[@]} ]; then
    [ -z "$FIRST" ] || APPLIED=("${APPLIED[-1]}")
    for commit in "${APPLIED[@]}"; do
        git checkout -q --detach "$commit" || exit 2
        start=$SECONDS
        "$REPO/scripts/docker-unit-test.sh" "$WORK/docker-ci" "$SOURCE" >&2
        code=$?
        if [ $code -gt 1 ]; then # 前面的可能跑了好幾個小時，結果還是要印
            TABLE+="| 官方的 Docker 流程 | $(git log -1 --format=%s)，沒有跑成 | — |"$'\n'
            finish 2
        fi
        row "官方的 Docker 流程" "$(git log -1 --format=%s)，$(((SECONDS - start) / 60)) 分鐘" $code
        cp "$WORK/docker-ci/bmcweb.log" "$WORK/docker-ci/bmcweb-${commit:0:10}.log" 2> /dev/null
    done
    git checkout -q --detach "$MASTER"
fi

finish "$FAILED"
