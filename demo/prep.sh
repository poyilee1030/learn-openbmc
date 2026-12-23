# 在舊的 image 上，把 meta-learn 會放的檔案手動放到同樣的位置
Q=$(realpath $1); cp "$2" run.mtd
bmc() { sshpass -p 0penBmc ssh -p 2222 -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR -o ConnectTimeout=20 root@127.0.0.1 "$@"; }
$Q -M ast2600-evb -display none -monitor none -serial file:console.log -drive file=run.mtd,format=raw,if=mtd -net nic -net user,hostfwd=:127.0.0.1:2222-:22 &
P=$!; until grep -aq "login:" console.log 2>/dev/null || [ $SECONDS -gt 200 ]; do sleep 1; done
until bmc true; do sleep 1; done
D=/usr/share/entity-manager/configurations/learn-openbmc
bmc "mkdir -p $D; cat > $D/qemu-ast2600-evb.json" < meta-learn/recipes-phosphor/configuration/entity-manager/qemu-ast2600-evb.json
bmc "cat > /usr/share/phosphor-led-manager/led-group-config.json" < meta-learn/recipes-phosphor/leds/phosphor-led-manager/led-group-config.json
bmc 'ln -s /dev/null "/usr/lib/systemd/system/mapper-wait@-org-openbmc-control-power0.service"; sync'; sleep 3; kill $P; wait $P
bash demo/explore3.sh $1 run.mtd
