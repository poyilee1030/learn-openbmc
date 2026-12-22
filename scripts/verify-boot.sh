#!/bin/bash
# 照 ROADMAP.md 階段 0 到 2 的指令，在 QEMU 開一台 Romulus BMC 並檢查結果。
# 用法：verify-boot.sh <qemu 執行檔> <image.static.mtd>
# 單一檢查失敗不會中斷，最後會列出總表。
set -u
QEMU=$1
cp "$2" run.mtd
PASS=0penBmc
RESULTS=()

check() { # check <名稱> <指令...>
    local name=$1; shift
    echo; echo "=== $name"; echo "+ $*"
    if "$@"; then RESULTS+=("| $name | 成功 |"); else RESULTS+=("| $name | **失敗**（$?） |"); fi
}
bmc() { sshpass -p "$PASS" ssh -p 2222 -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null \
    -o LogLevel=ERROR -o ConnectTimeout=20 root@127.0.0.1 "$@"; }
wait_for() { # wait_for <秒> <指令...>
    local end=$((SECONDS + $1)); shift
    until "$@"; do [ $SECONDS -ge $end ] && return 1; sleep 5; done
}

$QEMU --version | head -1
mkfifo console.in
# 讓 fifo 保持開啟，QEMU 才不會讀到 EOF
sleep infinity > console.in &
HOLD=$!
$QEMU -m 256 -M romulus-bmc -nographic \
    -drive file=./run.mtd,format=raw,if=mtd \
    -net nic \
    -net user,hostfwd=:127.0.0.1:2222-:22,hostfwd=:127.0.0.1:2443-:443,hostfwd=udp:127.0.0.1:2623-:623,hostname=qemu \
    < console.in > console.log 2>&1 &
QPID=$!
START=$SECONDS

login_prompt() { grep -aq "login:" console.log; }
state_ready() { bmc obmcutil state 2>/dev/null | grep -q 'BMCState.Ready'; }
root_ok() { curl -sk --max-time 20 https://127.0.0.1:2443/redfish/v1 | jq -e .RedfishVersion; }

check "階段 0：出現登入畫面" wait_for 600 login_prompt
echo "開機到登入畫面：$((SECONDS - START)) 秒"
check "階段 0：BMC 狀態 Ready" wait_for 600 state_ready
echo "開機到 Ready：$((SECONDS - START)) 秒"
check "階段 0：obmcutil state" bmc obmcutil state
check "版本資訊" bmc 'grep -E "^(NAME|VERSION|VERSION_ID|BUILD_ID|OPENBMC_TARGET_MACHINE)=" /etc/os-release; uname -r'

check "階段 1：不登入讀 /redfish/v1" wait_for 300 root_ok
check "階段 1：Managers/bmc" bash -c "curl -sk -u root:$PASS https://127.0.0.1:2443/redfish/v1/Managers/bmc | jq -e '{Id,FirmwareVersion,LastResetTime,Status}'"
check "階段 1：Systems/system" bash -c "curl -sk -u root:$PASS https://127.0.0.1:2443/redfish/v1/Systems/system | jq -e '{Id,PowerState,Status}'"
check "階段 1：ipmitool power status" ipmitool -C 17 -I lanplus -H 127.0.0.1 -p 2623 -U root -P "$PASS" power status
check "現況表：Romulus 沒有 Web UI（首頁不是 200 的 HTML）" bash -c '
    curl -sk -o index.html -w "HTTP %{http_code} %{content_type}\n" https://127.0.0.1:2443/ | tee code; ! grep -q "200 text/html" code'
check "現況表：/xyz REST 預設關閉" bash -c "
    curl -sk -u root:$PASS -o /dev/null -w 'HTTP %{http_code}\n' https://127.0.0.1:2443/xyz/openbmc_project/ | tee code; grep -q 404 code"

check "階段 2：busctl list" bmc 'busctl list | grep xyz.openbmc_project | cut -c1-60'
check "階段 2：busctl tree" bmc busctl tree xyz.openbmc_project.State.BMC
check "階段 2：busctl introspect" bmc busctl introspect xyz.openbmc_project.State.BMC /xyz/openbmc_project/state/bmc0
check "階段 2：LastRebootTime" bmc busctl get-property xyz.openbmc_project.State.BMC /xyz/openbmc_project/state/bmc0 xyz.openbmc_project.State.BMC LastRebootTime
check "階段 2：systemctl status" bmc systemctl status --no-pager xyz.openbmc_project.State.BMC.service
check "階段 2：systemctl cat" bmc systemctl cat --no-pager obmc-host-start@0.target

echo; echo "=== console 最後 40 行"; tail -40 console.log | tr -d '\r'
kill $QPID $HOLD 2>/dev/null
{
    echo "### $($QEMU --version | head -1)"; echo "| 檢查 | 結果 |"; echo "| --- | --- |"
    printf '%s\n' "${RESULTS[@]}"
} | tee summary.md >> "${GITHUB_STEP_SUMMARY:-/dev/null}"
cat summary.md
! grep -q '失敗' summary.md
