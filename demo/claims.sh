IMG=~/openbmc-lab/obmc-phosphor-image-romulus.static.mtd
t() { local s=$EPOCHREALTIME; "$@"; echo "[結束碼 $?，花了 $(echo "$EPOCHREALTIME - $s" | bc) 秒]"; }
scripts/boot-bmc.sh $IMG -- bash -c '
  echo "--- 第一台在跑，開第二台"; scripts/boot-bmc.sh '$IMG'; echo "[exit $?]"
  sed "/qemu_running || qemu_died/d" scripts/boot-bmc.sh > scripts/no-check.sh; chmod +x scripts/no-check.sh
  sed "s/if \[ -z \"\$login\" \]/if false/" -i scripts/no-check.sh; diff scripts/boot-bmc.sh scripts/no-check.sh
  echo "--- 拿掉檢查"; scripts/no-check.sh '$IMG'; echo "[exit $?]"; exit 0'
echo "=== TERM：等開機時"
scripts/boot-bmc.sh $IMG > /tmp/o 2>&1 & P=$!; sleep 5; kill $P; t wait $P; pgrep qemu-system-arm; echo "pgrep $?"
echo "=== TERM：SSH 問到一半"
scripts/boot-bmc.sh $IMG > /tmp/o 2>&1 & P=$!; until grep -q login /tmp/o; do sleep 0.2; done; sleep 2; pgrep -a ssh | cut -c1-60; kill $P; t wait $P; pgrep qemu-system-arm; echo "pgrep $?"
echo "=== TERM：-- 後面的指令跑到一半"
scripts/boot-bmc.sh $IMG -- sleep 60 > /tmp/o 2>&1 & P=$!; until grep -q VERSION /tmp/o; do sleep 0.2; done; sleep 1; kill $P; t wait $P; pgrep qemu-system-arm; echo "pgrep $?"; pgrep -x sleep; cat /tmp/o
