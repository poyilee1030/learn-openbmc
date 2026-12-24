. demo/lib.sh
R=/usr/share/entity-manager/configurations/learn-openbmc/qemu-ast2600-evb.json
burn() { timeout 60 sshpass -p 0penBmc ssh -F /dev/null -p 2222 -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR -o PubkeyAuthentication=no root@127.0.0.1 "cat > $D/7-0050/eeprom && busctl call xyz.openbmc_project.FruDevice /xyz/openbmc_project/FruDevice xyz.openbmc_project.FruDeviceManager ReScan" < $1; echo "burn $1 [$?]"; }
tools/fru -o /tmp/right; tools/fru -o /tmp/other BOARD_PRODUCT_NAME='Other Board'
back() { sleep 40; for i in {1..60}; do b 'test ! -e /run/mark && obmcutil state' | grep -q BMCState.Ready && return; sleep 3; done; }
who() { b "cd $D; for d in i2c-8/of_node/*@4d; do echo \"DT: \$d\"; done; if [ -e 8-004d ]; then cat 8-004d/name; cat 8-004d/of_node/compatible; echo; cat 8-004d/hwmon/hwmon*/temp1_input; else echo no 8-004d; fi; busctl get-property xyz.openbmc_project.HwmonTempSensor /xyz/openbmc_project/sensors/temperature/QEMU_Temp xyz.openbmc_project.Sensor.Value Value"; }
