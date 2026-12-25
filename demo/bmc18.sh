# 用 bitbake 編兩份給 Romulus 的 bmcweb：今天的 master、加上 patch 的。快取是 Step 6 的
P=$1; W=~/bb; set -x
S=~/bmcweb; git clone -q https://github.com/openbmc/bmcweb $S; git -C $S log -1 --format='%H %cd'
git -C $S config user.name "Your Name"; git -C $S config user.email you@example.com
sed 's/^run bitbake obmc-phosphor-image .*/run bitbake -c cleansstate bmcweb; run bitbake bmcweb || give_up "bitbake"; exit 0/' -i scripts/build-image.sh
python3 - << 'PY'
p='scripts/build-image.sh'; s=open(p).read()
a='''if [ $MACHINE != romulus ]; then
    # openbmc 附的私鑰'''
assert a in s
s=s.replace(a,'''cat >> "$BUILD/conf/auto.conf" << END
INHERIT += "externalsrc"
EXTERNALSRC:pn-bmcweb = "$HOME/bmcweb"
RM_WORK_EXCLUDE += "bmcweb"
END
'''+a); open(p,'w').write(s)
PY
out() { for f in $W/openbmc/build/romulus/tmp/work/*/bmcweb/*/packages-split/bmcweb/usr/bin/bmcweb $W/openbmc/build/romulus/tmp/work/*/bmcweb/*/packages-split/bmcweb/usr/libexec/bmcweb*; do [ ! -f "$f" ] || { ls -la $f; file $f; cp $f ~/out/$1-$(basename $f); }; done; find $W/openbmc/build/romulus/tmp/work/*/bmcweb/*/packages-split/bmcweb -type f | head -40; }
mkdir -p ~/out; T0=$SECONDS
scripts/build-image.sh $W; tail -15 $W/romulus.log; echo "@@FIRST $((SECONDS-T0))"; out before
git -C $S am -q $P/00*.patch; git -C $S log --oneline -3
T0=$SECONDS; scripts/build-image.sh $W; tail -15 $W/romulus.log; echo "@@SECOND $((SECONDS-T0))"; out after
sha256sum ~/out/*
