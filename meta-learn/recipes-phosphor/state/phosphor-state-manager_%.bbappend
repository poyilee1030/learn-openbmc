# 開機時，phosphor-reset-chassis-running@0 要先等到 D-Bus 上有 /org/openbmc/control/power0，
# 才去看主機的電源是不是開著。evb-ast2600 沒有控制主機電源的程式，所以永遠等不到，也沒有時限，
# multi-user.target 就到不了，BMC 一直是 NotReady。
# 把這一個「等」的服務遮起來（和 systemctl mask 一樣），後面的就會照順序跑完，結論是電源沒有開
do_install:append:evb-ast2600() {
    install -d ${D}${systemd_system_unitdir}
    ln -s /dev/null ${D}${systemd_system_unitdir}/mapper-wait@-org-openbmc-control-power0.service
}
FILES:${PN}-chassis:append:evb-ast2600 = " ${systemd_system_unitdir}/mapper-wait@-org-openbmc-control-power0.service"
