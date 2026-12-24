# 追蹤表：Redfish 欄位從哪個 daemon 來

每一列回答一個問題：Redfish 上的這個值，是 BMC 裡的哪一支程式給的。七個欄位來自七支不同的程式。

- **怎麼讀：** service 是那支程式在 D-Bus 上的名字，object path 是它管的哪一個東西，interface 和 property 是那個東西的哪一個值。
- **怎麼確認：** BMC 開著時執行 `tools/redfish-trace -v`。它會錄下 bmcweb 去 D-Bus 問了誰、聽到什麼，換算後和 Redfish 說的比對，並印出可以貼到 BMC 上執行的指令。
- **表上沒有的欄位：** 執行 `tools/redfish-trace /redfish/v1/...`，看 bmcweb 為了那一頁問了誰。
- **行號：** 是 bmcweb `7a92009` 的，Romulus `3.2.0-dev-412-g851a1c4d56` 用的就是這一版。

| Redfish 欄位 | 哪一頁 | service | object path | interface | property | 換算 | bmcweb 的哪一行 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `PowerState` | `/redfish/v1/Systems/system` | `xyz.openbmc_project.State.Host` | `/xyz/openbmc_project/state/host0` | `xyz.openbmc_project.State.Host` | `CurrentHostState` | 狀態換成 On、Off、PoweringOn、PoweringOff | [systems.hpp:462](https://github.com/openbmc/bmcweb/blob/7a92009195313a4d73a78f04f9aba1711bf91093/redfish-core/lib/systems.hpp#L462) |
| `PowerState` | `/redfish/v1/Chassis/chassis` | `xyz.openbmc_project.State.Chassis` | `/xyz/openbmc_project/state/chassis0` | `xyz.openbmc_project.State.Chassis` | `CurrentPowerState` | 同上 | [chassis.hpp:219](https://github.com/openbmc/bmcweb/blob/7a92009195313a4d73a78f04f9aba1711bf91093/redfish-core/lib/chassis.hpp#L219) |
| `LastResetTime` | `/redfish/v1/Managers/bmc` | `xyz.openbmc_project.State.BMC` | `/xyz/openbmc_project/state/bmc0` | `xyz.openbmc_project.State.BMC` | `LastRebootTime` | 毫秒換成日期，不滿一秒的捨去 | [managers.hpp:357](https://github.com/openbmc/bmcweb/blob/7a92009195313a4d73a78f04f9aba1711bf91093/redfish-core/lib/managers.hpp#L357) |
| `PowerRestorePolicy` | `/redfish/v1/Systems/system` | `xyz.openbmc_project.Settings` | `/xyz/openbmc_project/control/host0/power_restore_policy` | `xyz.openbmc_project.Control.Power.RestorePolicy` | `PowerRestorePolicy` | Restore 換成 LastState，None 換成 AlwaysOff | [systems.hpp:1328](https://github.com/openbmc/bmcweb/blob/7a92009195313a4d73a78f04f9aba1711bf91093/redfish-core/lib/systems.hpp#L1328) |
| `MinPasswordLength` | `/redfish/v1/AccountService` | `xyz.openbmc_project.User.Manager` | `/xyz/openbmc_project/user` | `xyz.openbmc_project.User.AccountPolicy` | `MinPasswordLength` | 不用換 | [account_service.hpp:1451](https://github.com/openbmc/bmcweb/blob/7a92009195313a4d73a78f04f9aba1711bf91093/redfish-core/lib/account_service.hpp#L1451) |
| `MACAddress` | `/redfish/v1/Managers/bmc/EthernetInterfaces/eth0` | `xyz.openbmc_project.Network` | `/xyz/openbmc_project/network/eth0` | `xyz.openbmc_project.Network.MACAddress` | `MACAddress` | 不用換 | [ethernet.hpp:245](https://github.com/openbmc/bmcweb/blob/7a92009195313a4d73a78f04f9aba1711bf91093/redfish-core/lib/ethernet.hpp#L245) |
| `Version` | `/redfish/v1/UpdateService/FirmwareInventory/{id}` | `xyz.openbmc_project.Software.BMC.Updater` | `/xyz/openbmc_project/software/{id}` | `xyz.openbmc_project.Software.Version` | `Version` | 不用換 | [update_service.hpp:1386](https://github.com/openbmc/bmcweb/blob/7a92009195313a4d73a78f04f9aba1711bf91093/redfish-core/lib/update_service.hpp#L1386) |

`{id}` 是韌體的編號，每個 image 不同，從 `/redfish/v1/UpdateService/FirmwareInventory` 的清單取得。

## 換一塊板子，有兩格會不同

表上寫的是 Romulus。工具會自己認，所以 `tools/redfish-trace -v` 在 `ast2600-evb` 和 `learn-board` 上也能用：

- **機殼的名稱：** Romulus 是固定的 `chassis`。用 entity-manager 的板子，名稱來自 EEPROM 或 JSON，例如 `QEMU_Board`。工具在 `/redfish/v1/Chassis/chassis` 問到 404 時，改用清單裡的那一個。
- **給韌體版本的程式：** Romulus 是 `xyz.openbmc_project.Software.BMC.Updater`，`ast2600-evb` 是 `xyz.openbmc_project.Software.Manager`。object path、interface 和 property 都一樣。

## 不是從 daemon 來的欄位

有些欄位在 D-Bus 上找不到人給，因為 bmcweb 自己就有答案：

| Redfish 欄位 | 從哪裡來 | bmcweb 的哪一行 |
| --- | --- | --- |
| Managers/bmc 的 `DateTime` | BMC 的系統時鐘 | [managers.hpp:788](https://github.com/openbmc/bmcweb/blob/7a92009195313a4d73a78f04f9aba1711bf91093/redfish-core/lib/managers.hpp#L788) |
| Managers/bmc 的 `PowerState` | 寫死的 `On`：BMC 會回答，就代表它開著 | [managers.hpp:741](https://github.com/openbmc/bmcweb/blob/7a92009195313a4d73a78f04f9aba1711bf91093/redfish-core/lib/managers.hpp#L741) |
| NetworkProtocol 的 `HostName` | Linux 的 `gethostname()`。EthernetInterfaces 的 `HostName` 卻是問 D-Bus | [network_protocol.hpp:218](https://github.com/openbmc/bmcweb/blob/7a92009195313a4d73a78f04f9aba1711bf91093/redfish-core/lib/network_protocol.hpp#L218) |
| EventLog 的 `Entries` | `/var/log/` 底下 `redfish` 開頭的檔案。這台 Romulus 沒有這種檔案，所以永遠是空的 | [eventlog_utils.hpp:173](https://github.com/openbmc/bmcweb/blob/7a92009195313a4d73a78f04f9aba1711bf91093/redfish-core/include/utils/eventlog_utils.hpp#L173) |

第一張表由 `tools/redfish-trace --table` 產生，測試會比對兩邊是否相同。要改就改工具裡的 `FIELDS`。
