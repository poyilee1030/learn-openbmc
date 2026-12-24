SUMMARY = "LM75 temperature sensor driver, written for learn-openbmc"
HOMEPAGE = "https://github.com/poyilee1030/learn-openbmc"
# hwmon 的函式只准 GPL 的 module 用，所以這支驅動一定要是 GPL。
# repo 的其他部分還沒有選授權，這裡指的只有 learn-lm75/。檔案裡只有一行 SPDX，全文用 Yocto 附的
LICENSE = "GPL-2.0-only"
LIC_FILES_CHKSUM = "file://${COMMON_LICENSE_DIR}/GPL-2.0-only;md5=801f80980d171dd6425610833a22dbe6"

# 和 boot-counter 一樣：程式在 git，這裡只寫是哪一個 commit。改了 learn-lm75/ 要先 commit、push，再換這裡，
# 忘了換的話 tests/test_learn_lm75.py 會抓出來
SRC_URI = "git://github.com/poyilee1030/learn-openbmc.git;protocol=https;nobranch=1;subpath=learn-lm75;destsuffix=${BP} \
           file://80-learn-modprobe.rules \
           "
SRCREV = "af35223009b5d9abfd613a691c4b61afba24da5e"
PV = "1.0+git"

# 用正在編的那一份 kernel 編。module 和 kernel 一定要同一版，差一點都載入不了
inherit module

# .ko 會自己分成另一個套件 kernel-module-learn-lm75-版本，由這一個帶進 image
do_install:append() {
    install -D -m 0644 ${UNPACKDIR}/80-learn-modprobe.rules \
        ${D}${nonarch_base_libdir}/udev/rules.d/80-learn-modprobe.rules
}
FILES:${PN} += "${nonarch_base_libdir}/udev/rules.d"
RDEPENDS:${PN} += "kmod udev"
