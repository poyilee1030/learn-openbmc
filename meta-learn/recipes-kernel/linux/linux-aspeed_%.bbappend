# OpenBMC 的 kernel 預設不能載入 module，所有驅動都編在裡面。要用 learn-lm75 就得打開。
# 只給 evb-ast2600，Romulus 的 image 不受影響
FILESEXTRAPATHS:prepend:evb-ast2600 := "${THISDIR}/${BPN}:"
SRC_URI:append:evb-ast2600 = " file://modules.cfg"

# 任何一個 module 的套件都會帶進 kernel-base，它又建議安裝 kernel 本身，根目錄裡就會多一份好幾 MB 的 zImage。
# BMC 是從 flash 的另一區讀 kernel 的，用不到
RRECOMMENDS:${KERNEL_PACKAGE_NAME}-base:evb-ast2600 = ""
