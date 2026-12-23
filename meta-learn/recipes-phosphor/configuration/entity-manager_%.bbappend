# 告訴 entity-manager：這塊板子上有一顆溫度感測器。只給 evb-ast2600，Romulus 的 image 不受影響
FILESEXTRAPATHS:prepend:evb-ast2600 := "${THISDIR}/${BPN}:"
SRC_URI:append:evb-ast2600 = " file://qemu-ast2600-evb.json"

# 上游的設定檔也放在這裡，一家廠商一個目錄。/etc/entity-manager/configurations 也會讀，
# 那裡留給在 BMC 上臨時試的
do_install:append:evb-ast2600() {
    install -D -m 0644 ${UNPACKDIR}/qemu-ast2600-evb.json \
        ${D}${datadir}/${BPN}/configurations/learn-openbmc/qemu-ast2600-evb.json
}
