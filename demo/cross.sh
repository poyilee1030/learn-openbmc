ls -l images
sudo dpkg --add-architecture armhf
ls /etc/apt/sources.list.d; cat /etc/apt/sources.list.d/*.sources | head -30; cat /etc/apt/apt-mirrors.txt
sudo sed -i '/^Types:/i Architectures: amd64' /etc/apt/sources.list.d/ubuntu.sources
printf 'Types: deb\nURIs: http://ports.ubuntu.com/ubuntu-ports\nSuites: noble noble-updates\nComponents: main universe\nArchitectures: armhf\nSigned-By: /usr/share/keyrings/ubuntu-archive-keyring.gpg\n' | sudo tee /etc/apt/sources.list.d/armhf.sources
time sudo apt-get update 2>&1 | tail -30
time sudo apt-get install -y -qq g++-arm-linux-gnueabihf libsystemd-dev:armhf nlohmann-json3-dev meson pkg-config git python3-yaml python3-mako python3-inflection python3-jsonschema qemu-system-arm sshpass jq ipmitool > /tmp/apt.log 2>&1 || tail -30 /tmp/apt.log
cat > /tmp/cross.ini <<'X'
[binaries]
c = 'arm-linux-gnueabihf-gcc'
cpp = 'arm-linux-gnueabihf-g++'
ar = 'arm-linux-gnueabihf-ar'
strip = 'arm-linux-gnueabihf-strip'
pkg-config = 'pkg-config'
[properties]
pkg_config_libdir = ['/usr/lib/arm-linux-gnueabihf/pkgconfig', '/usr/share/pkgconfig']
[host_machine]
system = 'linux'
cpu_family = 'arm'
cpu = 'armv7hf'
endian = 'little'
X
time meson setup build-bmc boot-counter --cross-file /tmp/cross.ini -Dtests=disabled --buildtype=debugoptimized -Ddefault_library=static 2>&1 | tail -60
time meson compile -C build-bmc 2>&1 | tail -30
file build-bmc/boot-counter; ls -l build-bmc/boot-counter
arm-linux-gnueabihf-strip -o bc build-bmc/boot-counter; ls -l bc; arm-linux-gnueabihf-readelf -d bc; arm-linux-gnueabihf-readelf -V bc | grep Name
cat > /tmp/in.sh <<'X'
b() { sshpass -p 0penBmc ssh -F /dev/null -p 2222 -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR root@127.0.0.1 "$@"; }
b 'ls -l /usr/bin/boot-counter /lib/ld* /usr/lib/libstdc++* /usr/lib/libsystemd*; mount; df; systemctl --failed; systemctl list-jobs; cat /etc/os-release'
time b 'cat > /usr/bin/boot-counter.new && chmod 755 /usr/bin/boot-counter.new && mv /usr/bin/boot-counter.new /usr/bin/boot-counter && ls -l /usr/bin/boot-counter' < bc
time b 'systemctl restart boot-counter; echo $?; systemctl status boot-counter --no-pager; N=io.github.poyilee1030.BootCounter; O=/io/github/poyilee1030/boot_counter; busctl get-property $N $O $N Count; busctl call $N $O $N Reset; busctl get-property $N $O $N Count; ls -l /proc/$(systemctl show -p MainPID --value boot-counter)/exe; sha256sum /usr/bin/boot-counter; cat /proc/$(systemctl show -p MainPID --value boot-counter)/status | grep VmRSS; journalctl -b -u boot-counter --no-pager | tail'
sha256sum bc
time curl -sk -u root:0penBmc https://127.0.0.1:2443/redfish/v1/Managers/bmc | jq -c '[.Id,.Status,.Oem]'
curl -sk -u root:0penBmc https://127.0.0.1:2443/redfish/v1/Systems/system | jq -c '[.Id,.PowerState,.Status]'
time ipmitool -C 17 -I lanplus -H 127.0.0.1 -p 2623 -U root -P 0penBmc power status
curl -sk -o /dev/null -w '%{http_code} %{content_type}\n' https://127.0.0.1:2443/
curl -sk -u root:0penBmc -o /dev/null -w '%{http_code}\n' https://127.0.0.1:2443/xyz/openbmc_project/
X
time scripts/boot-bmc.sh -M ast2600-evb images/learn-board.static.mtd -- bash /tmp/in.sh
