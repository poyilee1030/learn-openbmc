# 讓讀溫度的服務先載入驅動，再開始找晶片，見 files/10-learn-lm75.conf
FILESEXTRAPATHS:prepend:learn-board := "${THISDIR}/files:"
SRC_URI:append:learn-board = " file://10-learn-lm75.conf"

do_install:append:learn-board() {
    install -D -m 0644 ${UNPACKDIR}/10-learn-lm75.conf \
        ${D}${systemd_system_unitdir}/xyz.openbmc_project.hwmontempsensor.service.d/10-learn-lm75.conf
}
FILES:${PN}:append:learn-board = " ${systemd_system_unitdir}/xyz.openbmc_project.hwmontempsensor.service.d"
