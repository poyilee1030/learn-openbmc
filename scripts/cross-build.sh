#!/bin/bash
# 在電腦上編開機計數器給 BMC 用，約半分鐘，不用 bitbake。給 AST2600 的板子（learn-board、evb-ast2600），Romulus 的 CPU 比較舊，不能用。
#
#   scripts/cross-build.sh [編譯目錄]
#
# 執行檔放在編譯目錄的 boot-counter，目錄預設是 build-bmc。第一次會從 GitHub 下載 sdbusplus 和 stdexec。
# 給 scripts/verify-boot.sh 用。真正放進 image 的，還是 meta-learn 的 recipe 編的那一支。
#
# 需要：sudo apt install g++-arm-linux-gnueabihf git g++ meson pkg-config libsystemd-dev nlohmann-json3-dev \
#           python3-yaml python3-mako python3-inflection python3-jsonschema
#
# 結束碼：0 = 編好了，1 = 編不過，2 = 用法或環境有問題
set -u
export LC_ALL=C.UTF-8

usage() { sed -n '2,/^set/s/^# \{0,1\}//p' "$0" >&2; exit 2; }
HINT="需要的套件寫在 $0 的開頭：g++-arm-linux-gnueabihf 等等"
if [ $# -gt 1 ] || [[ ${1:-} == -* ]]; then usage; fi
SRC=$(cd "$(dirname "$0")/../boot-counter" && pwd) || exit 2
OUT=${1:-build-bmc}
ARM=arm-linux-gnueabihf
for tool in $ARM-gcc $ARM-g++ $ARM-ar $ARM-strip nm meson pkg-config git; do
    command -v "$tool" > /dev/null || { echo "找不到 $tool。$HINT" >&2; exit 2; }
done
mkdir -p "$OUT/lib" || exit 2
LIB=$(cd "$OUT/lib" && pwd)

# 連結的時候只要知道 libsystemd 有哪些名稱，不需要裡面的程式。所以照這台電腦的 libsystemd 做一個空殼：
# 名稱和版本都一樣，每個函式都是空的，變數只有大小對。真的那一份在 BMC 上，執行時才用到。
# 這樣就不用為了一個函式庫，讓 apt 也去拿 ARM 的套件
empty_libsystemd() {
    local real names version
    real=$(gcc -print-file-name=libsystemd.so.0)
    # nm 的一行是「位址 大小 種類 名稱@@版本」，T 是函式，R 是唯讀的變數。整理成「版本 名稱 種類 大小」
    names=$(nm -DS --defined-only "$real" | sed -n 's/^[^ ]* \([^ ]*\) \([TR]\) \(.*\)@@\(.*\)/\4 \3 \2 \1/p' | sort)
    [ -n "$names" ] || return 1
    awk '$3 == "T" { print "void " $2 "(void) {}" } $3 == "R" { print "const char " $2 "[0x" $4 "] = {0};" }' \
        <<< "$names" > "$LIB/empty.c"
    for version in $(cut -d' ' -f1 <<< "$names" | uniq); do
        echo "$version {"
        sed -n "s/^$version \([^ ]*\) .*/    \1;/p" <<< "$names"
        echo "};"
    done > "$LIB/versions"
    $ARM-gcc -shared -Wl,-soname,libsystemd.so.0 -Wl,--version-script="$LIB/versions" \
        -o "$LIB/libsystemd.so" "$LIB/empty.c" >&2 || return 1
    printf 'Name: libsystemd\nDescription: names only\nVersion: %s\nLibs: -L%s -lsystemd\n' \
        "$(pkg-config --modversion libsystemd 2> /dev/null || echo 255)" "$LIB" > "$LIB/libsystemd.pc"
}

if [ ! -f "$OUT/meson/build.ninja" ]; then
    empty_libsystemd || { echo "做不出 libsystemd 的空殼。$HINT" >&2; exit 2; }
    # pkg_config_libdir：只看空殼，和 /usr/share 裡不分 CPU 的（nlohmann-json）。不然會連到這台電腦的
    cat > "$OUT/cross.ini" << EOF
[binaries]
c = '$ARM-gcc'
cpp = '$ARM-g++'
ar = '$ARM-ar'
strip = '$ARM-strip'
pkg-config = 'pkg-config'

[built-in options]
cpp_args = ['-Wno-psabi']

[properties]
pkg_config_libdir = ['$LIB', '/usr/share/pkgconfig']

[host_machine]
system = 'linux'
cpu_family = 'arm'
cpu = 'armv7hf'
endian = 'little'
EOF
    # 停在 setup 代表少了套件，或下載不到 sdbusplus。程式還沒編，不能說它不對
    meson setup "$OUT/meson" "$SRC" --cross-file "$OUT/cross.ini" --buildtype=debugoptimized \
        -Dtests=disabled -Ddefault_library=static >&2 || { echo "meson setup 失敗。$HINT" >&2; exit 2; }
fi
meson compile -C "$OUT/meson" >&2 || { echo "編不過" >&2; exit 1; }
$ARM-strip -o "$OUT/boot-counter" "$OUT/meson/boot-counter" || exit 1
echo "執行檔: $OUT/boot-counter"
echo "大小: $(stat -c %s "$OUT/boot-counter") byte"
echo "SHA-256: $(sha256sum < "$OUT/boot-counter" | cut -d' ' -f1)"
