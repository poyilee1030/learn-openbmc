# 讓 Redfish 的 Managers/bmc 多一個欄位：開機次數。
# 上游不收自訂的欄位（bmcweb 的 docs/OEM_SCHEMAS.md），所以放成 patch，只在自己的 image 裡有。
# 兩個 machine 都要，所以沒有像 entity-manager 那樣限定 evb-ast2600
FILESEXTRAPATHS:prepend := "${THISDIR}/${BPN}:"
SRC_URI += "file://0001-managers-Show-the-boot-count.patch"
