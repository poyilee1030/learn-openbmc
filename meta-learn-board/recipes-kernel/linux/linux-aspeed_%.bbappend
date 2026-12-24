# 這塊板子自己的 device tree。上游的做法是送進 kernel，這裡先放成 patch
FILESEXTRAPATHS:prepend:learn-board := "${THISDIR}/${BPN}:"
SRC_URI:append:learn-board = " file://0001-ARM-dts-aspeed-Add-Learn-Board-BMC.patch"
