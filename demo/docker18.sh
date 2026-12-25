# 官方的 Docker 流程，套件是 bmcweb。$1 = patch 的目錄，$2 = 套幾個（0 = 原來的 master）
sudo apt-get update -qq; sudo apt-get install -y -qq python3-sh > /dev/null
mkdir -p ~/ci && cd ~/ci
git clone -q https://github.com/openbmc/openbmc-build-scripts.git; git -C openbmc-build-scripts log -1 --format='%H %cd'
git clone -q https://github.com/openbmc/bmcweb; cd bmcweb; git log -1 --format='%H %cd'
git config user.name "Your Name"; git config user.email you@example.com
for p in $(ls $1/00*.patch | head -n $2); do git am -q $p || exit 1; done; git log --oneline -3; cd ..
export WORKSPACE=$PWD UNIT_TEST_PKG=bmcweb
date; df -h / | tail -1
timeout 320m ./openbmc-build-scripts/run-unit-test-docker.sh > ~/unit.log 2>&1; echo "@@RESULT $?"; date; df -h / | tail -1
git -C bmcweb status --short | head; git -C bmcweb diff | head -60
grep -nE 'Unit test build|Executing docker|^Ok:|^Fail|^Expected|FAILED|No bugs|error:|Running|meson (setup|test|compile)|ERROR' ~/unit.log | tail -150
tail -120 ~/unit.log
