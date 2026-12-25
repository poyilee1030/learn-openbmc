# OpenBMC 學習路線圖

在 QEMU 裡開一台 BMC，一步一步做出自己的 D-Bus 服務、感測器、Redfish 欄位、kernel 驅動和 machine。全程不需要買硬體。

- **起點：** 會用 Linux、寫過經典 C++（C++11 以前的寫法也可以），沒碰過 OpenBMC。
- **對照版本：** `openbmc/openbmc` 的 `6a1fa23`、`openbmc/docs` 的 `29c25ef`（2026-12-22）。
- **哪些實測過：** 見[實測紀錄](#實測紀錄)。每個 step 的練習是自訂的，除非標了 ✅，都還沒做過。

## 做法

一個 step 就是一個分支、一個 PR。

1. 先寫會失敗的測試，再實作。
2. 對照上一步的基線，說清楚每一個差異從哪裡來。
3. 驗收數據、容差和踩到的坑記在 `docs/baseline.md`（Step 1 建立）。
4. 教學頁放在 `docs/stepNN.html`，裡面的指令和輸出都要真的跑過。
5. 範圍外的發現不順手修，寫進[後續清單](#後續清單)。

## 總覽

| Step | 做出什麼 | 先完成 |
| --- | --- | --- |
| [1](#step-1開一台-bmc建立基線) | 開機腳本和第一份基線 | 無 |
| [2](#step-2現代-c-的門檻判斷函式庫) | 現代 C++ 函式庫，附單元測試 | 無 |
| [3](#step-3用-redfish-和-ipmi-問同一件事) | 同時問 Redfish 和 IPMI 的檢查工具 | 1 |
| [4](#step-4從-redfish-追到-d-bus) | Redfish 欄位對 D-Bus property 的追蹤表 | 3 |
| [5](#step-5第一個-d-bus-服務) | 自己定義介面的 D-Bus 服務，在電腦上跑 | 2、4 |
| [6](#step-6自己編出-image) | 自己編的 Romulus image | 1 |
| [7](#step-7把服務放進-image) | 自己的 Yocto layer，開機自動啟動服務 | 5、6 |
| [8](#step-8一顆感測器從硬體走到-redfish) | 在 QEMU 改溫度，Redfish 看得到 | 6 |
| [9](#step-9溫度門檻與事件) | 超過門檻時發出警告 | 2、8 |
| [10](#step-10fru-資料) | 寫入 FRU，讓 BMC 認出這塊板子 | 8 |
| [11](#step-11在-bmcweb-加一個欄位) | 修改 bmcweb，讓 Redfish 顯示自己的資料 | 7 |
| [12](#step-12開機流程時間軸) | 從通電到 Ready 的時間軸 | 8 |
| [13](#step-13改-device-tree) | 用 device tree 加減裝置 | 12 |
| [14](#step-14i2c-溫度感測器驅動) | 自己寫的 I2C hwmon 驅動 | 13 |
| [15](#step-15移植一個新-machine) | 自己的 machine，能編、能開機 | 10、13 |
| [16](#step-16追一個-crash) | 從 core dump 找到出錯的那一行 | 7 |
| [17](#step-17自動化測試) | 改動後自動開機檢查 | 7 |
| [18](#step-18準備一個上游-patch) | 符合上游規範的 patch | 任一個改過上游程式的 step |

Step 2 可以和 Step 1、3、4 並行。Step 6 開始需要較大的磁碟和管理者權限。

## 環境需求

| 哪一步 | 需要什麼 |
| --- | --- |
| Step 1 起 | Linux，能執行下載的 `qemu-system-arm`，或用 `sudo apt install qemu-system-arm` |
| Step 2、5 | C++23 編譯器、Meson；Ubuntu 24.04 內建的 GCC 13.3 可以 |
| Step 6 起 | OpenBMC 文件建議至少 8 threads、16 GB 記憶體、200 GB 磁碟 |
| Step 6 起，Ubuntu 24.04 | 放行 bitbake 使用 user namespace。文件的做法是整台關掉限制，**會降低整台電腦的防護**；只放行 bitbake 的做法在 Step 6 |
| Step 17、18 | Docker |

- Yocto 手冊的建議更高：編 `core-image-sato` 要 32 GB 記憶體、16 核心、140 GB 磁碟。
- 電腦如果由別人管理，改安全設定、裝軟體前先問管理單位。也可以在 VM 或雲端編譯，再把 `.static.mtd` 拿回來用 QEMU 跑。

來源：[Development Environment](https://github.com/openbmc/docs/blob/master/development/dev-environment.md)、[Yocto System Requirements](https://docs.yoctoproject.org/ref-manual/system-requirements.html)

---

## Step 1：開一台 BMC，建立基線

**目標：** 用一支腳本開機、等到 Ready、關機，並留下後面每一步都要對照的數據。

**背景：** BMC 是伺服器主機板上的一顆獨立小電腦，主機關機時也能從網路遙控電源、看溫度、更新韌體。OpenBMC 是跑在它上面的開源 Linux 發行版。

**讀什麼**

- [Development Environment](https://github.com/openbmc/docs/blob/master/development/dev-environment.md)：Download and Start QEMU Session 一節
- [OpenBMC README](https://github.com/openbmc/openbmc/blob/master/README.md)、[Glossary](https://github.com/openbmc/docs/blob/master/glossary.md)

**先手動跑一次**（✅ 實測）

```bash
mkdir -p ~/openbmc-lab && cd ~/openbmc-lab
wget https://jenkins.openbmc.org/job/latest-qemu-x86/lastSuccessfulBuild/artifact/qemu/build/qemu-system-arm
wget "https://jenkins.openbmc.org/job/latest-master/label=docker-builder,target=romulus/lastSuccessfulBuild/artifact/openbmc/build/tmp/deploy/images/romulus/obmc-phosphor-image-romulus.static.mtd"
chmod u+x qemu-system-arm
cp obmc-phosphor-image-romulus.static.mtd romulus.mtd   # QEMU 會寫回 image，留一份乾淨的

./qemu-system-arm -m 256 -M romulus-bmc -nographic \
  -drive file=./romulus.mtd,format=raw,if=mtd \
  -net nic \
  -net user,hostfwd=:127.0.0.1:2222-:22,hostfwd=:127.0.0.1:2443-:443,hostfwd=udp:127.0.0.1:2623-:623,hostname=qemu
```

用 `root` / `0penBmc` 登入（第一個字元是數字 0），執行 `obmcutil state`。離開 QEMU 時先按 `Ctrl+a`，放開後按 `x`。

如果出現 `libfdt.so.1` 找不到，執行 `sudo apt install libfdt1`。

**內容**

- [x] [`scripts/boot-bmc.sh`](scripts/boot-bmc.sh)：開機、等 Ready、關機，有逾時和清理
- [x] 測試：給一個壞掉的 image，腳本要在時限內失敗，不留下 QEMU process
- [x] `docs/baseline.md`：QEMU 版本、image 的 SHA-256 和 `VERSION_ID`、開機到 Ready 的秒數
- [x] 同一個 image 開機五次，寫下秒數的範圍，當成之後的容差

**驗收標準**

- [x] 量測端是 BMC：`obmcutil state` 回報 `CurrentBMCState` 是 `Ready`
- [x] 量測端是電腦：腳本結束後 `pgrep qemu-system-arm` 找不到殘留

**結果：** 數據在 [docs/baseline.md](docs/baseline.md)，教學頁是 [docs/step01.html](docs/step01.html)。

**固定 image：** Jenkins 的 `lastSuccessfulBuild` 每天都會換，基線要記 SHA-256，並自己留一份。

---

## Step 2：現代 C++ 的門檻判斷函式庫

**目標：** 用 OpenBMC 的寫法做一個小函式庫：輸入感測值和門檻，輸出警告狀態。Step 9 會拿來和 dbus-sensors 的行為對照。

**讀什麼**

- [OpenBMC C++ 風格指南](https://github.com/openbmc/docs/blob/master/cpp-style-and-conventions.md)：規定用 C++23，並推薦《Effective Modern C++》給從 C++11 以前過來的人
- [C++ Core Guidelines](https://isocpp.github.io/CppCoreGuidelines/CppCoreGuidelines)：先看 R、F、E 三章
- [Anti-patterns](https://github.com/openbmc/docs/blob/master/anti-patterns.md)

**照這個順序補**

1. RAII、move、`std::unique_ptr`
2. `std::optional`、`std::variant`、`std::string_view`、structured binding
3. lambda 和 capture 的生命週期，非同步程式最常錯在這裡
4. `auto`、range-based `for`、`constexpr`、基本的 template

**內容**

- [x] 先用自己熟悉的經典寫法做一版，單元測試全過：[`threshold/classic/`](threshold/classic)
- [x] 改寫成現代版，同一組測試不改也全過：[`threshold/modern/`](threshold/modern)
- [x] 支援上下限和 hysteresis（避免在門檻附近來回跳）
- [x] `docs/` 記下兩版的差異：哪些 bug 在現代版寫不出來。[`threshold/bugs/`](threshold/bugs) 是每一種的小程式

**驗收標準**

- [x] 量測端是單元測試：兩個版本跑同一組測試，結果相同
- [x] AddressSanitizer 和 UndefinedBehaviorSanitizer 沒有任何回報
- [x] 現代版沒有 `new` 和 `delete`，`-Wall -Wextra -Werror` 編得過

**結果：** 數據在 [docs/baseline.md](docs/baseline.md#step-2現代-c-的門檻判斷函式庫)，教學頁是 [docs/step02.html](docs/step02.html)。

---

## Step 3：用 Redfish 和 IPMI 問同一件事

**目標：** 弄懂 BMC 對外的兩種介面，並寫一支工具確認兩邊說法一致。

**讀什麼**

- [Interface overview](https://github.com/openbmc/docs/blob/master/architecture/interface-overview.md)：BMC 開了哪些介面和 port
- [Redfish cheat sheet](https://github.com/openbmc/docs/blob/master/REDFISH-cheatsheet.md)、[ipmitool cheat sheet](https://github.com/openbmc/docs/blob/master/IPMITOOL-cheatsheet.md)
- [DMTF Redfish](https://www.dmtf.org/standards/redfish)：規格、簡報和範例資料

**先手動跑一次**（✅ 實測）

```bash
curl -k https://127.0.0.1:2443/redfish/v1
curl -k -u root:0penBmc https://127.0.0.1:2443/redfish/v1/Managers/bmc
curl -k -u root:0penBmc https://127.0.0.1:2443/redfish/v1/Systems/system
ipmitool -C 17 -I lanplus -H 127.0.0.1 -p 2623 -U root -P 0penBmc power status
```

**內容**

- [x] [`tools/bmc-status`](tools/bmc-status)：用 Redfish 和 IPMI 各問一次電源狀態，兩邊不同就回傳非零
- [x] 只從 `/redfish/v1` 開始，靠回應裡的 `@odata.id` 走，不寫死路徑
- [x] 測試用錄下來的 JSON 當假資料，包括逾時、401 和缺欄位：[`tests/recorded/`](tests/recorded)
- [x] 表格：同一個概念在 Redfish 和 IPMI 各叫什麼。在教學頁的 3.7

**驗收標準**

- [x] 量測端是工具的輸出：對 Step 1 的 BMC 執行，兩邊都是關機
- [x] 用 `obmcutil` 改變電源狀態後再量一次，記下 Romulus 在 QEMU 裡的實際行為

**結果：** Romulus 在 QEMU 裡開不了主機，因為少了板子上的電壓調節器。最後停在哪裡，看那一次跑得多快：可能兩邊都是關機，也可能 Redfish 說主機 `On`、IPMI 說 `off`，還有少數幾次機殼卡在「正在關」。數據在 [docs/baseline.md](docs/baseline.md#step-3用-redfish-和-ipmi-問同一件事)，教學頁是 [docs/step03.html](docs/step03.html)。

---

## Step 4：從 Redfish 追到 D-Bus

**目標：** 看到任何一筆 Redfish 資料，都找得出是哪個 daemon 提供的。這是 OpenBMC 最核心的觀念：小 daemon 各做一件事，彼此用 D-Bus 溝通。

**讀什麼**

- [D-Bus Tutorial](https://dbus.freedesktop.org/doc/dbus-tutorial.html)、[busctl 手冊](https://www.freedesktop.org/software/systemd/man/latest/busctl.html)
- [ObjectMapper](https://github.com/openbmc/docs/blob/master/architecture/object-mapper.md)：回答「哪個 service 提供這個 object」
- [OpenBMC & Systemd](https://github.com/openbmc/docs/blob/master/architecture/openbmc-systemd.md)：電源流程怎麼用 target 串起來

**熟悉 Qt 的話可以這樣對照**

| Qt | OpenBMC |
| --- | --- |
| `Q_PROPERTY` 和 `NOTIFY` | D-Bus property 和 `PropertiesChanged` signal |
| public slot | D-Bus method |
| `moc` 產生程式碼 | `sdbus++` 從 YAML 產生程式碼 |
| Qt event loop | `sd-event` 或 `boost::asio` |

最大的差別是 D-Bus 會跨 process：每次呼叫都可能失敗、逾時，或對方還沒啟動。

**先手動跑一次**（✅ 實測，在 BMC 上）

```bash
busctl tree xyz.openbmc_project.State.BMC
busctl introspect xyz.openbmc_project.State.BMC /xyz/openbmc_project/state/bmc0
busctl get-property xyz.openbmc_project.State.BMC /xyz/openbmc_project/state/bmc0 \
  xyz.openbmc_project.State.BMC LastRebootTime
```

實測時 D-Bus 的 `LastRebootTime` 是 `1797950108000`（毫秒），Redfish `Managers/bmc` 的 `LastResetTime` 是 `2026-12-22T14:35:08+00:00`，是同一個時間。

**內容**

- [x] 測試：自動讀兩邊的值，換算後必須相等。[`tools/redfish-trace`](tools/redfish-trace) 用的是 bmcweb 自己從 D-Bus 聽到的值，所以也確認了它真的問過那個 property
- [x] 追蹤表：至少五個 Redfish 欄位，各寫出 service、object path、interface、property，以及 [bmcweb](https://github.com/openbmc/bmcweb) 讀它的檔案和行號。做了七個：[`docs/redfish-dbus.md`](docs/redfish-dbus.md)
- [x] 用 `busctl monitor` 錄下一次狀態改變的 signal。在教學頁的 4.6

**驗收標準**

- [x] 量測端是 Redfish 的輸出：五個欄位都和 D-Bus 的值對得起來
- [x] 停掉其中一個 daemon，說得出 Redfish 會怎麼變，並附上實際結果

**結果：** 七個欄位都對得上。停掉給值的 daemon，Redfish 有三種反應：回 200 但少一個欄位、整頁 500、回 404。最容易漏看的是第一種，主機狀態問不到時，`Status.State` 還會說 `Enabled`。數據在 [docs/baseline.md](docs/baseline.md#step-4從-redfish-追到-d-bus)，教學頁是 [docs/step04.html](docs/step04.html)。

---

## Step 5：第一個 D-Bus 服務

**目標：** 自己定義介面，寫一支「開機計數器」，先在電腦上跑起來，不碰 Yocto。

**讀什麼**

- [sdbusplus README](https://github.com/openbmc/sdbusplus/blob/master/README.md)、[interface YAML 格式](https://github.com/openbmc/sdbusplus/blob/master/docs/yaml/interface.md)
- [calculator-server.cpp](https://github.com/openbmc/sdbusplus/blob/master/example/calculator-server.cpp) 和產生它的 [Calculator.interface.yaml](https://github.com/openbmc/sdbusplus/blob/master/include/yaml/net/poettering/Calculator.interface.yaml)
- [phosphor-dbus-interfaces](https://github.com/openbmc/phosphor-dbus-interfaces)：看現有介面怎麼設計

**已知的坑**（✅ 實測，Ubuntu 24.04）

- 照 sdbusplus README 裝套件後，`meson setup` 會停在 `Boost is required when examples are enabled`。再裝 `libboost-all-dev` 就能用 GCC 13.3 編過範例。
- 範例預設連到哪一條 bus 看環境而定。在沒有桌面登入的環境會連到 system bus，然後因權限失敗。先設 `DBUS_STARTER_BUS_TYPE=session` 就會連到 session bus。

**內容**

- [x] YAML 介面：property `Count`、method `Reset`、signal `Cleared`：[`boot-counter/yaml/`](boot-counter/yaml/io/github/poyilee1030)
- [x] 計數邏輯和 D-Bus 分開，邏輯能單獨測試：[`boot-counter/src/`](boot-counter/src)，只有 `main.cpp` 認得 D-Bus
- [x] 測試先寫：次數檔不存在、內容損壞、無法寫入時各該怎麼做。多加一種：檔案在，卻讀不到
- [x] 寫檔用「先寫暫存檔再改名」，斷電時不會留下半個檔案。改名前後各有一次 `fsync`

**驗收標準**

- [x] 量測端是 `busctl --user`：讀得到 `Count`，呼叫 `Reset` 後變成 0，而且 `monitor` 看得到 `Cleared`
- [x] 在 BMC 上的行為留到 Step 7 驗收。先在電腦上做到的：重開機才加一，服務當掉再啟動不加

**結果：** 編法是 `meson setup build-counter boot-counter`，sdbusplus 會自動下載，不用裝 Boost。數據在 [docs/baseline.md](docs/baseline.md#step-5第一個-d-bus-服務)，教學頁是 [docs/step05.html](docs/step05.html)。

---

## Step 6：自己編出 image

**目標：** 從原始碼編出 Romulus，並證明它和官方 image 行為一致。

**讀什麼**

- [Yocto Project Concepts](https://docs.yoctoproject.org/overview-manual/concepts.html)：recipe、layer、task、shared state
- [Bootlin Yocto 教材](https://bootlin.com/doc/training/yocto/yocto-slides.pdf)：先看 basics 和 layers
- [Hello World using devtool](https://github.com/openbmc/docs/blob/master/development/devtool-hello-world.md)

**指令**（✅ 實測）

`scripts/build-image.sh 目錄` 會做下面這些，並固定 openbmc 的版本。不想改自己電腦的安全設定，就在 [Actions](https://github.com/poyilee1030/learn-openbmc/actions/workflows/step06-build.yml) 編，或照[教學頁](docs/step06.html)的 6.2 只放行 bitbake。

```bash
sudo apt install git gcc g++ make file wget \
    gawk diffstat bzip2 cpio chrpath zstd lz4 bzip2

# 只有 Ubuntu 24.04 需要，會對整台電腦生效
echo 'kernel.apparmor_restrict_unprivileged_userns = 0' | sudo tee /etc/sysctl.d/99-bitbake.conf
sudo sysctl -p /etc/sysctl.d/99-bitbake.conf

git clone https://github.com/openbmc/openbmc.git && cd openbmc
. setup romulus
bitbake obmc-phosphor-image
```

image 在 `build/romulus/tmp/deploy/images/romulus/`。官方估計第一次要 30 到 120 分鐘，看硬體而定。在 4 vCPU 的雲端機器上，有一半的快取時是 158 分鐘，有完整的快取時是 4 分鐘。

不再編譯時還原安全設定：

```bash
sudo rm /etc/sysctl.d/99-bitbake.conf
sudo sysctl -w kernel.apparmor_restrict_unprivileged_userns=1
```

**內容**

- [x] 固定 `openbmc/openbmc` 的 commit，寫進 repo：[`image/openbmc.commit`](image/openbmc.commit)
- [x] 記下編譯時間、磁碟用量和 CPU 核心數：[`scripts/build-image.sh`](scripts/build-image.sh) 每次都會印
- [x] 用 `devtool modify phosphor-state-manager` 做一次 Hello World：[`image/hello.patch`](image/hello.patch)
- [x] 用自己的話說明 recipe、`.bbappend`、layer、machine 各自負責什麼。在教學頁的 6.4
- [x] 拆開兩個 image 比每一個檔案：[`tools/image-diff`](tools/image-diff)

**驗收標準**

- [x] 量測端是 BMC：Step 1 的腳本不改，直接開自己編的 image，在容差內到達 Ready
- [x] Step 3 和 Step 4 的測試在這個 image 上全過
- [x] `journalctl` 看得到 Hello World 訊息

**結果：** 編得出來，也和官方的行為一致：開機時間在容差內，Step 3 和 Step 4 的驗收一個字不改全過。拆開來比，2,658 個檔案和目錄裡 2,613 個每個 byte 都相同，其他的都知道差在哪裡；42 個是因為兩支產生程式碼的工具沒有排序。數據在 [docs/baseline.md](docs/baseline.md#step-6自己編出-image)，教學頁是 [docs/step06.html](docs/step06.html)。

---

## Step 7：把服務放進 image

**目標：** Step 5 的開機計數器在 BMC 上自動啟動。

**讀什麼**

- [dbus-sensors 的 recipe](https://github.com/openbmc/openbmc/blob/master/meta-phosphor/recipes-phosphor/sensors/dbus-sensors_git.bb)：Meson 加 systemd 的實際例子
- [Meta layer guidelines](https://github.com/openbmc/docs/blob/master/meta-layer-guidelines.md)：為什麼不要在自己的 layer 裡 patch 別人的專案
- [Flash layout](https://github.com/openbmc/docs/blob/master/architecture/code-update/flash-layout.md)：哪些目錄重開機後還在

**內容**

- [x] 用 `bitbake-layers create-layer` 建立自己的 layer，寫 recipe：[`meta-learn/`](meta-learn)
- [x] systemd unit：`Type=dbus`、`BusName`、`Restart=`：[`boot-counter.service`](meta-learn/recipes-learn/boot-counter/files/boot-counter.service)
- [x] 次數存在重開機後還在的位置，並說明為什麼選那裡：`/var/lib/boot-counter`，由 `StateDirectory=` 建立。理由在教學頁的 7.7
- [x] 真的斷電：把 QEMU 砍掉，在 `Reset` 的每一筆 flash 寫入之間各試一次。用 [`tools/flash-replay`](tools/flash-replay) 還原當時的 flash

**驗收標準**

- [x] 量測端是 BMC 上的 `busctl`：重開機兩次，`Count` 剛好加 2
- [x] `kill -9` 掉 daemon，systemd 會重新啟動它，`Count` 不變
- [x] 和 Step 6 的基線比，image 大小和開機時間的差異都說得出原因

**結果：** 開機就自己啟動，重開機兩次 `Count` 是 1、2、3，`kill -9` 之後一秒回來，次數不變。`Reset` 途中的 17 個位置都斷過電，次數不是舊的就是新的，沒有壞過。根目錄多 15,984 byte，是那五個檔案壓縮後的大小；各開 60 次，Ready 平均晚 0.9 秒，在每次開機自己的浮動裡。數據在 [docs/baseline.md](docs/baseline.md#step-7把服務放進-image)，教學頁是 [docs/step07.html](docs/step07.html)。

---

## Step 8：一顆感測器，從硬體走到 Redfish

**目標：** 在 QEMU 改溫度，沿路每一層都看得到新的值。

資料流：硬體 → kernel hwmon → dbus-sensors → D-Bus → bmcweb → Redfish 和 Web UI。entity-manager 用 JSON 描述板子上有什麼，dbus-sensors 看到描述後才去讀。

**讀什麼**

- [entity-manager README](https://github.com/openbmc/entity-manager/blob/master/README.md)、[My First Sensors](https://github.com/openbmc/entity-manager/blob/master/docs/my_first_sensors.md)、[Probe grammar](https://github.com/openbmc/entity-manager/blob/master/docs/probe_grammar.md)
- [dbus-sensors README](https://github.com/openbmc/dbus-sensors/blob/master/README.md)
- [Sensor architecture](https://github.com/openbmc/docs/blob/master/architecture/sensor-architecture.md)：講的是較早的 phosphor-hwmon，但 D-Bus 上的樣子大致相同

**這一步換用 `evb-ast2600`：** QEMU 和 kernel device tree 都在它的 I2C bus 8、位址 `0x4d` 放了一顆溫度感測器，image 也包含 Web UI。官方 Jenkins 目前沒有提供這個 machine 的 image，要自己編，或從 [Actions](https://github.com/poyilee1030/learn-openbmc/actions/workflows/step08-build.yml) 下載 `evb-learn`。

**先跑一次**（✅ 實測）

```bash
scripts/build-image.sh -E ~/openbmc-lab/build
scripts/boot-bmc.sh -M ast2600-evb ~/openbmc-lab/build/evb-learn.static.mtd -- tools/sensor-path 42 25 61.5
```

`-E` 會換成 `dbus-sensors` 和 `entity-manager`，並產生一把簽 image 用的私鑰，放在 `~/openbmc-lab/build/signing`。openbmc 附的那把是公開的，這個 machine 不准用（見[實測紀錄](#實測紀錄)）。私鑰不要 commit。

**內容**

- [x] 腳本：透過 QEMU 的 QMP 介面改溫度，不靠手動輸入：[`tools/sensor-path`](tools/sensor-path)
- [x] JSON 設定檔收進自己的 layer，不只留在 BMC 上：[`qemu-ast2600-evb.json`](meta-learn/recipes-phosphor/configuration/entity-manager/qemu-ast2600-evb.json)
- [x] 測試先寫：設定三個溫度，每一層的值都要落在感測器解析度的誤差內。做得比這嚴：算出 0.5 度一格往下捨去的值，每一層都要剛好是它
- [x] 找出 `evb-ast2600` 為什麼一直 `NotReady`，並修好。在教學頁的 8.8

**驗收標準**

- [x] 量測端是 Redfish：`Chassis` 底下的 `Sensors` 讀到新的溫度
- [x] 中間三層也各量一次：sysfs 的 `temp1_input`、D-Bus 的 `Value`、Redfish 的 `Reading`
- [x] 記下從改溫度到 Redfish 更新要幾秒

**結果：** 兩種 QEMU 都全部符合，數字在 [`docs/baseline.md`](docs/baseline.md) 的 Step 8。

- 從改溫度到 Redfish 看得到，中位數 0.2 到 0.6 秒。偶爾有一次要 3 到 6 秒，原因沒有查。
- 溫度是 0.5 度一格、往下捨去：設 42.3 度，kernel 之後每一層都是 42。
- `evb-ast2600` 登入後半分鐘內就到 `Ready`，沒有卡住的服務。

---

## Step 9：溫度門檻與事件

**目標：** 溫度過高時，D-Bus 和 Redfish 都會反映出來。

**讀什麼**

- [Sensor.Threshold 介面](https://github.com/openbmc/phosphor-dbus-interfaces/tree/master/yaml/xyz/openbmc_project/Sensor/Threshold)
- dbus-sensors 的 [Thresholds.cpp](https://github.com/openbmc/dbus-sensors/blob/master/src/Thresholds.cpp)

**內容**

- [x] 在 Step 8 的 JSON 加上 `Thresholds`（warning 和 critical）：[`qemu-ast2600-evb.json`](meta-learn/recipes-phosphor/configuration/entity-manager/qemu-ast2600-evb.json)，80 度和 90 度，退 2 度才解除
- [x] 餵一段溫度曲線，錄下每個警告出現和解除的時間點：[`tools/alarm-trace`](tools/alarm-trace)
- [x] 同一段曲線餵給 Step 2 的函式庫，比較兩邊的判斷：`threshold-replay` 現在可以給好幾個門檻，寫法和 JSON 相同

**驗收標準**

- [x] 量測端是 D-Bus：`WarningAlarmHigh` 和 `CriticalAlarmHigh` 在該變的時候變
- [x] 量測端是 Redfish：感測器的 `Status` 跟著改變
- [x] 和 Step 2 函式庫的每一筆差異都說得出原因

**先跑一次**（✅ 實測）

```bash
[ -d build ] || meson setup build threshold
meson compile -C build threshold-replay
scripts/boot-bmc.sh -M ast2600-evb ~/openbmc-lab/build/evb-learn.static.mtd -- tools/alarm-trace 79.5 80 78 77.5 95 87.5 70
```

**結果：** 固定的一段和 60 個隨機的溫度，兩種 QEMU 上每一個都和函式庫相同，Redfish 的 `Health` 也都跟著變。數據在 [docs/baseline.md](docs/baseline.md#step-9溫度門檻與事件)，教學頁是 [docs/step09.html](docs/step09.html)。

- 設定有缺或寫錯時會不同。沒寫 `Hysteresis` 時它用 2.55 度，補給函式庫之後就完全相同。
- 設定都對時還有兩種：熱不到 0.5 秒，它可能剛好沒讀到；在 78 到 80 度之間重新啟動，它會忘記之前警告過。
- 同一個警告設兩次，讀溫度的那支服務會當掉，所有溫度感測器都從 Redfish 消失。
- 警告沒有存成 Redfish 的事件紀錄，因為這個 image 裡沒有服務在聽那個 signal。

---

## Step 10：FRU 資料

**目標：** 在 EEPROM 寫入板子的身分資料，讓 entity-manager 依內容決定要載入哪份設定。這取代 Step 8 裡的 `"Probe": "TRUE"`。

QEMU 的 `ast2600-evb` 在 I2C bus 7、位址 `0x50` 有一顆空的 EEPROM。

**讀什麼**

- [My First Sensors](https://github.com/openbmc/entity-manager/blob/master/docs/my_first_sensors.md) 的 FruDevice 部分
- [Associations](https://github.com/openbmc/entity-manager/blob/master/docs/associations.md)

**內容**

- [x] 產生 IPMI FRU 格式的工具，測試先寫 checksum 和長度錯誤的情況：[`tools/fru`](tools/fru)，也能檢查別人給的
- [x] 把 `Probe` 改成比對 `xyz.openbmc_project.FruDevice` 的產品名稱：[`qemu-ast2600-evb.json`](meta-learn/recipes-phosphor/configuration/entity-manager/qemu-ast2600-evb.json)，用的是 `BOARD_PRODUCT_NAME`

**驗收標準**

- [x] 量測端是 D-Bus：`xyz.openbmc_project.FruDevice` 底下出現自己寫的產品名稱
- [x] 產品名稱對的時候感測器出現，改成別的名稱就不出現

**先跑一次**（✅ 實測）

```bash
tools/fru -o ~/openbmc-lab/other.bin BOARD_PRODUCT_NAME='Other Board'
tools/fru ~/openbmc-lab/other.bin
scripts/boot-bmc.sh -M ast2600-evb -e ~/openbmc-lab/other.bin ~/openbmc-lab/build/evb-learn.static.mtd -- tools/sensor-path 42
scripts/boot-bmc.sh -M ast2600-evb ~/openbmc-lab/build/evb-learn.static.mtd -- tools/sensor-path 42
```

第三行等半分鐘後會說問不到，第四行才讀得到溫度：沒給 `-e` 時，寫進去的是這塊板子自己的身分。

**結果**

- 兩種 QEMU 各跑一次，11 項全部符合。寫對名稱後 4.5 和 5.8 秒，感測器出現。換成別的名稱，D-Bus 和 Redfish 都沒有。數字在 [`docs/baseline.md`](docs/baseline.md#step-10fru-資料)。
- 「不出現」要等多久，這裡定的是：D-Bus 上先看到新的 FRU，再等 30 秒。量了 40 次，名稱出現之後，感測器最慢 8.2 秒就在了。
- 驗收時查到 fru-device 的 `WriteFru` 不檢查開頭的 checksum，會收下自己讀不到的資料。

---

## Step 11：在 bmcweb 加一個欄位

**目標：** 讓 Redfish 顯示 Step 7 的開機次數，走完 daemon 到 API 的整條路。

**讀什麼**

- bmcweb 的 [DEVELOPING](https://github.com/openbmc/bmcweb/blob/master/DEVELOPING.md)、[D-Bus usage](https://github.com/openbmc/bmcweb/blob/master/docs/DBUS_USAGE.md)、[Common errors](https://github.com/openbmc/bmcweb/blob/master/docs/COMMON_ERRORS.md)、[Testing](https://github.com/openbmc/bmcweb/blob/master/docs/TESTING.md)
- [OEM schemas](https://github.com/openbmc/bmcweb/blob/master/docs/OEM_SCHEMAS.md)：上游通常不收自訂欄位，這裡只在自己的 image 裡做

**內容**

- [x] 在 `Managers/bmc` 的 `Oem` 底下加欄位，讀取用非同步方式：[給 bmcweb 的 patch](meta-learn/recipes-phosphor/interfaces/bmcweb/0001-managers-Show-the-boot-count.patch)，連同說明這個欄位的 schema
- [x] daemon 不存在時省略欄位，不能回 500。整塊都不出現，不留空殼，也沒有預設值
- [x] 說明 callback 裡的物件為什麼還活著。在教學頁的 11.5，寫錯時會怎樣也跑給你看
- [x] 測試先寫：bmcweb 自己的單元測試，用 [`scripts/test-bmcweb.sh`](scripts/test-bmcweb.sh) 在電腦上跑，不用 bitbake

**驗收標準**

- [x] 量測端是 Redfish：重開機後數字加 1，和 `busctl` 讀到的相同
- [x] 停掉開機計數器，`Managers/bmc` 仍回 200
- [x] Step 4 的測試全過

**先跑一次**（✅ 實測）

```bash
scripts/build-image.sh -L ~/openbmc-lab/build
scripts/boot-bmc.sh ~/openbmc-lab/build/romulus-learn.static.mtd -- \
    curl -sk -u root:0penBmc https://127.0.0.1:2443/redfish/v1/Managers/bmc
```

輸出的 `Oem` 底下會多一塊 `poyilee1030_github_io`，裡面有 `BootCount`。

**結果：** 兩種 QEMU 都全部符合。停掉計數器時整塊不見，其他欄位一個字都沒變；它卡住的話，內容一樣完整，但要等 25 秒。數據在 [docs/baseline.md](docs/baseline.md#step-11在-bmcweb-加一個欄位)，教學頁是 [docs/step11.html](docs/step11.html)。

---

## Step 12：開機流程時間軸

**目標：** 說得出從通電到 Ready 之間，每一段是誰在做事、花多久。

**讀什麼**

- [Bootlin Embedded Linux 教材](https://bootlin.com/doc/training/embedded-linux/embedded-linux-slides.pdf)：bootloader、kernel、root filesystem
- [Flash layout](https://github.com/openbmc/docs/blob/master/architecture/code-update/flash-layout.md)：唯讀的 squashfs 加上可寫的 overlay

**內容**

- [x] 工具：讀 console log，標出 SPL、U-Boot、kernel、initramfs、systemd 的起點：[`tools/boot-timeline`](tools/boot-timeline)。每一行是第幾秒，由 `boot-bmc.sh` 從外面記
- [x] 用 `systemd-analyze` 找出最慢的幾個服務：[`tools/bmc-analyze`](tools/bmc-analyze) 在電腦上執行它，隔著 SSH 問 BMC，不用改 image

**驗收標準**

- [x] 量測端是 console log：五段都有起點，加起來和 Step 8 量到的開機時間相符。「相符」這裡定為：同一次開機，和 `boot-bmc.sh` 看到登入提示的時間差 1 秒以內。Step 8 的秒數就是它量的，但換一台機器就不能比
- [x] 重跑五次，每一段都寫下範圍

**先跑一次**（✅ 實測）

```bash
scripts/boot-bmc.sh -M ast2600-evb ~/openbmc-lab/build/evb-learn.static.mtd -- tools/boot-timeline
scripts/boot-bmc.sh -M ast2600-evb ~/openbmc-lab/build/evb-learn.static.mtd -- tools/bmc-analyze blame
```

**結果：** 兩種 QEMU 都全部符合。前四段很穩，同一台機器上每段最多差 0.74 秒；從通電到 Ready，約八成的時間在 systemd 啟動服務。官方 QEMU 上五次是 63.90 到 69.12 秒，Ubuntu 的 QEMU 加另一種 CPU 是 90.55 到 93.43 秒。QEMU 的 `ast2600-evb` 裡，BMC 的時鐘比外面慢，它走 1 秒，外面是 1.2 秒。數據在 [docs/baseline.md](docs/baseline.md#step-12開機流程時間軸)，教學頁是 [docs/step12.html](docs/step12.html)。

---

## Step 13：改 device tree

**目標：** 用 device tree 決定 kernel 看得到哪些裝置。

**讀什麼**

- [Linux and the Devicetree](https://docs.kernel.org/devicetree/usage-model.html)
- [Kernel development](https://github.com/openbmc/docs/blob/master/kernel-development.md)：OpenBMC 的 upstream first 原則

**內容**

- [x] `devtool modify linux-aspeed`，在 `aspeed-ast2600-evb.dts` 刪掉 `lm75@4d` 節點：[`scripts/build-image.sh -D no-lm75`](scripts/build-image.sh)，patch 是 [`image/evb-no-lm75.patch`](image/evb-no-lm75.patch)
- [x] 先移走 Step 8 的 JSON，不然 dbus-sensors 會自己把裝置加回來。驗收時不用動檔案：Step 10 之後，EEPROM 留空（`-e none`），entity-manager 就不認得這塊板子，效果一樣
- [x] 用 `echo lm75 0x4d > /sys/bus/i2c/devices/i2c-8/new_device` 手動加回來，比較兩種做法
- [x] 把型號換成 12 bit 的 `ti,tmp105`，看溫度是不是變成 0.0625 度一格（後續清單的項目）：`scripts/build-image.sh -D tmp105`。只換型號還不夠，要再寫一次 `update_interval`

**驗收標準**

- [x] 量測端是 sysfs：`/sys/bus/i2c/devices/8-004d` 隨 device tree 消失和出現
- [x] 說得出 device tree 和 entity-manager 都在描述硬體，各自該放什麼：教學頁的 13.7

**先跑一次**（✅ 實測）

```bash
scripts/build-image.sh -D no-lm75 ~/openbmc-lab/build
scripts/boot-bmc.sh -M ast2600-evb -e none ~/openbmc-lab/build/evb-no-lm75.static.mtd -- bash
```

在那個 shell 裡，`8-004d` 已經不見了，但晶片還會回答：

```bash
BMC="sshpass -p 0penBmc ssh -p 2222 -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null root@127.0.0.1"
$BMC ls /sys/bus/i2c/devices
$BMC i2cdetect -y 8
```

**結果：** 刪掉節點，`8-004d` 就不見；手動或由 dbus-sensors 加回來的，沒有 `of_node`，看得出不是 device tree 說的。兩種 QEMU 都一樣。換成 12 bit 的型號，溫度還是 0.5 度一格，是 kernel 驅動的 bug，繞過之後是 0.0625 度。數據在 [docs/baseline.md](docs/baseline.md#step-13改-device-tree)，教學頁是 [docs/step13.html](docs/step13.html)。

---

## Step 14：I2C 溫度感測器驅動

**目標：** 寫一支自己的 hwmon 驅動，取代 kernel 內建的 `lm75`。

**讀什麼**

- [Implementing I2C device drivers](https://docs.kernel.org/i2c/writing-clients.html)
- [hwmon kernel API](https://docs.kernel.org/hwmon/hwmon-kernel-api.html)
- QEMU 的 [tmp105.c](https://github.com/qemu/qemu/blob/master/hw/sensor/tmp105.c)：這顆晶片在模擬器裡的行為

**內容**

- [x] 驅動使用自己的 `compatible` 字串，用 `devm_hwmon_device_register_with_info` 註冊：[`learn-lm75.c`](learn-lm75/learn-lm75.c)，字串是 `poyilee1030,learn-lm75`。逗號後面不能叫 `lm75`，不然會被內建的驅動拿走
- [x] 溫度換算寫成獨立函式，先測負數和邊界值：[`convert.h`](learn-lm75/convert.h)，在電腦上測。暫存器的 65,536 種值也全部和內建的算法比過
- [x] 做成 out-of-tree module，用 recipe 加進 image：[`meta-learn/recipes-kernel/`](meta-learn/recipes-kernel)。OpenBMC 的 kernel 預設不能載入 module，也沒有人會自動載入，兩樣都要補上

**驗收標準**

- [x] 量測端是 Redfish：Step 8 的測試不改，換成自己的驅動也全過
- [x] 和內建 `lm75` 在十個溫度點的讀數相同。兩邊都是 9 bit，一格 0.5 度
- [x] `checkpatch.pl` 沒有 error

**先跑一次**（✅ 實測）

```bash
scripts/build-image.sh -D learn-lm75 ~/openbmc-lab/build
scripts/boot-bmc.sh -M ast2600-evb ~/openbmc-lab/build/evb-learn-lm75.static.mtd -- bash
```

在那個 shell 裡，管這顆晶片的是自己的驅動，溫度照樣走到 Redfish：

```bash
BMC="sshpass -p 0penBmc ssh -p 2222 -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null root@127.0.0.1"
$BMC readlink /sys/bus/i2c/devices/8-004d/driver
tools/sensor-path 42.3
```

**結果：** 十個溫度和內建的完全相同，零下和上下限也是，兩種 QEMU 都一樣。Step 8 的驗收一個字沒改就通過。沒有人保證驅動比讀溫度的服務早載入，16 次開機都是驅動先到，早 13 到 25 秒。開機也慢了一點，登入提示晚 3 到 5 秒。兩件事都記在後續清單。數據在 [docs/baseline.md](docs/baseline.md#step-14i2c-溫度感測器驅動)，教學頁是 [docs/step14.html](docs/step14.html)。

---

## Step 15：移植一個新 machine

**目標：** 建立自己的 machine，把前面做的東西整合成一台「自己的」BMC。

**讀什麼**

- `meta-evb/meta-evb-aspeed/meta-evb-ast2600`：最小的參考範本
- [QEMU 的 Aspeed 機型](https://www.qemu.org/docs/master/system/arm/aspeed.html)
- [Add a New System](https://github.com/openbmc/docs/blob/master/development/add-new-system.md)：官方已不再維護，看概念就好

**內容**

- [x] 複製範本 layer，改 machine 檔名、layer 名稱、`bblayers.conf.sample` 和 `local.conf.sample`：[`meta-learn-board/`](meta-learn-board)，machine 叫 `learn-board`
- [x] 自己的 device tree 檔案，不再借用 EVB 的：[`aspeed-bmc-learn-board.dts`](meta-learn-board/recipes-kernel/linux/linux-aspeed/0001-ARM-dts-aspeed-Add-Learn-Board-BMC.patch)，只有板子上有的才打開
- [x] 納入 Step 7 的服務、Step 10 的設定和 Step 14 的驅動。這三樣都留在 `meta-learn`，兩塊板子共用
- [x] 移植筆記：真的板子拿到電路圖後，還要多做哪些事：[`docs/porting.md`](docs/porting.md)，是讀原始碼整理的，沒有在真的板子上做過
- [x] 補上 ROADMAP 原本沒寫到的一支服務：沒有它，主機開機失敗時 `phosphor-host-state-manager` 會當掉

**驗收標準**

- [x] 量測端是 BMC：`/etc/os-release` 的 `OPENBMC_TARGET_MACHINE` 是自己的名稱
- [x] 前面所有 step 的測試在這個 machine 上全過。Step 2 和 5 只用到電腦，Step 6 是拿 Romulus 和官方的比，都和 machine 無關，不在裡面
- [x] 從乾淨的 clone 照 README 做，別人也編得出來。在另一台 GitHub 的機器上做，沿用編好的快取

**先跑一次**（✅ 實測）

```bash
scripts/build-image.sh -B ~/openbmc-lab/build
scripts/boot-bmc.sh -M ast2600-evb ~/openbmc-lab/build/learn-board.static.mtd -- tools/sensor-path 42.3
scripts/accept-step15.sh -s 15 qemu-system-arm ~/openbmc-lab/build
```

第三行只看這塊板子自己的，約三分鐘。拿掉 `-s 15` 會把前面每一步的驗收都跑一次，一個半到兩個小時。

**結果**

- 兩種 QEMU 都全部符合：這塊板子自己的 9 項，加上 Step 1、3、4 和 7 到 14 的驗收。數字在 [`docs/baseline.md`](docs/baseline.md#step-15移植一個新-machine)，教學頁是 [docs/step15.html](docs/step15.html)。
- 另一台機器從乾淨的 clone 照 [README](meta-learn-board/README.md) 編出來的，也通過了這 9 項。
- Step 3 的驗收抓到一個 `evb-ast2600` 一直都有的問題：少一支服務，主機開機失敗時，管主機狀態的程式會當掉，Redfish 有十秒回 500。
- 驗收腳本原本寫死 Romulus 的地方改了，在 Romulus 上重跑也都通過。

---

## Step 16：追一個 crash

**目標：** 用正式的流程，從 core dump 找到出錯的那一行。

**讀什麼**

- [OpenBMC cheatsheet](https://github.com/openbmc/docs/blob/master/cheatsheet.md)：SDK、gdb、core dump
- [Andrew Jeffery 的開發流程筆記](https://amboar.github.io/notes/2022/01/13/openbmc-development-workflow.html)（2022 年）

**內容**

- [x] 在開機計數器放一個 use-after-free，像 Step 2 提到的 lambda capture 問題
- [x] 取得 core dump，用 cross gdb 看 backtrace
- [x] 修好後補上抓得到這個 bug 的測試

**驗收標準**

- [x] 量測端是 gdb：backtrace 指到正確的檔案和行號
- [x] 新測試在修正前失敗、修正後通過

---

## Step 17：自動化測試

**目標：** 每個 PR 都自動編服務、跑單元測試、開機檢查。

**讀什麼**

- [Local CI build](https://github.com/openbmc/docs/blob/master/testing/local-ci-build.md)
- [openbmc-test-automation](https://github.com/openbmc/openbmc-test-automation)：官方的 Robot Framework 測試

**已知的坑**（✅ 實測）：官方文件的 `run-unit-test-docker.sh` 需要 Python 的 `sh` 套件，沒裝會停在 `ModuleNotFoundError: No module named 'sh'`。Ubuntu 用 `sudo apt install python3-sh`。

**內容**

- [x] 把 [`verify-roadmap.yml`](.github/workflows/verify-roadmap.yml) 改成跑前面 step 的測試
- [x] 用官方的 Docker 流程跑一次開機計數器的單元測試和格式檢查

**驗收標準**

- [x] 量測端是 CI：故意弄壞開機計數器的 PR 會失敗，修好後通過
- [x] 連跑十次沒有不穩定的測試

**結果**

- 故意弄壞兩次，都紅了。把開機編號的檔案寫錯，**只有開機檢查抓得到**，電腦上的測試全部是綠的；把規則改壞，單元測試不到兩分鐘就說了。修好之後全綠，那個 PR 關掉了，沒有合併。
- 「連跑十次」定為：同一個 commit 上，整組檢查手動觸發十次，全部第一次就綠。**前兩輪沒有過**，各紅了一次：Step 16 的一條測試靠時間差，Step 15 的一條會碰到 `Text file busy`。每次都是修好再從頭跑。第三輪十次全綠；之後 code review 又改了檢查用的腳本，所以用最後的版本再跑一輪，也是十次全綠。
- 連跑之前，在很忙的機器上也找到一條不穩定的測試（Step 7 的斷電測試，十次紅兩次），修好後連跑三十次都是綠的。
- 官方的 Docker 流程測試一次就過，排版有四個檔案不合，已經改好。
- 數據在 [docs/baseline.md](docs/baseline.md#step-17自動化測試)，教學頁是 [docs/step17.html](docs/step17.html)。

---

## Step 18：準備一個上游 patch

**目標：** 做一個符合 OpenBMC 規範、可以送審的小改動。要不要真的送出，另外決定。

**讀什麼**

- [CONTRIBUTING](https://github.com/openbmc/docs/blob/master/CONTRIBUTING.md)、[Gerrit setup](https://github.com/openbmc/docs/blob/master/development/gerrit-setup.md)

**題目來源：** [文件和現況不一樣的地方](#文件和現況不一樣的地方)就有幾個現成的，也可以找標了 [bitesize](https://github.com/issues?q=is%3Aopen+is%3Aissue+user%3Aopenbmc+label%3Abitesize) 的 issue。

**內容**

- [x] 讀三個已經合併的類似改動，整理 reviewer 在意什麼
- [ ] commit message 有標題、原因、`Tested:` 和 `Signed-off-by`。**前三項有了，`Signed-off-by` 要自己加**：它是你的保證，別人不能代簽

**驗收標準**

- [x] 量測端是官方工具：格式檢查和單元測試全過
- [x] 改動能套用在當天的 `master` 上

**送出前要知道：** 必須先簽 CLA。雇主是晶片、韌體、伺服器或硬體廠商、雲端服務業者，或和 OpenBMC 在同一個技術領域、可能主張智慧財產權的公司時，要由公司簽 Corporate CLA。

**結果**

- 題目是 bmcweb 的 `StopBootOnFault`：條件寫成 `!= EBADR || != host_unreachable`，永遠成立，所以停掉 `Settings` 時 `Systems/system` 整頁回 500。它是 2025 年 5 月一個「不要回 500」的改動帶進來的，審查時沒有人發現。
- 做成[兩個 commit](upstream/bmcweb)：先把 lambda 搬成有名稱的函式，再改一個運算子。reviewer 對類似的改動就是這樣要求的。
- 在同一台 BMC 上換著比：停掉 `Settings`，改之前 500，改之後 200，只少了來自它的欄位；它卡住不回答時，兩支都還是 500。Redfish Service Validator 也沒有失敗。**沒有在真的板子上試過。**
- 官方的 Docker 流程，兩個 commit 各自跑一次都過了：格式和單元測試，還有完整版的 valgrind、clang-tidy 和 sanitizer。編 bmcweb 用到 22 GB 記憶體，16 GB 的機器要加 swap，不然編到一半會被收走。
- 還開著的改動裡，沒有人在改同一段。沒有帳號也查得到，因為 GitHub 上的鏡像帶著 Gerrit 的紀錄。設成 private 的看不到。
- **什麼都沒有送到上游。**要送的話，順序是 CLA、Gerrit 帳號、自己看懂並簽名、推上去，做法在 [docs/step18.html](docs/step18.html) 的 18.7。
- 數據在 [docs/baseline.md](docs/baseline.md#step-18準備一個上游-patch)。

---

## 實測紀錄

2026-12-22 在 GitHub Actions 的 `ubuntu-24.04` runner（4 vCPU、16 GB 記憶體）執行。用的是[當時的 `verify-roadmap.yml`](https://github.com/poyilee1030/learn-openbmc/blob/0ac0414/.github/workflows/verify-roadmap.yml)，Step 17 之後它改成每個 PR 都跑的檢查，不再重做這些。要重跑的話，從 `0ac0414` 開一個分支手動觸發。

| 項目 | 結果 |
| --- | --- |
| Step 1 開機，官方 QEMU 11.0.2 | ✅ 60 秒出現登入畫面，70 秒到 Ready |
| Step 1 開機，Ubuntu 套件 QEMU 8.2.2 | ✅ 80 秒出現登入畫面，88 秒到 Ready |
| 官方 QEMU 直接執行 | ⚠️ 缺 `libfdt.so.1`，裝 `libfdt1` 後正常 |
| Step 3 的 Redfish 和 IPMI 指令 | ✅ 都有回應，兩邊都說主機是關機 |
| Step 4 的 `busctl` 指令 | ✅ 都成功，時間和 Redfish 相符 |
| Step 6 的 AppArmor 設定 | ✅ 不改會停在 `User namespaces are not usable by BitBake`，改了就能往下編 |
| Romulus 沒有 Web UI | ✅ 首頁回 401，不是網頁 |
| `/xyz/...` REST 預設關閉 | ✅ 回 404 |
| Step 5 用 GCC 13.3 編 sdbusplus 範例 | ✅ 多裝 `libboost-all-dev` 後編過，用 `busctl` 呼叫 `Multiply 6 7` 得到 42 |
| Step 17 官方單元測試腳本 | ✅ 裝 Python 的 `sh` 套件後，phosphor-state-manager 的 9 個測試檔全過，整個流程約 43 分鐘（含建 Docker image）。Step 17 測開機計數器也全過，28 分鐘，馬上再跑一次 58 秒 |
| Step 6 在免費 runner 上編 Romulus，沿用 `evb-ast2600` 的快取 | ✅ 一次編成，158 分鐘。有自己的快取之後，重編只要 4 分鐘 |
| Step 6、8 在免費 runner 上編 `evb-ast2600` | ✅ 第 4 次編成。從零開始要超過免費 runner 的時間上限，靠快取分幾次才編完，見下方說明 |
| Step 8 用編好的 `evb-ast2600` 開機，QEMU 8.2.2 | ⚠️ 62 秒出現登入畫面，Web UI 打得開，但 800 秒內沒有到 Ready，見下方說明 |
| Step 8 的感測器路徑 | ✅ 在 QEMU 設 42、25、61.5 度，sysfs、D-Bus、Redfish 都讀到同樣的值 |

**編 `evb-ast2600` 的四次結果**

| 次數 | 結果 | 停在哪裡 |
| --- | --- | --- |
| 第 1 次 | 1 分鐘後失敗 | `zlib-1.4.tar.gz` 下載後 checksum 不符。幾分鐘後從五個來源重抓都相符，原因不明 |
| 第 2 次 | 320 分鐘後中斷 | workflow 自己設的時間上限到了，不是編譯錯誤。當時跑到第 5938 個 task，共 6526 個（約 91%） |
| 第 3 次（2026-12-23） | 179 分鐘後失敗 | 跑到第 6520 個 task，共 6526 個。`do_generate_static_tar` 和 `do_generate_static_alltar` 這兩個打包步驟停下，因為簽章金鑰還是預設值 |
| 第 4 次（2026-12-23） | ✅ 5 分鐘編完 | 補上自己的簽章金鑰，6511 個 task 全部成功 |

- 第 2 次結束時磁碟用了 97 GB（開始前約 60 GB），還剩 48 GB，所以磁碟夠用，不夠的是時間。
- 第 2 次是 4 vCPU、開了 `rm_work`、幾乎沒有快取的情況。遠超過官方文件寫的 30 到 120 分鐘。
- 第 2 次編好的部分存成約 1.6 GB 的 shared state 快取，第 3 次有接上：需要的 3378 項裡有 3059 項直接沿用（約 90%）。第 3 次結束後快取約 2.3 GB。
- 第 3 次的錯誤訊息是 `SIGNING_KEY is the in-repo OpenBMC.priv`。OpenBMC repo 附的那把私鑰是公開的，所以這一版會拒絕用它簽 image，要換成自己的金鑰，做法見 [Step 8](#step-8一顆感測器從硬體走到-redfish)。`romulus` 的設定檔放行了公開金鑰，所以編 Romulus 不會遇到。
- 第 4 次只要 5 分鐘，是因為沿用第 3 次的快取：需要的 3371 項裡只有 17 項要重編。沒有快取時不會這麼快。
- 第 3 次和 runner 的時間、磁碟無關：結束時磁碟還剩 72 GB，程式也都編完了。

**編好的 `evb-ast2600` 開機後**

- **沒有到 Ready：** 等了 800 秒，`obmcutil state` 仍是 `NotReady`。log 裡 `Phosphor LED Group Management Daemon` 約每 110 秒啟動失敗一次，可能就是它擋住的，還沒確認。（2026-12-24 確認：是兩個原因的其中一個，見[後續清單](#後續清單)。）登入、Redfish、Web UI 和感測器不受影響。
- **感測器：** 照 [Step 8](#step-8一顆感測器從硬體走到-redfish) 的 JSON 和 `qom-set` 做，`tmp105` 在 `/machine/unattached/device[20]`。
- **image 在哪裡：** [第 4 次執行的頁面](https://github.com/poyilee1030/learn-openbmc/actions/runs/51261520491)最下面的 Artifacts，保留到 2027-03-23，要登入 GitHub 才能下載。SHA-256 `b132f10370ccd636f8c52c97163270f9ad780bde67a1c65b90a0d0669e60f0c1`。

使用的 image：Romulus `3.2.0-dev-396-g8be19ee475`，kernel 6.18.68，SHA-256 `f5a751da520ac2eefe4e7c5a739e0f523722b8d5c1961a8d6bffe350ed53aae4`。

**還沒實測：** Gerrit 頁面，以及上表沒列到的指令。

## 文件和現況不一樣的地方

| 文件說的 | 2026-12-22 的狀況 |
| --- | --- |
| [Web UI 教學](https://github.com/openbmc/docs/blob/master/development/web-ui.md)叫你在 Romulus 的 QEMU 開網頁 | [romulus.conf](https://github.com/openbmc/openbmc/blob/master/meta-ibm/meta-romulus/conf/machine/romulus.conf) 為了省 flash 已拿掉 Web UI |
| image 在 `build/tmp/deploy/...` | [setup](https://github.com/openbmc/openbmc/blob/master/setup) 預設用 `build/<machine>/tmp/deploy/...` |
| [cheatsheet](https://github.com/openbmc/docs/blob/master/cheatsheet.md) 寫 `busctl call <path> <interface> <object> <method>` | 正確順序是 service、object、interface、method |
| 用 `curl https://<bmc>/xyz/openbmc_project/...` 查資料 | bmcweb 的 [`rest` 選項](https://github.com/openbmc/bmcweb/blob/master/meson.options)預設關閉，改用 Redfish |
| [Add a New System](https://github.com/openbmc/docs/blob/master/development/add-new-system.md) 用 `_prepend_` 語法和 4.13 kernel | 語法是 `:prepend:`，kernel 是 [6.18](https://github.com/openbmc/openbmc/blob/master/meta-aspeed/recipes-kernel/linux/linux-aspeed_git.bb) |
| [Local CI build](https://github.com/openbmc/docs/blob/master/testing/local-ci-build.md) 只提到要裝 Docker | 還需要 Python 的 `sh` 套件 |
| [sdbusplus README](https://github.com/openbmc/sdbusplus/blob/master/README.md) 列了 Ubuntu 要裝的套件 | 還要 `python3-jsonschema`，少了它 `sdbus++` 會停在 `No module named 'jsonschema'`（2026-12-23 實測） |
| [cheatsheet](https://github.com/openbmc/docs/blob/master/cheatsheet.md) 說 core dump 預設關閉，要自己改 `core_pattern` | `851a1c4d56` 的 `evb-ast2600` 預設就會留，由 `systemd-coredump` 收，再放進 dump（2026-12-25 實測） |
| bmcweb 的 [TESTING.md](https://github.com/openbmc/bmcweb/blob/master/docs/TESTING.md) 叫你把執行檔複製到 `/tmp` | `/tmp/bmcweb` 是 bmcweb 自己用的目錄（`TemporaryFileSystem=`）。檔名也叫 `bmcweb` 的話會跑到目錄裡面，換不上去，測到的還是舊的。改叫別的名稱就好（2026-12-25 實測） |

## 決策記錄

| 日期 | 決定 | 原因 |
| --- | --- | --- |
| 2026-12-22 | Step 1 到 7 用 Romulus | 官方 CI 每次都測它，而且有現成 image |
| 2026-12-22 | Step 8 起用 `evb-ast2600` | QEMU 有溫度感測器和 EEPROM，device tree 也對得上 |
| 2026-12-22 | D-Bus 服務先在電腦上做，再進 image | 不用等編譯，改一次幾秒就能測 |
| 2026-12-23 | `boot-bmc.sh` 可以在 `--` 後面接一個指令，到 Ready 後執行，跑完才關機 | Step 3 起的測試都要一台開著的 BMC，不用各自處理開機和清理 |
| 2026-12-23 | 開機時間記兩個：從外面量的 Ready，和 systemd 自己記的 multi-user | 從外面量的包含一次 SSH，開機途中要 8 秒多；兩個一起看才分得出慢在哪裡 |
| 2026-12-23 | 門檻的比法照 dbus-sensors，設定有問題時比它嚴格：缺欄位、看不懂、同一個警告設兩次，都整份拒絕 | 比法一樣，Step 9 才能逐筆對照；設定寫錯時早點知道，比默默少一個警告好 |
| 2026-12-23 | 兩個版本用同一份測試，中間隔一層 adapter | 測試不碰任何一版的寫法，才能證明重寫沒有改變行為 |
| 2026-12-23 | `bmc-status` 的結束碼分成三種：一致 0、不一致 1、問不到 2 | 問不到不代表電源有問題，混在一起會變成假警報 |
| 2026-12-23 | 比三個說法：Redfish 的主機、Redfish 的機殼、IPMI | IPMI 和 Redfish 的機殼讀同一個 D-Bus 屬性，只比這兩個幾乎永遠一致；Redfish 的主機讀另一個，不同時要看得出是誰 |
| 2026-12-23 | `redfish-trace` 除了比值，也錄 D-Bus 上的對話，確認 bmcweb 真的問過那個 property | 主機和機殼平常都是 `Off`，只比值的話，追蹤表寫反了也看不出來 |
| 2026-12-23 | D-Bus 那一邊的值，用 bmcweb 剛才聽到的回答，不自己再讀一次 | 兩次讀取之間值可能剛好變了，例如開機失敗的那十幾秒，會把正常的變化誤報成不同 |
| 2026-12-23 | 追蹤表寫死 OpenBMC 的路徑，不像 `bmc-status` 從首頁走 | 它講的就是 OpenBMC 內部的名稱，換一家的 BMC 本來就不能用。只有韌體編號每個 image 不同，用問的 |
| 2026-12-23 | 開機計數器用 boot ID 判斷重開機，同一次開機只加一次 | 每次啟動就加一的話，服務當掉、被 systemd 重新啟動也會多算。Step 7 要求 `kill -9` 之後 `Count` 不變 |
| 2026-12-23 | 次數檔讀不到時不啟動，寫不進去時照樣服務 | 讀不到代表好的次數可能還在，不能蓋掉，也不能說一個假的數字。寫不進去時次數是對的，只是沒存成 |
| 2026-12-23 | 介面名稱用 `io.github.poyilee1030.BootCounter`，不放進 `xyz.openbmc_project` | 那是上游專案的名稱，要經過審查。ObjectMapper 只跳過 `org.freedesktop` 開頭的，所以 Step 11 一樣找得到（讀原始碼） |
| 2026-12-23 | `Count` 用 `uint64`，不照上游守則用 `size` | `size` 在 64 位元的電腦上和 32 位元的 BMC 上是不同的 D-Bus 型別，電腦上測過的不算數 |
| 2026-12-23 | sdbusplus 和 stdexec 用 Meson 的 wrap 下載，釘在 openbmc `6a1fa23` 用的 commit | Ubuntu 沒有套件；之後放進 image 時，兩邊是同一版 |
| 2026-12-23 | Step 6 的 openbmc 固定在 `851a1c4d56`，不是本文對照的 `6a1fa23` | Step 3、4 用的官方 image 就是這個 commit 編的，兩邊有差異時，不會是原始碼不同造成的。它比 `6a1fa23` 多九個 commit，sdbusplus 的版本沒變 |
| 2026-12-23 | 比兩個 image 時拆開來比每一個檔案，不只看開不開得了機 | 開得了機、Redfish 有回應，不代表沒有少東西。同一個 commit 編的，每一個不同的檔案都要說得出原因 |
| 2026-12-23 | 編譯腳本不替人改安全設定，被 AppArmor 擋住就停下來說有哪些做法 | 那會降低整台電腦的防護，由電腦的主人決定。另外準備了一份只放行 bitbake 的設定 |
| 2026-12-24 | 程式不放進 layer，recipe 用 `SRCREV` 指到這個 repo 的 commit | OpenBMC 的 layer 守則這樣要求，也是真的 recipe 的寫法。代價是改了程式要記得換，所以用測試比對 |
| 2026-12-24 | `SRC_URI` 用 `nobranch=1` | 改程式和換 `SRCREV` 在同一個 PR，合併前那個 commit 不在 `main` 上。用 merge commit 合併，它之後就會在 |
| 2026-12-24 | 加不加計數器只看有沒有 `meta-learn` 這個 layer，不另外設開關 | 拿掉 layer 就回到 Step 6 的 image，每個 byte 都相同，好對照 |
| 2026-12-24 | systemd unit 和 D-Bus 設定放在 layer，不放進 `boot-counter/` | 放進去的話，在電腦上編 Step 5 就要多裝 systemd 的開發套件。`meta-phosphor` 裡也有很多服務這樣放 |
| 2026-12-24 | 次數檔放 `/var/lib/boot-counter`，不放清掉可寫區時會留下來的 `/var/lib/obmc` | 可寫區清掉就是重新開始，次數也該從頭數 |
| 2026-12-24 | 斷電用 QEMU 的 `blklogwrites` 逐筆還原，不用隨機的時間點砍 | 每個位置都試得到，也能重現。Step 5 試過，隨機砍很難碰到危險的那一刻 |
| 2026-12-24 | Step 7 比開機時間用中位數，不比最慢的一次 | 同一個 image 每次開機本來就可以差十幾秒，第一次完整驗收碰到一次特別慢的，紅了一項。另外各開 60 次，平均只差 0.9 秒。每一次的秒數照樣印出來 |
| 2026-12-24 | `evb-ast2600` 也用 `851a1c4d56` 編，不用之前那個 image 的 `6a1fa23` | 和 Romulus 同一個 commit，兩台的行為不同時，不會是原始碼不同造成的 |
| 2026-12-24 | 感測器的設定和 `NotReady` 的修正都放在 `meta-learn`，用 `:evb-ast2600` 限定 | 一個 layer 就好，Romulus 的 image 每個 byte 都不變，編譯時會比 |
| 2026-12-24 | 沒有人提供的電源控制用 mask 遮掉「等」，不寫假的來騙它 | 假的會讓後面每一支服務都以為有電源可以控制。遮掉之後，結論是「問不到，當成沒開」，和事實相符 |
| 2026-12-24 | 簽章用的私鑰，檔名帶公鑰的 SHA-256 | BitBake 用檔名判斷是不是同一把。名稱固定的話，換了私鑰會沿用快取裡舊的公鑰 |
| 2026-12-24 | 比溫度時要剛好等於算出來的那一格，不用「誤差在 0.5 度內」 | 差一格就是有一層算錯，用誤差比會放過去 |
| 2026-12-24 | `boot-bmc.sh` 一律開 QMP，路徑用環境變數 `BMC_QMP` 給 `--` 後面的指令 | 之後的 step 也要改模擬的硬體。socket 在暫存目錄裡，只有自己連得到 |
| 2026-12-24 | 門檻的設定由工具去問 entity-manager，不寫在工具裡，也不讀 repo 的 JSON | 兩邊吃同一份，比的才是判斷。換了設定，工具不用跟著改 |
| 2026-12-24 | 逐筆比事件，不比最後的狀態 | 一次跳過兩個門檻、中間開了又關，最後的狀態都看不出來 |
| 2026-12-24 | 給函式庫的是 kernel 讀到的溫度（0.5 度一格），不是設定的溫度 | 它代替的是 dbus-sensors，要在同一個位置比。捨去是 Step 8 量過的事，混進來會變成假的差異 |
| 2026-12-24 | JSON 的 `Hysteresis` 一律寫出來 | 不寫的話是量程的 1%，數字藏在上游的程式裡 |
| 2026-12-24 | 驗收也檢查「同一個警告設兩次，服務會當掉」 | 教學頁寫了這件事。上游修好時，驗收會紅，才知道文件過時 |
| 2026-12-24 | 改溫度到 Redfish 的 `Health` 改變，中位數 1.5 秒以內。ROADMAP 沒有定，是量了才定的 | 量到的中位數是 0.5 到 0.6 秒，裡面有等滿一輪的 0.5 秒，再加問一次 Redfish。留兩倍多，給慢的機器 |
| 2026-12-24 | `Probe` 比 `BOARD_PRODUCT_NAME`，不比 `PRODUCT_PRODUCT_NAME` | 設定檔說的是電路板上有哪些晶片。同一塊板子裝進不同的產品，晶片還是一樣。上游的設定檔也是前者比較多（422 對 213 處） |
| 2026-12-24 | 換掉 QEMU 自己的 EEPROM，放一顆 `at24c-eeprom` | 原本那顆在 BMC 重開機時會清成 0，和真的不一樣，就試不到「開機時身分已經在」 |
| 2026-12-24 | `boot-bmc.sh` 開 `ast2600-evb` 時，預設先寫好這塊板子的 FRU | 真的板子出廠時就燒好了。不這樣的話，Step 8 和 Step 9 的指令和驗收都要改。要留空就加 `-e none` |
| 2026-12-24 | `tools/fru` 比 fru-device 嚴格：它看的那幾區，有任何一個 checksum 或長度不對，就算有問題 | 它是燒之前最後一次檢查。BMC 碰到一區的 checksum 錯照樣用，只寫在 log |
| 2026-12-24 | 驗收也檢查「`WriteFru` 會收下開頭 checksum 錯的 FRU」 | 教學頁寫了這件事。上游修好時會紅，才知道文件過時 |
| 2026-12-24 | 欄位放在 `Oem.poyilee1030_github_io`，不放進上游的 `Oem.OpenBmc` | Redfish 規格要求每個組織用自己的網域當名稱（DSP0266 的 9.8.3）。bmcweb 的文件也說，改過的 schema 不能再叫 OpenBMC |
| 2026-12-24 | 讀不到次數時，整塊 `poyilee1030_github_io` 都不出現，不管是什麼原因 | 次數是附加的，不能連累整頁。只留 `@odata.type` 或給 0，都會讓人以為問到了。上游的慣例是型別不對要回 500，這裡沒有照做 |
| 2026-12-24 | 改 bmcweb 用 patch 放在 `meta-learn`，不另外 fork | 上游不收自訂欄位，所以一定要自己留著。patch 只有五個新檔案和四行接線，換版本時容易看出衝突 |
| 2026-12-24 | 兩個 machine 的 bmcweb 都加，所以 `romulus-learn` 不再和 Step 7 的相同 | 開機計數器兩邊都有，Step 4 的驗收也只認得 Romulus。拿掉 layer 還是會回到 Step 6 的 image，每個 byte 都相同 |
| 2026-12-24 | 不檢查次數是誰給的 | 能搶走這個名稱的人，也能搶走 `State.Host` 或別的，只防這一個沒有用。要擋的話，該改的是登記名稱的那一方，見後續清單 |
| 2026-12-24 | 每一段的時間從外面量，不用 BMC 的 log | SPL 和 U-Boot 印的字沒有時間，kernel 的時鐘從它醒來才開始走，而且在這個 QEMU 裡走得比外面慢 |
| 2026-12-24 | 「和 Step 8 相符」定為同一次開機裡，各段加起來和 `boot-bmc.sh` 看到登入提示的時間差 1 秒以內 | Step 8 的秒數就是 `boot-bmc.sh` 量的，但秒數跟著 CPU 走，GitHub 每次給的機器不同，直接比兩次會時好時壞。碰到同一種 CPU 時另外比過，也相符 |
| 2026-12-24 | `systemd-analyze` 在電腦上執行，不裝進 image | 多裝一支程式就要重編 image，之前量的基準值也不能再比 |
| 2026-12-24 | 移走 Step 8 的 JSON，改成 EEPROM 留空（`-e none`） | 效果一樣，entity-manager 不認得板子就不會用它。不用改 image，也不用在 BMC 上搬檔案，那裡的 `mv` 還會失敗（`Invalid argument`） |
| 2026-12-24 | 練習用的 device tree patch 放在 `image/`，用 `-D 名稱` 才套，不放進 `meta-learn` | 它們故意把別人的板子寫錯。放進 layer 的話，`evb-learn` 會跟著變，前幾步的驗收就不對了 |
| 2026-12-24 | 不自己改 lm75 驅動，驗收分成「只換型號」和「寫過 `update_interval`」 | 原本定的標準是換了型號就變成 0.0625 度一格，量了才知道驅動有 bug。這一步要改的是 device tree，kernel 的修正上游已經有了，列在後續清單 |
| 2026-12-24 | 驗收也檢查「只換型號，還是 0.5 度一格」 | 教學頁寫了這個 bug。kernel 拿到修正時會紅，才知道文件過時 |
| 2026-12-23 | 第一份基線在 GitHub Actions 量，自己的電腦另外量一份 | 秒數跟著 CPU 走。同一個 image 和 QEMU，在 GitHub 給的不同機器上到 Ready 約 50 到 99 秒都有 |
| 2026-12-24 | 自己的驅動只做 9 bit，和 `national,lm75` 一樣 | 驗收要和內建的逐點相同。12 bit 的型號會碰到內建驅動的 bug（`05aaac8746c5`），比出來的不同就說不清是誰的錯。LM75 的手冊也說低 7 個 bit 沒有定義，本來就該丟掉 |
| 2026-12-24 | module 和 kernel 的設定放進 `meta-learn`，`evb-learn` 也會有。只有 device tree 的那一行用 `-D learn-lm75` | 兩個 image 只差型號，比的才是驅動。Step 15 也要用到。沒有人寫那個型號時，module 只是放著，不會載入 |
| 2026-12-24 | 自動載入用自己的一條 udev 規則，不重編 systemd 打開 `kmod` | 重編 systemd 會讓幾乎每一支服務都跟著重編。規則做的事一樣：kernel 說有新裝置，就請 `modprobe` 找驅動 |
| 2026-12-24 | `learn-lm75/` 用 GPL-2.0-only | hwmon 的函式只開放給 GPL 的 module。repo 的其他部分還是沒有選授權 |
| 2026-12-24 | 換算在電腦上測，用幾個小檔案代替 kernel 的標頭檔，不用 KUnit | KUnit 要先編一份 kernel。這裡要測的只有兩個函式，不到一秒就跑完 |
| 2026-12-25 | machine 叫 `learn-board`，自己一個 layer `meta-learn-board`，不放進 `meta-learn` | 分法是「換一塊板子還要嗎」。`meta-learn` 一個字都沒改，所以 Romulus 和 `evb-ast2600` 的 image 不受影響 |
| 2026-12-25 | 用 `MACHINEOVERRIDES` 借 `evb-ast2600` 的設定，不複製一份 | QEMU 裡的晶片真的一樣。複製的話，改了一邊忘了另一邊，沒有人會提醒。上游 IBM 的 `pstbmc` 也是這樣借 `p10bmc` |
| 2026-12-25 | device tree 只打開板子上有的，用 patch 放在 layer，不送上游 | 這是假想的板子，上游不會收。評估板開了 14 條 I2C 和 4 個網路孔，這裡是 2 條和 1 個 |
| 2026-12-25 | 驅動還是 module，讀溫度的服務啟動前先 `modprobe` | 編進 kernel 順序最固定，但 Step 14 的驗收要卸載和重新載入。udev 規則也留著，拿掉只會讓登入提示快 2 秒，`Ready` 不變 |
| 2026-12-25 | `phosphor-wait-power-off@.service` 不等，也不問任何人 | 這塊板子沒有接電源，電從來沒有開過。寫一支假的電源控制，會讓後面每一支服務都以為真的有 |
| 2026-12-25 | 「前面所有 step」不包括 Step 2、5、6 | Step 2 和 5 只用到電腦，Step 6 是拿 Romulus 和官方的比，都和 machine 無關。ROADMAP 沒有寫清楚，是這一步定的 |
| 2026-12-25 | Step 3 和 4 的驗收，剛到 `Ready` 問不到時會等，兩邊說的不同不等 | 用 entity-manager 的板子，機殼要先認出來才有，本來就會晚幾秒。值不同代表真的有錯，等了會把它蓋過去 |
| 2026-12-25 | 「從乾淨的 clone」沿用編好的快取 | 完全從零開始，GitHub 的機器一次編不完。快取照內容比對，不會把錯的拿來用 |
| 2026-12-25 | 計數器多了「存不進去時，過一陣子再試」，crash 放在這裡 | 原本的計數器沒有「等一陣子才執行」的 callback，放不出 lambda 抓錯東西的 bug。這也是 Step 5 留下的缺口：寫不進去時只說一聲，沒有人會再試 |
| 2026-12-25 | bug 只在 `image/learn-board-crash.patch`，用 `-D crash` 才套 | 留在程式裡用 `#ifdef` 切換的話，有機會被編進正式的 image。patch 套不上去會停下來 |
| 2026-12-25 | 「指到正確的檔案和行號」定為：寫錯的那一行（`src/counter.cpp` 的 `[this] { run(); }`）一定要在 gdb 的 backtrace 裡 | ROADMAP 沒有寫是哪一行。原本還要求最上面那一層也要對，實測後拿掉：同一個 bug 17 次停在五個不同的地方，只有這一行每次都在。行號從套了 patch 的原始碼找，不寫死 |
| 2026-12-25 | core 裡沒有 build ID 時，比 BMC 上的執行檔。只有 dump 時照樣看，但會說沒有核對 | OpenBMC 給 AST2600 的 kernel 設定不把它放進 core。改設定要重編 kernel，列在後續清單 |
| 2026-12-25 | cross gdb 用 Ubuntu 的 `gdb-multiarch`，不編 SDK 的 | 一個 `apt install` 就有，看得懂 ARM 的 core。SDK 要另外編，沒有試 |
| 2026-12-25 | 除錯資訊留在電腦，不放進 image；用工具核對 build ID，不同就不給行號 | flash 放不下。沒有核對的話，gdb 會印出看起來正常、其實是錯的行號 |
| 2026-12-25 | 真的 crash 在 `learn-board` 上重現，拿掉 Step 15 補的那支服務，不另外編 `evb-learn` | 原因一樣，少編一個 image。同一份除錯資訊就能看別人的程式 |
| 2026-12-25 | 每個 PR 的檢查沿用 `verify-roadmap.yml` 這個檔名，名稱改成「Every PR」 | ROADMAP 就是這樣寫的。它原本確認這份文件寫得對不對，那次的結果和當時的檔案都留著連結 |
| 2026-12-25 | 開機檢查用 Step 16 編好的 image，只把開機計數器換成這個 PR 編的 | 重編 image 沒有快取要好幾個小時。代價是 recipe、kernel 和 device tree 的改動看不到，那些還是靠每一步自己的 workflow |
| 2026-12-25 | 交叉編譯用一個只有名稱的 `libsystemd.so`，不裝 ARM 的 | 裝 ARM 的要改整台電腦的 apt 來源。連結時只看名稱和版本，執行時用的是 BMC 上真的那一份 |
| 2026-12-25 | `test_accept_step05.py` 不放進每個 PR，留給 `step05.yml` | 它要十分鐘，測的是驗收腳本抓不抓得到壞的計數器。那兩個都沒改的話，結果不會變 |
| 2026-12-25 | 「連跑十次」定為：同一個 commit 上，整組檢查手動觸發十次，全部第一次就綠 | ROADMAP 沒有寫清楚是跑什麼、紅了能不能重跑，是這一步定的。中間紅過的也要算進去 |
| 2026-12-25 | Step 18 選 bmcweb 的 `StopBootOnFault`，不選影響更大的 `startMultiFragmentHandle()` | 註解已經寫了該怎麼做，不用先和 maintainer 討論設計。單元測試和 QEMU 都測得到，改的只有一個運算子，適合當第一個 |
| 2026-12-25 | 分成兩個 commit：先搬，再修 | 修正只剩一行，看得出改了什麼。上游的 maintainer 對類似的改動要求過 |
| 2026-12-25 | patch 不簽名，作者寫 `Your Name`；驗收把「還沒簽」列成 ⏳，不算沒過 | `Signed-off-by` 是本人的法律聲明，不能代簽。標成 ✅ 會以為好了 |
| 2026-12-25 | patch 留著 `Co-Authored-By`，說明是 AI 幫忙寫的 | OpenBMC 沒有規定，但 reviewer 會問，已經合併的改動也有人這樣標。要不要留，送的人決定 |
| 2026-12-25 | 「格式檢查和單元測試全過」用官方的 Docker 流程，每個 commit 各跑一次 | Gerrit 上一個 commit 是一個改動，Jenkins 分開測。只測最後一個，看不出第一個單獨過不過 |
| 2026-12-25 | `gerrit-mirror` 放在 `upstream/`，不放 `tools/` | 改到 `tools/` 會觸發 Step 15 的十三台機器，它和 BMC 無關 |
| 2026-12-25 | 官方的 Docker 流程不放進每個 PR | 它的工具和函式庫都是上游最新的，紅了可能是上游改了。第一次要四十分鐘左右，下載 Ubuntu 還會被限流 |

## 後續清單

做某個 step 時發現、但不屬於那個 step 的事，先記在這裡。

- [x] Step 7：`boot-counter` 要從 system bus 登記名稱，session bus 不管權限，所以還沒碰過這一關。先確認 OpenBMC 的 D-Bus 設定准不准，或要不要自己附一份（Step 5 發現）。**結果：** `dbus-perms` 的 `org.openbmc.conf` 准任何人登記任何名稱，所以不附也能跑。還是附了自己的，只開給 `root`，沒有那一份時也能跑
- [x] Step 7：次數檔的目錄要先存在，服務不會自己建。可以用 systemd 的 `StateDirectory=`（Step 5 發現）。**結果：** 用了，目錄是 `/var/lib/boot-counter`
- [x] Step 7：斷電只推論過，沒有實測。放進 image 之後，可以在呼叫 `Reset` 的途中直接關掉 QEMU，再開機看次數檔（Step 5 發現）。**結果：** 每一筆 flash 寫入之間都試過，次數不是舊的就是新的，沒有壞過
- [x] Step 7：sdbusplus 的 `request_name()` 會把名稱從舊的那一支搶過來，兩支都不會報錯。`Type=dbus` 的服務被搶走名稱時，systemd 會怎麼做要看一次（Step 5 實測到兩支都還活著）。**結果：** systemd 還是說 `active (running)`，客戶端卻在跟另一支說話。等搶名稱的那支結束，名稱沒有人用了，systemd 才重新啟動原本的服務
- [x] Step 12：Romulus 和 `evb-ast2600` 的 image 都沒有 `systemd-analyze`，改用 `journalctl` 和 `systemctl show` 的時間（Step 1 發現）。**結果：** 不用改。它可以在電腦上執行，隔著 SSH 問，BMC 只要有 `systemd-stdio-bridge`，兩個 image 都有
- [x] Step 8：`boot-bmc.sh` 寫死 `romulus-bmc` 和 256 MiB，換 `evb-ast2600` 時要加選項（Step 1 發現）。**結果：** 加了 `-M`，不是 Romulus 時用 QEMU 預設的記憶體大小
- [x] Step 8：`evb-ast2600` 開機後停在 `NotReady`，先查 LED 服務為什麼一直啟動失敗。`boot-bmc.sh` 是等 Ready，在這台上會等到逾時（編 image 時發現）。**結果：** 有兩個原因。LED 服務沒有設定檔，會一直逾時、重來；另外 `phosphor-reset-chassis-running@0` 在等 D-Bus 上的 `/org/openbmc/control/power0`，這塊板子沒有人提供，也沒有時限。只修 LED 還是 `NotReady`，兩個都從 `meta-learn` 處理之後就到得了
- [x] Step 4：剛到 Ready 時，IPMI 的 `sel list` 有 2 筆，Redfish 的 `EventLog` 是 0 筆；`sdr list` 有 135 個感測器（132 個停用），Redfish 的 `Sensors` 是空的。找出兩邊各從哪裡拿資料（Step 3 發現）。**結果：** 事件，IPMI 讀 D-Bus 的 `Logging`，Redfish 讀 `/var/log/redfish*`，這台沒有那種檔案。感測器，IPMI 用編 image 時寫好的清單，Redfish 找掛在機殼底下的，這台的四個感測器都沒有掛上去
- [x] Step 4 之後：Romulus 在 QEMU 裡開不了主機，需要主機開著的練習要換方法，例如直接改 D-Bus 的狀態，或換一台 machine（Step 3 發現）。**結果：** 用 `busctl set-property` 把 `CurrentHostState` 改成 `Running`、`CurrentPowerState` 改成 `On`，Redfish 和 IPMI 就都說是開的，45 秒後也沒變回去。做法在 Step 4 教學頁的 4.8
- [x] Step 11：bmcweb 的同一頁裡，每個欄位失敗時的做法不同（略過、500、404）。加自己的欄位時選「略過」，但不能留下會誤導人的預設值，像 `Status.State` 那樣（Step 4 實測）。**結果：** 整塊都不出現。驗收會比對其他欄位，停掉前後一個都不能變
- [x] Step 18：可以送上游的題目。bmcweb `systems.hpp` 的 `getStopBootOnFault` 寫 `ec.value() != EBADR || ec.value() != host_unreachable`，永遠成立，所以停掉 `Settings` 時整頁回 500，和註解說的「不算錯誤」相反。2026-12-23 的 `master` 還是這樣，動手前再確認一次（Step 4 發現）。**結果：** 準備好了，在 `upstream/bmcweb`，還沒送出。`master` `f4630db0`（2026-12-24）還是這樣
- [x] Step 17：`verify-boot.sh` 自己開機的那一段可以改用 `boot-bmc.sh ... --`（Step 1 發現）。**結果：** 改了，也順便改成檢查這個 PR 編的開機計數器
- [x] Step 9：和 dbus-sensors 比的時候，要先處理兩個已知差異。沒寫 `Hysteresis` 時它用量程的 1%，Step 2 的函式庫用 0；它在不同欄位出錯時，有的跳過、有的停止（Step 2 讀 `Thresholds.cpp` 發現，還沒實測）。**結果：** 都實測了，1% 是 2.55 度。另外有兩種設定會讓它當掉，見 `docs/baseline.md`
- [x] Step 17：改 `tests/` 裡任何檔案，都會觸發 Step 1 的開機驗收，約 15 分鐘。要把 `step01.yml` 的 `paths` 改成只看自己的檔案（Step 2 發現）。**結果：** 改了。`step15.yml` 也有一樣的問題：加一支新的 `accept-stepNN.sh` 就會開十三台機器，一起改掉。`tests/test_workflows.py` 會檢查
- [ ] 可以送上游的題目（Step 18 沒選；2026-12-25 讀過 `master` 的原始碼，還是這樣）。phosphor-logging 的 `tools/elog-gen.py` 和 phosphor-inventory-manager 的 `pimgen.py` 用 `os.walk()` 收集 YAML，沒有排序，所以每台機器編出來的程式碼順序不同，內容就不能重現。先確認上游的 `master` 還是這樣（Step 6 發現）
- [ ] `meta-phosphor` 的 `os-release.bbappend` 看 `BUILD_REPRODUCIBLE_BINARIES` 決定 `BUILD_ID` 要不要固定，但 Yocto 4.0 起就沒有這個變數了，`851a1c4d56` 裡也沒有別的地方設它，所以 `BUILD_ID` 一定是編譯的時間（Step 6 讀原始碼發現）
- [x] Step 7：重編前先跑 `devtool status`。還有沒收掉的 recipe 時，編出來的是改過的版本。`build-image.sh` 會擋，自己下 `bitbake` 不會（Step 6 發現）。**結果：** `-L` 也會擋，指令寫在教學頁的 7.4
- [ ] Step 6 的驗收比開機時間，還是每一次都要在容差裡，偶爾會因為一次特別慢而紅。改成和 Step 7 一樣比中位數（Step 7 發現）
- [x] Step 12：登入提示很穩，Ready 每次卻可以差十幾秒，有一次慢了 20 秒，沒有重現。拆時間時看是哪一支服務在等（Step 7 量到，原因沒查）。**結果：** 只有第一次開機會這樣，同一份 flash 再開就穩定。忽快忽慢的是產生 SSH 金鑰，要靠運氣；固定變慢的主要是 `/etc` 裡第一次才建立的檔案。慢 20 秒的那次還是沒有重現，見 `docs/baseline.md`
- [ ] 選一個授權，放 `LICENSE` 檔案。Step 14 的 `learn-lm75/` 已經是 GPL-2.0-only，因為 kernel 要求，其他部分還沒有決定。沒有的話，別人不能用這裡的程式，recipe 也只能寫 `LICENSE = "CLOSED"`，bitbake 會警告它快要淘汰了（Step 7 發現）
- [x] Step 11：bmcweb 讀到的次數可能是別人給的，因為名稱會被搶走，而 Romulus 的 D-Bus 設定准任何人登記。加欄位時想清楚要不要管這件事（Step 7 發現）。**結果：** bmcweb 這邊不管。實測過，被搶走時 Redfish 會說別人給的數字，沒有任何警告
- [x] Step 16：服務連續當掉時，30 秒內第三次啟動會被 systemd 拒絕，要 `systemctl reset-failed` 才能再啟動。做 crash 練習時會碰到（Step 7 實測） **結果：** 驗收和教學頁的 16.7 都會做一次。當掉後 systemd 自己拉起來的那次也算在內
- [ ] 真的更新一次韌體，看 `/var/lib/boot-counter` 會不會照 `obmc-init.sh` 的名單被清掉。目前只讀過原始碼（Step 7 發現）
- [x] Step 10：在 BMC 上改了 JSON，要先停掉 entity-manager、刪掉 `/var/configuration/system.json` 才會生效。停掉它時 hwmontempsensor 也會停，要一起啟動（Step 8 實測）。**結果：** 改 JSON 還是要這樣做。換 EEPROM 的內容則不用，entity-manager 每次都會重新比
- [x] Step 9：每 40 次改溫度，常有一次 Redfish 要 3 到 6 秒才看得到，那時 sysfs 沒有變慢。寫警告的測試時逾時不要抓太緊，也順便查是哪一支服務慢（Step 8 發現）。**結果：** 不是這條路上的服務。`systemd-hostnamed` 和 `systemd-timedated` 閒置後自己結束，那幾秒整台 BMC 都很忙。只在 `Ready` 之後的頭一分鐘發生
- [x] Step 13：這塊板子的 device tree 寫 `national,lm75`，所以溫度 0.5 度一格。換成 12 bit 的型號，看是不是變成 0.0625 度一格（Step 8 發現）。**結果：** 只換型號不會。kernel 認得 `ti,tmp105` 是 12 bit，驅動卻沒有把設定寫進晶片，42.3 度還是讀到 42。再寫一次 `update_interval` 就變成 42.25，四層都一樣。這是驅動的 bug，見下面那一項
- [ ] `evb-ast2600` 的主機開不起來：`obmcutil poweron` 之後 `obmc-power-start@0` 失敗，因為沒有電源控制。需要主機開著的練習，先照 Step 4 直接改 D-Bus 的狀態（Step 8 實測）
- [x] Step 17：`test_accept_step03.py` 的 `test_timeline_has_one_line_per_change` 靠時間差，GitHub 的機器忙的時候會少一行而紅，和改了什麼無關。做自動化之前先改掉（Step 8 時碰到一次）。**結果：** 改了，見 `docs/baseline.md`。另外加了一條故意讓它問得很慢的測試，改之前一定會紅
- [ ] 把 `ThresholdAsserted` 存成 Redfish 的事件紀錄，例如加上 [phosphor-sel-logger](https://github.com/openbmc/phosphor-sel-logger)。現在沒有人聽，警告過去就查不到了（Step 9 發現）
- [ ] 可以送上游的題目（Step 18 沒選；2026-12-25 讀過 `master` 的原始碼，還是這樣）。dbus-sensors 碰到同一個警告設兩次，或 `Value` 是文字，整支服務會當掉，其他感測器也跟著不見。先確認上游的 `master` 還是這樣（Step 9 實測，`9cbe163`）
- [x] Step 16：hwmontempsensor 有一個一定會當掉的設定（同一個警告設兩次），可以拿來練習看 core dump。BMC 上已經有 `coredumpctl`，但檔案在十幾秒後就被清掉了，要先弄清楚原因（Step 9 發現） **結果：** 不是被清掉，是被收走。`phosphor-dump-manager` 看到新的 core 就執行 `dreport`，它把 core 放進 `/var/lib/phosphor-debug-collector/dumps/` 的一包 dump，再刪掉原來的。練習改用開機計數器和下面那個真的 crash，沒有用到這個設定
- [ ] Actions 的快取只有同一個分支和 `main` 看得到，所以每個 step 的分支第一次編 `evb-ast2600` 都要四十到七十分鐘。在 `main` 上手動跑一次最新的 build，之後的分支就接得到（Step 9 發現）
- [ ] 可以送上游的題目（Step 18 沒選；2026-12-25 讀過 `master` 的原始碼，還是這樣）。fru-device 的 `WriteFru` 只檢查每一區，不檢查開頭的 checksum，所以會寫進一份它自己讀不到的 FRU。先確認上游的 `master` 還是這樣（Step 10 實測，entity-manager `bf230e1`）
- [ ] 讓 Redfish 顯示廠牌、型號、料號和序號：在 entity-manager 的 JSON 加上 `xyz.openbmc_project.Inventory.Decorator.Asset`，值用 `$BOARD_MANUFACTURER` 這種寫法從 FRU 帶過來。現在 `Chassis/QEMU_Board` 沒有這些欄位（Step 10 發現）
- [ ] 讓開機計數器的名稱不能被搶走。sdbusplus 的 `request_name()` 一定會帶 `SD_BUS_NAME_ALLOW_REPLACEMENT`，也就是准別人取代自己。改成直接呼叫 `sd_bus_request_name()`、不帶那個旗標，後來的就搶不走（Step 11 讀原始碼，還沒試）
- [ ] 開機計數器卡住（還在，但不回答）時，`Managers/bmc` 要等 25 秒才回答，那是 sd-bus 預設的時限。那一頁的其他欄位也一樣，誰卡住都要等。上游沒有另外設時限（Step 11 實測）
- [ ] 可以送上游的題目（Step 18 沒選；2026-12-25 讀過 `master` 的原始碼，還是這樣）。bmcweb 的 `startMultiFragmentHandle()`（`query_param.hpp`）合併 `Oem` 的子 handler 時只搬 JSON，沒有搬狀態碼和 `If-None-Match`。所以主 handler 的 500 會變成 200，內容裡有 `error`；`Managers/bmc` 也永遠不會回 304，別的頁面會。2026-12-22 的 `master` 還是這樣（Step 11 用單元測試和 BMC 確認）
- [ ] 把 lm75 驅動的修正 `05aaac8746c5` 拿進來。kernel 6.18.68 的 `lm75_write_config()` 忘了把要設成 1 的 bit 放進 mask，所以 TMP105、TMP75 這類型號一直停在 9 bit。上游 2026 年 5 月修好了，6.18 的穩定版（看到 6.18.71）和 OpenBMC 的 `dev-6.18` 都還沒有。Step 14 沒有碰到它，因為兩邊都只用 9 bit；可以請穩定版收下（Step 13 實測和讀原始碼）
- [x] Step 15：讓讀溫度的服務保證等得到驅動。module 是 udev 在背景載入的，`hwmontempsensor` 啟動時只找一次，沒找到就要重新啟動它才看得到。QEMU 上 16 次都是驅動先到，早 13 到 25 秒，但這是時間剛好夠。可以把驅動編進 kernel，順序就固定了，或讓服務等驅動（Step 14 量到）。**結果：** 選後者，只給 `learn-board`：服務啟動前先請 `modprobe` 載入。`rmmod` 之後只重新啟動服務，驅動就會回來。`evb-learn-lm75` 還是靠時間剛好
- [x] Step 15：打開 module 之後，登入提示晚了 2 秒，再用自己的驅動，總共晚 3 到 5 秒。猜是 udev 為每個 I2C 裝置跑一次 `modprobe`，沒有查。可以先拿掉 `80-learn-modprobe.rules` 再量一次（Step 14 量到）。**結果：** 猜錯了，`modprobe` 跑很多次只佔 0.4 秒。以登入提示的服務在 BMC 時鐘上第幾秒啟動來看（各開 12 次的中位數），打開 module 多 1.7 秒，分散在整段開機；載入自己的驅動再多 2.1 秒。拿掉 `80-learn-modprobe.rules`、讓服務自己載入，登入提示快 1.6 到 2 秒，`Ready` 沒有變快，所以沒有拿掉
- [x] Step 16：不用自己做 crash，`evb-ast2600` 上就有一個真的：`obmcutil poweron` 之後約六秒，`phosphor-host-state-manager` 一定會當掉，因為少了 `phosphor-wait-power-off@.service`。`learn-board` 補上了，要用 `evb-learn` 才看得到（Step 15 發現） **結果：** 看過了，在 `learn-board` 上刪掉那支服務就能重現，不用另外編 `evb-learn`。是 SIGABRT，但 gdb 的 backtrace 裡沒有 `throw` 的那一行：例外往外傳，碰到 sdbusplus 的 `matchCallback` 宣告成 `noexcept`，程式就結束了，丟出來的那幾層已經收掉。從 stack 的殘留還找得到：`host_state_manager.cpp:161`，在 `executeTransition()` 裡。原因要靠 log 補上
- [ ] 可以送上游的題目（Step 18 沒選；2026-12-25 讀過 `master` 的原始碼，還是這樣）。`phosphor-host-state-manager` 自己決定重試時，systemd 說找不到服務，`executeTransition()` 記下錯誤後又丟出去，沒有人接，整支程式就結束。少一個設定不應該這樣。先確認上游的 `master` 還是這樣（Step 15 實測，`5e57c000`）
- [ ] `evb-learn` 要不要也補上 `phosphor-wait-power-off@.service`。Step 15 只補了自己的板子，`meta-learn` 沒有動（Step 15 發現）
- [ ] `step14-build.yml` 有時存不到快取：bitbake 的 hash server 還沒關就開始打包，檔案不見，整份都沒有存，執行頁面還是綠的。`step15-build.yml` 會先等它關，前面幾個 step 的還沒有改（Step 15 發現）
- [ ] 查載入驅動為什麼要兩秒。猜是 QEMU 要重新翻譯 kernel 的程式，真的板子可能不會（Step 15 量到）
- [ ] 讓 Redfish 拿得到 dump：打開 bmcweb 的 `redfish-dump-log`，再確認 `LogServices/Dump` 的內容。現在回 404，要用 SSH 拿（Step 16 發現）
- [ ] 讓 core 帶著 build ID：在 kernel 設定打開 `CONFIG_CORE_DUMP_DEFAULT_ELF_HEADERS`，看 core 會變大多少。OpenBMC 給 AST2600 的設定是關的，所以只拿到一包 dump 時，沒辦法確認除錯資訊對不對（Step 16 發現）
- [ ] 當掉又自己好的服務沒有人通知。看能不能把它變成 Redfish 的事件紀錄（Step 16 發現）
- [ ] 大的 core 存不到：`systemd-coredump` 先不壓縮寫進 22 MB 的可寫區，放不下就整個沒有（48 次有 4 次）。可以試把 `/var/lib/systemd/coredump` 放到記憶體，那樣它會邊收邊壓。另外，壓縮後放不進 200 KB 的 dump 時會怎樣，只讀過原始碼（Step 16 發現）
- [ ] Step 7 的「Reset 之後馬上斷電」偶爾會紅，是量的方法有問題，不是計數器。QEMU 告訴 BMC 寫好了的時候，還沒真的寫進電腦上的檔案（`hw/block/m25p80.c` 用 `blk_aio_pwritev`），這時砍掉 QEMU，那幾筆就不見了。[量過](https://github.com/poyilee1030/learn-openbmc/actions/runs/51695705350)：平常 `Reset` 回來時約 10 筆幾乎都寫好了；硬碟忙的時候 25 次都沒寫完，只有 3 到 8 筆。可以改成等寫入的筆數不再增加才斷電，但要想好怎麼還抓得到「沒有 `fsync`」（Step 16 發現）
- [ ] `learn-board` 每次開機的 MAC 位址都不同。真的板子要從 EEPROM 或 U-Boot 的設定帶進來（Step 15 發現）
- [ ] `tools/image-diff` 只看得懂 Romulus 的 image，`evb-ast2600` 的要另外拆（Step 13 發現）
- [ ] 找出第一次開機時，`/etc` 裡是哪一個檔案讓 `Ready` 晚了 3 到 14 秒。已經知道不是 `machine-id` 和 `.updated`，可以從 `group`、`shadow` 這幾個帳號的檔案開始，一次刪一個（Step 12 只分到「`/etc` 裡金鑰以外的檔案」）
- [ ] 讓第一次開機快一點：把產生 SSH 金鑰改成不擋 `multi-user.target`。要先想清楚，`Ready` 之後 SSH 還不能用的那幾秒，驗收腳本受不受影響（Step 12 發現）
- [ ] 之後在 BMC 上計時的驗收，如果用的是 `ast2600-evb`，要記得換算，或改成在電腦上計時（Step 12 發現時鐘差 1.2 倍）
- [ ] 每個 PR 的開機檢查用的 image 會過期（2027-03-25）。之前要重編一次 `learn-board`，把 `verify-roadmap.yml` 和 `step16.yml` 的編號一起換掉（Step 17 發現）
- [ ] 檢查紅了，GitHub 還是可以按合併。要真的擋住，得在 repo 的設定替 `main` 加規則，把「Every PR」的每一項列成必過（Step 17 發現，設定沒有改）
- [ ] 官方的整合測試 [openbmc-test-automation](https://github.com/openbmc/openbmc-test-automation) 還沒試。它用 Robot Framework，對著一台開好的 BMC 跑（Step 17 只讀過說明）
- [ ] 定期跑一次 `scripts/docker-unit-test.sh`，提早知道上游的 sdbusplus 或工具變了。現在要自己記得跑（Step 17 發現）
- [ ] 每個 PR 的檢查，偶爾會卡在 `apt` 下載套件：40 次 `tests` 裡有兩次花了十分鐘以上，測試本身沒有變慢。工作的時限是 20 分鐘，再慢一點就會紅。可以把套件放進快取，或只給安裝那一步比較長的時限（Step 17 量到）
- [ ] `scripts/test-bmcweb.sh` 下載 recipe 時沒有重試，GitHub 回一次 503 就整個停下來（Step 17 碰到一次，重跑就好）
- [ ] 決定要不要把 `upstream/bmcweb` 送出去。要送的話，先跑 `scripts/accept-step18.sh -q`，確定還套得上、沒有人先修好（Step 18 準備好的）
- [ ] 在真的板子上試一次那個修正。上游的 `TESTING.md` 希望用真的硬體，目前只有 QEMU（Step 18）
- [ ] `step18-build.yml` 用的快取 2027-01-06 過期、官方 image 2027-03-23 過期。之後要重跑，先跑一次 Step 6 build，換掉編號（Step 18）
- [ ] 風扇控制：[phosphor-pid-control](https://github.com/openbmc/phosphor-pid-control)，要先確認 QEMU 能不能模擬風扇轉速
- [ ] MCTP 和 PLDM：[設計文件](https://github.com/openbmc/docs/blob/master/designs/mctp/mctp.md)，要先找到能在 QEMU 裡模擬的對象
- [ ] 韌體更新：[Code update](https://github.com/openbmc/docs/blob/master/architecture/code-update/code-update.md)

## 其他資源

- [OpenBMC 文件首頁](https://github.com/openbmc/docs/blob/master/README.md)：有 mailing list 和 Discord 的連結
- [OpenBMC Guide Tutorial](https://michaeltien8901.github.io/openbmc-guide-tutorial)：非官方的英文教學，沒有逐一查證，和官方不同時以官方為準
