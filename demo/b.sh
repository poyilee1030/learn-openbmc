. demo/lib.sh
O=xyz.openbmc_project
h assoc; bmc "busctl tree --list $O.ObjectMapper | head -n 60; busctl get-property $O.ObjectMapper $(printf /xyz/openbmc_project/inventory/system/chassis/all_sensors) $O.Association endpoints"
h fans; for s in fan_tach/fan0 voltage/vbat; do bmc "S=\$(mapper get-service /xyz/openbmc_project/sensors/$s); echo \$S; busctl introspect \$S /xyz/openbmc_project/sensors/$s | grep -E 'interface|Value|Assoc'"; done
h sizes; rf /redfish/v1/Systems/system | wc -c
h introspect; bmc "busctl introspect $O.Settings /xyz/openbmc_project/control/host0/power_restore_policy; busctl status $O.State.Host | head -n 12"
h activation; bmc "busctl list --activatable | cut -c1-80"
h versions; bmc "systemctl --version | head -n 1; strings /usr/bin/bmcweb 2>/dev/null | head -n 1"
h poweron; OUT=t.json; mon "--json=short --match=\"type='signal',member='PropertiesChanged',path='/xyz/openbmc_project/state/chassis0'\""; bmc "time obmcutil chassison; echo rc \$?"; sleep 25; monstop; jq -c '[."timestamp-realtime",.payload.data[1]]' t.json
