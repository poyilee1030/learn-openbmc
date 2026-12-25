# flaky.sh <幾支搶 CPU 的程式> <第幾份>：每一支測試跑十次，看哪一次紅
sudo apt-get update -qq; sudo apt-get install -y -qq git g++ gdb gdb-multiarch zstd sshpass squashfs-tools meson pkg-config libsystemd-dev libgtest-dev nlohmann-json3-dev python3-yaml python3-mako python3-inflection python3-jsonschema dbus strace stress > /dev/null
sed -n 's/^model name.*: /CPU: /p' /proc/cpuinfo | head -1
[ $1 = 0 ] || (stress -c $1 > /dev/null 2>&1 &)
n=0
for t in tests/test_*.py; do
  case $t in *step05*) p=4; N=3 ;; *step02*) p=4; N=6 ;; *) p=$((n++ % 4)); N=10 ;; esac
  [ $p = $2 ] || continue
  for i in $(seq $N); do
    s=$EPOCHREALTIME; python3 $t > /tmp/log 2>&1; c=$?
    echo "@@T $1 $t $i $c $(python3 -c "print(round($EPOCHREALTIME-$s,1))") $(grep -oP '^Ran \K\d+' /tmp/log)"
    [ $c = 0 ] || { echo "@@RED $t"; tail -60 /tmp/log; }
  done
done
