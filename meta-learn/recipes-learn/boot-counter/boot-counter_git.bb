SUMMARY = "Counts how many times the BMC has booted"
HOMEPAGE = "https://github.com/poyilee1030/learn-openbmc"
# 這個 repo 還沒有選授權，也就沒有授權檔案可以填。CLOSED 是「不檢查」，bitbake 會警告它快要淘汰了。
# 選好之後換成真的名稱，再加上 LIC_FILES_CHKSUM
LICENSE = "CLOSED"

# sdbusplus 是連結用的函式庫，在 BMC 上跑；sdbus++ 產生程式碼，在編譯的這台電腦上跑，所以是 -native
DEPENDS = "sdbusplus ${PYTHON_PN}-sdbus++-native"

# 程式在 git，不放進 layer。subpath：只要 repo 裡的這個目錄。
# nobranch=1：不檢查 commit 在哪個分支上。合併之前它只在 step 的分支上，還不在 main
SRC_URI = "git://github.com/poyilee1030/learn-openbmc.git;protocol=https;nobranch=1;subpath=boot-counter;destsuffix=${BP} \
           file://boot-counter.service \
           file://io.github.poyilee1030.BootCounter.conf \
           "
# 改了 boot-counter 之後，要先 commit、push，再把這裡換成新的 commit。
# 忘了換不會有錯誤，只會編到舊的程式，tests/test_meta_learn.py 會抓出來
SRCREV = "1e7d9294a5307a8f9dad6f4d891456e4f470d390"
PV = "1.0+git"

inherit meson pkgconfig python3native systemd

EXTRA_OEMESON = "-Dtests=disabled"

# 讓 systemd 開機時啟動它：做 image 的時候會執行 systemctl enable
SYSTEMD_SERVICE:${PN} = "boot-counter.service"

do_install:append() {
    install -D -m 0644 ${UNPACKDIR}/boot-counter.service ${D}${systemd_system_unitdir}/boot-counter.service
    install -D -m 0644 ${UNPACKDIR}/io.github.poyilee1030.BootCounter.conf \
        ${D}${datadir}/dbus-1/system.d/io.github.poyilee1030.BootCounter.conf
}

# 裝了檔案卻沒有寫進任何一個套件的話，bitbake 會報錯。常見的位置（/usr/bin 等）預設就有，這個沒有
FILES:${PN} += "${datadir}/dbus-1/system.d"
