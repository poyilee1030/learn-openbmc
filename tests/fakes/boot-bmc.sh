#!/bin/bash
# 假的 boot-bmc.sh，用來測 accept-step01.sh 會不會放過不該放過的東西。
#   FAKE_BOOT    好的 image 會怎樣：ok、fail、slow（跑很久，等人按 Ctrl+C）
#   FAKE_REASON  壞 image 失敗的原因：real 照真的腳本印，other 是不相干的原因
image=${!#}
echo "$(basename "$image")" >> "$FAKE_DIR/boots"
case $(basename "$image") in
    short.mtd) reason="qemu-system-arm: device requires 33554432 bytes, block backend provides 9 bytes" ;;
    blank.mtd) reason="等了 2 秒還沒到 Ready。登入提示：沒出現；最後的狀態：還沒問到" ;;
    kernel.mtd) reason="等了 2 秒還沒到 Ready。登入提示：沒出現；最後的狀態：還沒問到"$'\n'"Bad Data Hash" ;;
    *)
        case $FAKE_BOOT in
            ok)
                printf '%s\n' "QEMU: QEMU emulator version 0.0.0 (fake)" "SHA-256: 0" "login: 1.0 秒" "Ready: 1.5 秒" \
                    "CurrentBMCState: xyz.openbmc_project.State.BMC.BMCState.Ready" "multi-user: 1.2 秒" "VERSION_ID: fake"
                exit 0 ;;
            slow) trap 'exit 130' INT; sleep 3 & wait; exit 0 ;;
        esac
        reason="等了 300 秒還沒到 Ready。登入提示：沒出現；最後的狀態：還沒問到" ;;
esac
[ "$FAKE_REASON" = other ] && reason="不相干的原因"
echo "$reason" >&2
exit 1
