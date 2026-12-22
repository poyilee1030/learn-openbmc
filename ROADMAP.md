# OpenBMC 自學路線圖

先在 QEMU 裡開一台 BMC，再由外往內學：Redfish、D-Bus、Yocto、自己的 daemon、感測器，最後到 device tree 和移植。全程不需要買硬體。

- **適合誰：** 會用 Linux、寫過經典 C++，但沒碰過 OpenBMC 的人。有 Qt 經驗會更快上手 D-Bus。
- **查證日期：** 2026-12-22，對照 `openbmc/docs` 的 `29c25ef` 和 `openbmc/openbmc` 的 `6a1fa23`。
- **還沒實測：** 指令來自官方文件和原始碼，撰寫時沒有實際執行。標了「⚠️ 未實測」的練習是從原始碼推出來的，官方沒有現成教學。

## 路線總覽

照順序走，過了「過關標準」再往下。階段 3 可以和階段 2、4 並行。階段 0 到 3 不需要自己編譯 image。

| 階段 | 學會什麼 | 先完成 | 什麼情況可以跳過 |
| --- | --- | --- | --- |
| [0 開機](#階段-0開一台-bmc) | 在 QEMU 開一台 BMC | 無 | 不建議跳過 |
| [1 從外面看](#階段-1從外面看-bmc) | BMC 做什麼、Redfish 和 IPMI | 0 | 用過 Redfish 和 `ipmitool` |
| [2 D-Bus 與 systemd](#階段-2d-bus-與-systemd) | 用 `busctl` 找到資料的來源 | 1 | 寫過 D-Bus service |
| [3 現代 C++](#階段-3現代-c) | 看懂 C++23 風格的 daemon | 無 | 平常就寫 C++17 以上 |
| [4 Yocto 與 BitBake](#階段-4yocto-與-bitbake) | 自己編 image，用 `devtool` 改程式 | 0 | 維護過 Yocto layer |
| [5 自己的 daemon](#階段-5寫自己的-daemon) | 從 YAML 介面寫到開機自動啟動 | 2、3、4 | 不建議跳過 |
| [6 感測器](#階段-6感測器) | 從 kernel 驅動一路通到 Redfish | 5 | 不建議跳過 |
| [7 底層與移植](#階段-7底層與移植) | U-Boot、kernel、device tree、新機型 | 4、6 | 做過 Linux BSP |
| [8 除錯與貢獻](#階段-8除錯與貢獻) | 單元測試、gdb、Gerrit | 5 | 只想自學時可以跳過 Gerrit |

## 開始前：電腦要準備什麼

階段 0 到 3 用一般的 Linux 筆電就夠。階段 4 開始需要較多資源和管理者權限。

| 哪一步 | 需要什麼 |
| --- | --- |
| 階段 0 | 執行從網路下載的 `qemu-system-arm`，不需要管理者權限 |
| 階段 4 | `sudo apt install` 安裝編譯工具 |
| 階段 4，Ubuntu 24.04 | 關閉 AppArmor 對 user namespace 的限制，**會降低整台電腦的防護** |
| 階段 4 | OpenBMC 文件建議至少 8 threads、16 GB 記憶體、200 GB 磁碟 |
| 階段 8 | Docker，用來在本機跑 CI |

Yocto 6.1 手冊的建議更高：編一般的 `core-image-sato` 要 32 GB 記憶體、16 核心、140 GB 磁碟。低於這個規格會比較慢，但不一定編不過。

**如果電腦由公司或學校管理：** 改安全設定、裝軟體、佔用大量磁碟前，先問管理單位。也可以在 VM 或 build server 編譯，再把 `.static.mtd` 複製回來用 QEMU 跑。

來源：[Development Environment](https://github.com/openbmc/docs/blob/master/development/dev-environment.md)、[Yocto System Requirements](https://docs.yoctoproject.org/ref-manual/system-requirements.html)

---

## 階段 0：開一台 BMC

**目標：** 看到 OpenBMC 真的開機。不用編譯，也不用 `sudo`。

**動手做**

1. 下載官方 CI 編好的 QEMU 和 Romulus image：

   ```bash
   mkdir -p ~/openbmc-lab && cd ~/openbmc-lab
   wget https://jenkins.openbmc.org/job/latest-qemu-x86/lastSuccessfulBuild/artifact/qemu/build/qemu-system-arm
   wget "https://jenkins.openbmc.org/job/latest-master/label=docker-builder,target=romulus/lastSuccessfulBuild/artifact/openbmc/build/tmp/deploy/images/romulus/obmc-phosphor-image-romulus.static.mtd"
   chmod u+x qemu-system-arm
   cp obmc-phosphor-image-romulus.static.mtd romulus.mtd
   ```

   最後的 `cp` 是留一份乾淨的備份，因為 QEMU 會把變更寫回 image。

2. 開機：

   ```bash
   ./qemu-system-arm -m 256 -M romulus-bmc -nographic \
     -drive file=./romulus.mtd,format=raw,if=mtd \
     -net nic \
     -net user,hostfwd=:127.0.0.1:2222-:22,hostfwd=:127.0.0.1:2443-:443,hostfwd=udp:127.0.0.1:2623-:623,hostname=qemu
   ```

3. 用 `root` / `0penBmc` 登入（第一個字元是數字 0），執行 `obmcutil state`。
4. 離開 QEMU：先按 `Ctrl+a`，放開後按 `x`。

**過關標準**

- [ ] `CurrentBMCState` 顯示 `...BMCState.Ready`。剛開機時服務還在啟動，等一下再查一次。

**卡住時**

- QEMU 說缺少 `.so` 檔：官方是在 Ubuntu 22.04 容器裡編這支程式的，會用到 `libslirp0`、`libpixman-1-0` 這類函式庫，需要用 `sudo apt install` 補裝。
- 下載失敗：上面兩個網址抄自官方文件，但撰寫時連不上 Jenkins，沒能確認檔案還在。請從 [Development Environment](https://github.com/openbmc/docs/blob/master/development/dev-environment.md) 找最新的連結。

來源：[Development Environment](https://github.com/openbmc/docs/blob/master/development/dev-environment.md)、[qemu-build.sh](https://github.com/openbmc/openbmc-build-scripts/blob/master/qemu-build.sh)

---

## 階段 1：從外面看 BMC

**目標：** 說得出 BMC 做什麼，並用 Redfish 和 IPMI 各查一次狀態。

BMC 是伺服器主機板上的一顆獨立小電腦，主機關機時也能從網路遙控電源、看溫度、更新韌體。OpenBMC 是跑在它上面的開源 Linux 發行版。

**讀什麼**

- [OpenBMC README](https://github.com/openbmc/openbmc/blob/master/README.md)：專案用了哪些技術、有哪些功能
- [Interface overview](https://github.com/openbmc/docs/blob/master/architecture/interface-overview.md)：BMC 對外開了哪些介面和 port
- [Glossary](https://github.com/openbmc/docs/blob/master/glossary.md)：先掃過一次，之後當字典查
- [Redfish cheat sheet](https://github.com/openbmc/docs/blob/master/REDFISH-cheatsheet.md)、[ipmitool cheat sheet](https://github.com/openbmc/docs/blob/master/IPMITOOL-cheatsheet.md)
- [DMTF Redfish](https://www.dmtf.org/standards/redfish)：規格、Redfish School 簡報和範例資料

**動手做**（在開 QEMU 的那台電腦上，另開一個終端機）

```bash
# 不用登入就能看的入口
curl -k https://127.0.0.1:2443/redfish/v1

# 用 basic auth 看 BMC 本身和它管理的主機
curl -k -u root:0penBmc https://127.0.0.1:2443/redfish/v1/Managers/bmc
curl -k -u root:0penBmc https://127.0.0.1:2443/redfish/v1/Systems/system

# 同一件事改用 IPMI 問（需要先安裝 ipmitool）
ipmitool -C 17 -I lanplus -H 127.0.0.1 -p 2623 -U root -P 0penBmc power status
```

接著從 `/redfish/v1` 開始，只靠回應裡的 `@odata.id` 連結走到 `Managers/bmc`。

**過關標準**

- [ ] 不看筆記，說出 Redfish 和 IPMI 都能做到的三件事
- [ ] 說得出 `Systems` 和 `Managers` 的差別

---

## 階段 2：D-Bus 與 systemd

**目標：** 看到任何一筆 Redfish 資料，都能找出它來自哪個 daemon。這是 OpenBMC 最核心的觀念：小 daemon 各做一件事，彼此用 D-Bus 溝通。

**讀什麼**

- [D-Bus Tutorial](https://dbus.freedesktop.org/doc/dbus-tutorial.html)：bus name、object、interface、method、signal
- [busctl 手冊](https://www.freedesktop.org/software/systemd/man/latest/busctl.html)：`tree`、`introspect`、`get-property`、`monitor`
- [ObjectMapper](https://github.com/openbmc/docs/blob/master/architecture/object-mapper.md)：OpenBMC 用它回答「哪個 service 提供這個 object」
- [OpenBMC & Systemd](https://github.com/openbmc/docs/blob/master/architecture/openbmc-systemd.md)：開機和電源流程怎麼用 target 串起來

**有 Qt 經驗的話，可以這樣對照**

| Qt | OpenBMC |
| --- | --- |
| `Q_PROPERTY` 和 `NOTIFY` | D-Bus property 和 `PropertiesChanged` signal |
| public slot | D-Bus method |
| signal | D-Bus signal |
| `moc` 產生程式碼 | `sdbus++` 從 YAML 產生程式碼 |
| Qt event loop | `sd-event` 或 `boost::asio` |

最大的差別是 D-Bus 會跨 process：每次呼叫都可能失敗、逾時，或對方根本還沒啟動。Qt 自己的 [D-Bus adaptor](https://doc.qt.io/qt-6/usingadaptors.html) 就是把 slot、signal 和 property 放上 D-Bus，可以拿來當橋梁。

**動手做**（在 QEMU 裡的 BMC 上）

```bash
busctl list | grep xyz.openbmc_project
busctl tree xyz.openbmc_project.State.BMC
busctl introspect xyz.openbmc_project.State.BMC /xyz/openbmc_project/state/bmc0
busctl get-property xyz.openbmc_project.State.BMC /xyz/openbmc_project/state/bmc0 \
  xyz.openbmc_project.State.BMC LastRebootTime

systemctl status xyz.openbmc_project.State.BMC.service
systemctl cat obmc-host-start@0.target
```

把 `LastRebootTime` 和階段 1 看到的 `Managers/bmc` 裡的 `LastResetTime` 對起來，再去 [managers.hpp](https://github.com/openbmc/bmcweb/blob/master/redfish-core/lib/managers.hpp) 找出 bmcweb 讀這個 property 的那一行。

**過關標準**

- [ ] 任選另一個 Redfish 欄位，寫出它的 service、object path、interface 和 property
- [ ] 說得出 `busctl monitor` 和重複執行 `get-property` 的差別

---

## 階段 3：現代 C++

**目標：** 看得懂 OpenBMC daemon 的寫法。專案規定用 C++23 編譯，和經典 C++ 差很多。

**讀什麼**

- 《Effective Modern C++》：OpenBMC 的 [C++ 風格指南](https://github.com/openbmc/docs/blob/master/cpp-style-and-conventions.md) 特別推薦給從 C++11 以前過來的人
- [C++ Core Guidelines](https://isocpp.github.io/CppCoreGuidelines/CppCoreGuidelines)：先看 R（資源管理）、F（函式）、E（錯誤處理）三章
- [Anti-patterns](https://github.com/openbmc/docs/blob/master/anti-patterns.md)：OpenBMC review 時常被退回的寫法

**照這個順序補**

1. RAII、move、`std::unique_ptr`
2. lambda 和 capture 的生命週期，非同步程式最常錯在這裡
3. `std::optional`、`std::variant`、`std::string_view`、structured binding
4. `auto`、range-based `for`、`constexpr`、基本的 template
5. 非同步：先懂 `boost::asio` 的 callback，再看 coroutine（`co_await`）

**動手做**

1. 找一支自己以前寫的小程式，用上面的 1 到 3 改寫，做到沒有任何 `new` 和 `delete`。
2. 讀 sdbusplus 的 [calculator-server.cpp](https://github.com/openbmc/sdbusplus/blob/master/example/calculator-server.cpp)，對照產生它的 [Calculator.interface.yaml](https://github.com/openbmc/sdbusplus/blob/master/include/yaml/net/poettering/Calculator.interface.yaml)。

**過關標準**

- [ ] 能逐行說明 `calculator-server.cpp`，包括 `Calculator_inherit` 從哪裡來
- [ ] 說得出 lambda 用 `[this]` 或 `[&]` 做非同步 callback 時，什麼情況會出事

---

## 階段 4：Yocto 與 BitBake

**目標：** 自己編出 image，改一支程式，並在 QEMU 看到改動。

**讀什麼**

- [Yocto Project Concepts](https://docs.yoctoproject.org/overview-manual/concepts.html)：recipe、layer、task、shared state
- [Bootlin Yocto 教材](https://bootlin.com/doc/training/yocto/yocto-slides.pdf)：先看 basics 和 layers 的章節，其他用到再查
- [Development Environment](https://github.com/openbmc/docs/blob/master/development/dev-environment.md)、[Hello World using devtool](https://github.com/openbmc/docs/blob/master/development/devtool-hello-world.md)

**動手做**

1. 安裝編譯工具（Ubuntu，套件清單來自 OpenBMC README）：

   ```bash
   sudo apt install git gcc g++ make file wget \
       gawk diffstat bzip2 cpio chrpath zstd lz4 bzip2
   ```

2. **只有 Ubuntu 24.04 需要：** 不做這一步，BitBake 會出現 `PermissionError: [Errno 1] Operation not permitted` 或 `User namespaces are not usable by BitBake`。

   ```bash
   echo 'kernel.apparmor_restrict_unprivileged_userns = 0' | \
       sudo tee /etc/sysctl.d/99-bitbake.conf
   sudo sysctl -p /etc/sysctl.d/99-bitbake.conf
   ```

   這會對整台電腦生效。不再編譯時可以還原：

   ```bash
   sudo rm /etc/sysctl.d/99-bitbake.conf
   sudo sysctl -w kernel.apparmor_restrict_unprivileged_userns=1
   ```

3. 編 Romulus。官方估計第一次要 30 到 120 分鐘，看硬體而定：

   ```bash
   git clone https://github.com/openbmc/openbmc.git
   cd openbmc
   . setup romulus
   bitbake obmc-phosphor-image
   ```

   `setup` 會把你帶進 `build/romulus`，image 在它底下的 `tmp/deploy/images/romulus/`。

4. 照 Hello World 教學，用 `devtool modify phosphor-state-manager` 加一行輸出，再重編、開機。
5. 用 `bitbake -e phosphor-state-manager | grep ^SRC_URI=` 看一個變數展開後的值，再回 `meta-phosphor` 找出它定義在哪個 recipe。

**過關標準**

- [ ] 用自己編的 image 開機，`journalctl | grep "Hello World"` 找得到自己的訊息
- [ ] 說得出 recipe、`.bbappend`、layer 和 machine 各自負責什麼

---

## 階段 5：寫自己的 daemon

**目標：** 從零寫一支 OpenBMC 風格的 daemon，開機自動啟動，能用 `busctl` 操作。

**讀什麼**

- [sdbusplus README](https://github.com/openbmc/sdbusplus/blob/master/README.md) 和 [interface YAML 格式](https://github.com/openbmc/sdbusplus/blob/master/docs/yaml/interface.md)
- [phosphor-dbus-interfaces](https://github.com/openbmc/phosphor-dbus-interfaces)：先看現有介面怎麼設計
- [dbus-sensors 的 recipe](https://github.com/openbmc/openbmc/blob/master/meta-phosphor/recipes-phosphor/sensors/dbus-sensors_git.bb)：Meson 加 systemd 的實際例子

**動手做：開機計數器**（⚠️ 未實測，自訂的練習題）

1. 寫 YAML 介面：property `Count`、method `Reset`、signal `Cleared`。可以從 `Calculator.interface.yaml` 改起。
2. 用 sdbusplus 實作 server，把次數存在 `/var/lib` 底下，每次開機加一。
3. 寫 systemd unit，`Type=dbus` 並填好 `BusName`。
4. 用 `bitbake-layers create-layer` 建自己的 layer，寫 recipe，再用 `bitbake-layers add-layer` 加進來。
5. 在 `conf/local.conf` 加上 `IMAGE_INSTALL:append = " 你的套件名稱"`（引號後的空格不能省），重編後開機。

在 Ubuntu 24.04 上直接編 sdbusplus 可能遇到編譯器或相依套件太舊的問題，這點沒有查證到。遇到時改用 `devtool` 編，用的就是 Yocto 自己的工具鏈。

**過關標準**

- [ ] 重開機兩次，`busctl get-property` 讀到的 `Count` 有增加
- [ ] 呼叫 `Reset` 時，另一個終端機的 `busctl monitor` 看得到 signal
- [ ] 刻意 `kill` 掉 daemon，systemd 會把它拉回來

---

## 階段 6：感測器

**目標：** 弄懂一個溫度值怎麼從 I2C 晶片走到 Redfish 和網頁。

資料流是：硬體 → kernel hwmon → dbus-sensors → D-Bus → bmcweb → Redfish 和 Web UI。entity-manager 負責用 JSON 描述板子上有什麼，dbus-sensors 看到描述後才去讀。

**讀什麼**

- [Sensor architecture](https://github.com/openbmc/docs/blob/master/architecture/sensor-architecture.md)：說明的是較早的 phosphor-hwmon，但 D-Bus 上的樣子大致相同
- [entity-manager README](https://github.com/openbmc/entity-manager/blob/master/README.md) 和 [My First Sensors](https://github.com/openbmc/entity-manager/blob/master/docs/my_first_sensors.md)
- [Probe grammar](https://github.com/openbmc/entity-manager/blob/master/docs/probe_grammar.md)
- [dbus-sensors README](https://github.com/openbmc/dbus-sensors/blob/master/README.md)

**動手做：在 QEMU 改溫度，看它一路傳到 Redfish**（⚠️ 未實測，從原始碼推出來的）

這裡換用 `evb-ast2600`，因為 QEMU 和 kernel device tree 都在它的 I2C bus 8、位址 `0x4d` 放了一顆溫度感測器。它的 image 也有 Web UI，Romulus 沒有。

1. 在 `openbmc` 目錄執行 `. setup evb-ast2600`，在 `conf/local.conf` 加上這兩行，再編 `obmc-phosphor-image`：

   ```bash
   VIRTUAL-RUNTIME_obmc-sensors-hwmon = "dbus-sensors"
   VIRTUAL-RUNTIME_obmc-inventory-manager = "entity-manager"
   ```

2. 開機：

   ```bash
   cp tmp/deploy/images/evb-ast2600/obmc-phosphor-image-evb-ast2600.static.mtd ~/openbmc-lab/evb.mtd
   cd ~/openbmc-lab
   ./qemu-system-arm -M ast2600-evb -nographic \
     -drive file=./evb.mtd,format=raw,if=mtd \
     -net nic \
     -net user,hostfwd=:127.0.0.1:2222-:22,hostfwd=:127.0.0.1:2443-:443,hostname=qemu
   ```

3. 在 BMC 上先確認 kernel 看得到它：`cat /sys/bus/i2c/devices/8-004d/hwmon/hwmon*/temp1_input`。
4. 建立 `/etc/entity-manager/configurations/qemu.json`（目錄不存在就先 `mkdir -p`）：

   ```json
   {
     "Exposes": [
       {
         "Address": "0x4d",
         "Bus": 8,
         "Name": "QEMU Temp",
         "Type": "TMP75"
       }
     ],
     "Name": "QEMU Board",
     "Probe": "TRUE",
     "Type": "Board"
   }
   ```

5. 執行 `systemctl restart xyz.openbmc_project.EntityManager.service`，再看 D-Bus：

   ```bash
   busctl tree xyz.openbmc_project.HwmonTempSensor
   busctl get-property xyz.openbmc_project.HwmonTempSensor \
     /xyz/openbmc_project/sensors/temperature/QEMU_Temp \
     xyz.openbmc_project.Sensor.Value Value
   ```

6. 按 `Ctrl+a` 再按 `c` 進 QEMU monitor，用 `info qom-tree` 找出 `tmp105` 的路徑，然後改溫度，單位是千分之一度：

   ```text
   qom-set <tmp105 的路徑> temperature 42000
   ```

   再按一次 `Ctrl+a`、`c` 回到 BMC。

7. 從 Redfish 的 `Chassis` 走到 `Sensors` 找到同一個值，再用瀏覽器開 `https://127.0.0.1:2443` 看 Web UI。憑證是自簽的，瀏覽器會警告。

**過關標準**

- [ ] 改了 QEMU 的溫度後，sysfs、D-Bus 和 Redfish 三個地方都看得到新的值
- [ ] 在 JSON 加上 threshold，讓溫度超過時 D-Bus 上的警告 property 變成 `true`

---

## 階段 7：底層與移植

**目標：** 知道從通電到 systemd 之間發生什麼事，並加出一個自己的 machine。

**讀什麼**

- [Bootlin Embedded Linux 教材](https://bootlin.com/doc/training/embedded-linux/embedded-linux-slides.pdf)：bootloader、kernel、device tree、root filesystem 四章
- [Linux and the Devicetree](https://docs.kernel.org/devicetree/usage-model.html)：kernel 怎麼用 device tree
- [Flash layout](https://github.com/openbmc/docs/blob/master/architecture/code-update/flash-layout.md)：唯讀的 squashfs 加上可寫的 overlay
- [Kernel development](https://github.com/openbmc/docs/blob/master/kernel-development.md)：OpenBMC 的 upstream first 原則
- [QEMU 的 Aspeed 機型](https://www.qemu.org/docs/master/system/arm/aspeed.html)：哪些板子可以模擬
- [Add a New System](https://github.com/openbmc/docs/blob/master/development/add-new-system.md)：官方已不再維護，看概念就好，語法和 kernel 版本都舊了

**動手做**（⚠️ 未實測，從原始碼推出來的）

1. **看開機 log：** 存下 `evb-ast2600` 從通電到登入的完整輸出，標出 SPL、U-Boot、kernel、initramfs、systemd 各從哪一行開始。
2. **改 device tree：**
   - 先移走階段 6 的 `qemu.json`，不然 dbus-sensors 會自己把裝置加回來。
   - 用 `devtool modify linux-aspeed` 取出 kernel，在 `aspeed-ast2600-evb.dts` 刪掉 `lm75@4d` 節點，重編後開機，確認 sysfs 裡的感測器消失。
   - 執行 `echo lm75 0x4d > /sys/bus/i2c/devices/i2c-8/new_device`，手動把它加回來。
3. **加一個新 machine：** 複製 `meta-evb/meta-evb-aspeed/meta-evb-ast2600`，改名成自己的 layer，再改這幾處：
   - `conf/machine/` 裡的檔名
   - `conf/layer.conf` 裡的 layer 名稱
   - `conf/templates/default/` 裡 `bblayers.conf.sample` 的路徑和 `local.conf.sample` 的 `MACHINE`

   最後執行 `. setup <新名稱>` 編譯，仍用 `-M ast2600-evb` 開機。

**過關標準**

- [ ] 登入畫面顯示自己的 machine 名稱
- [ ] 說得出 device tree 和 entity-manager 都在描述硬體，各自該放什麼

---

## 階段 8：除錯與貢獻

**目標：** 能自己查出 daemon 為什麼壞掉，並把修正送回社群。

**讀什麼**

- [Local CI build](https://github.com/openbmc/docs/blob/master/testing/local-ci-build.md)：用 Docker 跑和官方一樣的檢查
- [OpenBMC cheatsheet](https://github.com/openbmc/docs/blob/master/cheatsheet.md)：SDK、gdb、core dump、build log 在哪裡
- [Andrew Jeffery 的開發流程筆記](https://amboar.github.io/notes/2022/01/13/openbmc-development-workflow.html)（2022 年）：`devtool` 搭配 gdb 的實際流程
- [CONTRIBUTING](https://github.com/openbmc/docs/blob/master/CONTRIBUTING.md)、[Gerrit setup](https://github.com/openbmc/docs/blob/master/development/gerrit-setup.md)

**動手做**

1. 在本機跑一個 repo 的單元測試：

   ```bash
   mkdir ci_test_area && cd ci_test_area
   git clone https://github.com/openbmc/openbmc-build-scripts.git
   git clone https://github.com/openbmc/phosphor-state-manager
   WORKSPACE=$(pwd) UNIT_TEST_PKG=phosphor-state-manager \
     ./openbmc-build-scripts/run-unit-test-docker.sh
   ```

2. 故意讓階段 5 的 daemon 當掉，拿到 core dump，用 gdb 找出出錯的那一行。
3. 在 [Gerrit](https://gerrit.openbmc.org/) 讀三個已經合併的小改動，看 reviewer 在意什麼。
4. 從標了 [bitesize](https://github.com/issues?q=is%3Aopen+is%3Aissue+user%3Aopenbmc+label%3Abitesize) 的 issue 挑一個，或修一處過時的文件，下一節就有幾個現成的。

**送出第一個 patch 之前**

- 要先簽 CLA（貢獻者授權協議）。
- 雇主如果是晶片、韌體、伺服器或硬體廠商，或雲端服務業者，必須由公司簽 Corporate CLA。
- 每個 commit 都要有 `Signed-off-by`，commit message 要寫 `Tested:` 說明怎麼測的。

**過關標準**

- [ ] 單元測試在本機全部通過
- [ ] 說得出一個 crash 從 `journalctl`、core dump 到原始碼的追查步驟
- [ ] （選做）有一個改動送上 Gerrit，並回覆過 review 意見

---

## 官方文件和現況不一樣的地方

照舊教學做卻不成功時，先看這張表。

| 文件或舊教學說的 | 2026-12-22 的原始碼 |
| --- | --- |
| [Web UI 教學](https://github.com/openbmc/docs/blob/master/development/web-ui.md)叫你在 Romulus 的 QEMU 開網頁 | [romulus.conf](https://github.com/openbmc/openbmc/blob/master/meta-ibm/meta-romulus/conf/machine/romulus.conf) 為了省 flash 已拿掉 Web UI，改用 `evb-ast2600` |
| image 在 `build/tmp/deploy/...` | [setup](https://github.com/openbmc/openbmc/blob/master/setup) 預設用 `build/<machine>/`，所以在 `build/<machine>/tmp/deploy/...` |
| [cheatsheet](https://github.com/openbmc/docs/blob/master/cheatsheet.md) 寫 `busctl call <path> <interface> <object> <method>` | 正確順序是 service、object、interface、method |
| 用 `curl https://<bmc>/xyz/openbmc_project/...` 查資料 | bmcweb 的 [`rest` 選項](https://github.com/openbmc/bmcweb/blob/master/meson.options)預設關閉，改用 Redfish |
| [Add a New System](https://github.com/openbmc/docs/blob/master/development/add-new-system.md) 用 `_prepend_` 語法和 4.13 kernel | 現在的語法是 `:prepend:`，kernel 是 [6.18](https://github.com/openbmc/openbmc/blob/master/meta-aspeed/recipes-kernel/linux/linux-aspeed_git.bb) |

## 其他資源

- [OpenBMC 文件首頁](https://github.com/openbmc/docs/blob/master/README.md)：有 mailing list 和 Discord 的連結
- [OpenBMC Guide Tutorial](https://michaeltien8901.github.io/openbmc-guide-tutorial)：非官方的英文教學，從入門到移植都有。內容沒有逐一查證，和官方不同時以官方為準

## 還沒確認的事

- 所有指令都還沒實際執行過，第一次照做時請把結果記下來。
- 撰寫時連不上 Jenkins 和 Gerrit，沒能確認階段 0 的下載檔和 Gerrit 頁面。
- 階段 5、6、7 的練習是自訂的，細節可能要微調。
- Ubuntu 24.04 內建的編譯器能不能直接編 sdbusplus，還不清楚。
