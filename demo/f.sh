# old image + the new JSON, then the real acceptance script
cd repo; Q=$1; cp ../image/evb-learn.static.mtd run.mtd; . ../demo/lib.sh
cat > put.sh <<'P'
. ../demo/lib.sh
bmc "cat > $F; systemctl stop $E; rm -f $C1; sync" < meta-learn/recipes-phosphor/configuration/entity-manager/qemu-ast2600-evb.json; sleep 3
P
scripts/boot-bmc.sh -k -M ast2600-evb -q $Q run.mtd -- bash put.sh
time scripts/accept-step09.sh $Q run.mtd
