# 官方的 Docker 流程，套件是 boot-counter
sudo apt-get update -qq; sudo apt-get install -y -qq python3-sh > /dev/null
R=$PWD; mkdir -p ~/ci && cd ~/ci
git clone -q https://github.com/openbmc/openbmc-build-scripts.git; git -C openbmc-build-scripts log -1 --format='%H %cd'
cp -r $R/boot-counter boot-counter; cp $R/.clang-format boot-counter/
cd boot-counter; git init -q; git add -A
git -c user.name='CI Runner' -c user.email=ci@example.com commit -q -m 'boot-counter: Import for the unit tests' -m 'The scripts of OpenBMC want one git repository per package.'
cd ..
export WORKSPACE=$PWD UNIT_TEST_PKG=boot-counter
date
NO_FORMAT_CODE=1 ./openbmc-build-scripts/run-unit-test-docker.sh > ~/unit.log 2>&1; echo "@@UNIT $?"; date
df -h / | tail -1; docker images
tail -400 ~/unit.log
IMG=$(docker images --format '{{.Repository}}:{{.Tag}}' | head -1); echo "@@IMG $IMG"
git -C boot-counter status --short | head
docker run --rm -u "$USER" -w $PWD -v $PWD:$PWD $IMG ./openbmc-build-scripts/scripts/format-code.sh $PWD/boot-counter; echo "@@FORMAT $?"
docker run --rm -u "$USER" $IMG bash -c 'g++ --version | head -1; clang-format --version; meson --version; cat /etc/os-release | head -3'
