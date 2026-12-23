# evb-ast2600 沒有附 LED 的設定。管 LED 的服務會一直等它，等到逾時、失敗、再啟動，
# multi-user.target 就永遠到不了，BMC 也就一直是 NotReady。給它一份空的
#
# 搜尋的目錄也要限定 evb-ast2600：Romulus 的 layer 有一份同名的檔案，不限定的話，它會拿到這份空的
FILESEXTRAPATHS:prepend:evb-ast2600 := "${THISDIR}/${BPN}:"
SRC_URI:append:evb-ast2600 = " file://led-group-config.json"

do_install:append:evb-ast2600() {
    install -D -m 0644 ${UNPACKDIR}/led-group-config.json ${D}${datadir}/${BPN}/led-group-config.json
}
