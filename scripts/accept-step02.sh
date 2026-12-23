#!/bin/bash
# Step 2 的驗收：兩個版本跑同一組測試，再開 ASan 和 UBSan 跑一次，
# 確認現代版沒有 new 和 delete，最後把 bugs/ 裡的範例逐一編譯、執行。
# 結果是 Markdown 表格，印在 stdout。約半分鐘。
#
#   scripts/accept-step02.sh
#
# 需要：sudo apt install g++ meson libgtest-dev
#
# 結束碼：0 = 全部符合，1 = 有任何一項不符合，2 = 用法或環境有問題，130 = 按了 Ctrl+C
set -u
# 換成中文介面的話，g++ 的錯誤訊息也可能是中文，下面就比對不到了
export LC_ALL=C.UTF-8

usage() { sed -n '2,/^set/s/^# \{0,1\}//p' "$0" >&2; exit 2; }
[ $# -eq 0 ] || usage
HINT="在 Ubuntu 24.04 先執行 sudo apt install g++ meson libgtest-dev"
for tool in g++ meson mktemp; do
    command -v "$tool" > /dev/null || { echo "找不到 $tool。$HINT" >&2; exit 2; }
done

SRC=$(cd "$(dirname "$0")/../threshold" && pwd) || exit 2
DIR=$(mktemp -d) || exit 2
trap 'rm -rf "$DIR"' EXIT
trap 'exit 129' HUP
trap 'exit 130' INT
trap 'exit 143' TERM
FAILED=0
: > "$DIR/table"

row() { # row <名稱> <結果> <符不符合，0 是符合>
    local mark=✅
    [ "$3" -eq 0 ] || { mark=❌; FAILED=1; }
    echo "| $1 | $2 | $mark |" | tee -a "$DIR/table" >&2
}

finish() {
    g++ --version | head -1
    echo
    echo "| 檢查 | 結果 | 符合 |"
    echo "| --- | --- | --- |"
    cat "$DIR/table"
    exit $FAILED
}

build() { # build <目錄> <meson setup 的選項...>，編譯的輸出印在 stderr
    local out=$1
    shift
    # 停在 setup 代表工具太舊，或少了 GoogleTest。程式還沒編，不能說它不對
    meson setup "$out" "$SRC" "$@" >&2 || { echo "meson setup 失敗。$HINT" >&2; exit 2; }
    meson compile -C "$out" >&2
}

run_tests() { # run_tests <列的名稱> <build 目錄>。兩個版本通過的測試要一樣多、一樣名稱
    local code classic modern compared
    "$2/threshold-test" > "$DIR/log" 2>&1
    code=$?
    # 每一條測試的名稱結尾是 /classic 或 /modern
    sed -n 's|^\[ *OK \] Both/\([^ ]*\)/classic .*|\1|p' "$DIR/log" | sort > "$DIR/classic"
    sed -n 's|^\[ *OK \] Both/\([^ ]*\)/modern .*|\1|p' "$DIR/log" | sort > "$DIR/modern"
    classic=$(wc -l < "$DIR/classic")
    modern=$(wc -l < "$DIR/modern")
    compared=$(grep -c '^\[ *OK \] ThresholdComparison' "$DIR/log")
    [ $code -eq 0 ] && [ "$classic" -gt 0 ] && [ "$compared" -eq 1 ] && cmp -s "$DIR/classic" "$DIR/modern"
    code=$?
    [ $code -eq 0 ] || cat "$DIR/log" >&2
    row "$1" "classic 過 $classic 條，modern 過 $modern 條，互相對照過 $compared 條" $code
}

# --- 編譯和測試 ---
# compile_commands.json 是真正下給編譯器的參數，不靠 meson.build 上寫了什麼
flags_ok() {
    local flag
    for flag in -Wall -Wextra -Werror -std=c++23; do
        grep -F 'modern/threshold.cpp' "$DIR/plain/compile_commands.json" | grep -qF -e "$flag" || return 1
    done
    grep -F 'classic/threshold.cpp' "$DIR/plain/compile_commands.json" | grep -qF -e '-std=c++98'
}
if ! build "$DIR/plain" --buildtype=release; then
    row "-Wall -Wextra -Werror 編譯" "編不過" 1
    finish
fi
flags_ok
row "-Wall -Wextra -Werror 編譯" "現代版用 C++23，經典版用 C++98" $?
run_tests "兩個版本的測試" "$DIR/plain"

# UBSan 發現問題時預設只印一行，程式照樣用 0 結束。halt_on_error 才會停下來
export UBSAN_OPTIONS=halt_on_error=1:print_stacktrace=1
if build "$DIR/sanitized" --buildtype=debug -Db_sanitize=address,undefined; then
    run_tests "ASan 和 UBSan" "$DIR/sanitized"
else
    row "ASan 和 UBSan" "編不過" 1
fi

# --- 自己餵溫度的小程式 ---
replay() { # replay <hysteresis>，印出事件數那一行
    printf '%s\n' 79.8 80.1 79.7 80.2 79.9 80.0 79.6 77.5 | "$DIR/plain/threshold-replay" 80 "$1" | tail -1
}
with=$(replay 2)
without=$(replay 0)
[ "$with" = "共 2 個事件" ] && [ "$without" = "共 6 個事件" ] &&
    printf '79.96\n' | "$DIR/plain/threshold-replay" 80 2 | grep -qF 79.96 &&
    ! echo 熱 | "$DIR/plain/threshold-replay" 80 2 > /dev/null 2>&1
row "threshold-replay" "hysteresis 是 2：$with；是 0：$without" $?

# --- 現代版沒有 new 和 delete ---
# 讓前處理器拿掉註解再找，註解裡可以提到它們。= delete 是禁止複製，不是釋放記憶體
found=""
code=0
for file in "$SRC"/modern/*.?pp; do
    # 前處理器沒跑成功，或沒有任何輸出，就等於沒檢查過，不能算通過
    if ! g++ -w -fpreprocessed -dD -E -P -x c++ "$file" > "$DIR/code" || ! [ -s "$DIR/code" ]; then
        found+="${file##*/} 沒檢查到、"
        code=1
    elif sed 's/= *delete;//' "$DIR/code" | grep -wE 'new|delete' > "$DIR/log"; then
        found+="${file##*/} 有 $(wc -l < "$DIR/log") 行、"
        code=1
        cat "$DIR/log" >&2
    fi
done
found=${found%、}
row "現代版沒有 new 和 delete" "${found:-沒有找到}" $code

# --- 哪些 bug 在現代版寫不出來 ---
# 每個檔案的第一行是「// 預期：會怎樣 | 輸出裡要有的文字」
check_bug() { # check_bug <檔案>
    local file=$1 want text got code
    IFS='|' read -r want text < <(sed -n '1s/^\/\/ 預期：//p' "$file")
    want=${want% }
    text=${text# }
    if g++ -std=c++23 -Wall -Wextra -Werror -g -fsanitize=address,undefined -I"$SRC" \
        "$file" -o "$DIR/bug" > "$DIR/log" 2>&1; then
        "$DIR/bug" > "$DIR/log" 2>&1
        code=$?
        if grep -q 'Sanitizer: \|runtime error: ' "$DIR/log"; then
            got="執行時被 ASan 抓到"
        elif grep -q '^terminate called after throwing' "$DIR/log"; then
            got="執行時丟例外"
        elif [ $code -eq 0 ]; then
            # 結果對不對，程式自己不知道，由第一行說明
            got="正常結束"
            [ "$want" = "沒有人發現" ] && got=$want
        else
            got="結束碼 $code"
        fi
    else
        got="編譯失敗"
    fi
    [ "$got" = "$want" ] && [ -n "$text" ] && grep -qF -e "$text" "$DIR/log"
    code=$?
    [ $code -eq 0 ] || { echo "$file 應該是「$want」，輸出要有「$text」：" >&2; cat "$DIR/log" >&2; }
    row "${file#"$SRC"/}" "$got" $code
}
for file in "$SRC"/bugs/*/*.cpp; do
    check_bug "$file"
done

finish
