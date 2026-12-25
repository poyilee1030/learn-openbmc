sudo apt-get update -qq; sudo apt-get install -y -qq g++-arm-linux-gnueabihf git g++ meson pkg-config libsystemd-dev nlohmann-json3-dev python3-yaml python3-mako python3-inflection python3-jsonschema qemu-system-arm sshpass squashfs-tools zstd > /dev/null
echo "@@ROMULUS"
wget -nv "https://jenkins.openbmc.org/job/latest-master/label=docker-builder,target=romulus/lastSuccessfulBuild/artifact/openbmc/build/tmp/deploy/images/romulus/obmc-phosphor-image-romulus.static.mtd" -O r.mtd
O=$(grep -obUaP 'hsqs' r.mtd | tail -1 | cut -d: -f1); dd if=r.mtd bs=1M iflag=skip_bytes skip=$O of=r.sq status=none; unsquashfs -n -q -d rr r.sq usr/bin/busctl usr/bin/obmcutil lib 'usr/lib/libstdc++*' > /dev/null 2>&1; ls rr/lib | grep '^ld'; readelf -l rr/usr/bin/busctl | grep interp; readelf -A rr/usr/bin/busctl | grep 'CPU_arch\|FP_arch\|VFP'
sed -i 's|/proc/sys/kernel/random/boot_id|/etc/machine-id|' boot-counter/src/main.cpp; git diff --stat
scripts/cross-build.sh wrong 2>/dev/null
cat > in.sh <<'X'
b() { sshpass -p 0penBmc ssh -F /dev/null -p 2222 -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR -o ConnectTimeout=10 root@127.0.0.1 "$@"; }
N=io.github.poyilee1030.BootCounter; c() { b "busctl get-property $N /io/github/poyilee1030/boot_counter $N Count; cat /var/lib/boot-counter/count; cat /etc/machine-id /proc/sys/kernel/random/boot_id"; }
up() { sleep 40; until b obmcutil state 2>/dev/null | grep -q BMCState.Ready; do sleep 3; done; }
echo "@@BUSY"; b 'cat /bin/true > /usr/bin/boot-counter; echo $?; ls -l /usr/bin/boot-counter'
b 'strings -a /usr/lib/libstdc++.so.6 2>/dev/null | grep "GCC: " | head -2'
echo "@@FIRST"; c
b 'cat > /usr/bin/x && chmod 755 /usr/bin/x && mv /usr/bin/x /usr/bin/boot-counter && sync' < wrong/boot-counter
b reboot; up; echo "@@REBOOT1"; c
b reboot; up; echo "@@REBOOT2"; c
b 'cat /usr/lib/libstdc++.so.6' > lib.so; readelf -p .comment lib.so
X
scripts/boot-bmc.sh -M ast2600-evb ../images/learn-board.static.mtd -- bash in.sh
