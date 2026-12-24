# 這塊板子沒有控制主機電源的程式，見 phosphor-wait-power-off@.service 開頭的說明
FILESEXTRAPATHS:prepend:learn-board := "${THISDIR}/${PN}:"
SRC_URI:append:learn-board = " file://phosphor-wait-power-off@.service"

do_install:append:learn-board() {
    install -D -m 0644 ${UNPACKDIR}/phosphor-wait-power-off@.service \
        ${D}${systemd_system_unitdir}/phosphor-wait-power-off@.service
}
FILES:${PN}-chassis:append:learn-board = " ${systemd_system_unitdir}/phosphor-wait-power-off@.service"
