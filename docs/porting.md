# 移植筆記：真的板子還要做哪些事

`learn-board` 是一塊假想的板子，在 QEMU 的 `ast2600-evb` 上跑。拿到真的板子和電路圖之後，還要做下面這些。

這一頁是讀原始碼整理的，**沒有在真的板子上做過**。對照的是 openbmc `851a1c4d56` 裡一塊真的、很小的板子：ASRock E3C246D4I 的 [`meta-e3c246d4i`](https://github.com/openbmc/openbmc/tree/851a1c4d5605b765f46a49ae054e1ff898a803fe/meta-asrock/meta-e3c246d4i)，和它的 [device tree](https://github.com/openbmc/linux/blob/5127917e2a7c75128496fc1f19809501e6854527/arch/arm/boot/dts/aspeed/aspeed-bmc-asrock-e3c246d4i.dts)。它用的是 AST2500，做法相同。

## 照這個順序

前一項沒好，後一項就沒辦法試。

1. **console 有字。** 先確認 BMC 的 console 接在哪一個 UART，再看 U-Boot 有沒有印東西
2. **記憶體和 flash 穩定。** 型號、大小和 EVB 不同時，U-Boot 要跟著改
3. **kernel 起得來，網路通。** 之後就能用網路換 kernel，不用每次燒 flash
4. **一條一條加 I2C。** 每加一條，先用 `i2cdetect` 和電路圖對過，再寫進 device tree
5. **感測器、風扇、LED。**
6. **開關主機的電源。** 接錯會傷到硬體，留到前面都穩定了再做
7. **和主機講話。** console、IPMI、BIOS 的 POST code

## 從電路圖查什麼，寫到哪裡

「這次」是 `learn-board` 怎麼過關的。

| 從電路圖查 | 寫到哪裡 | 這次 |
| --- | --- | --- |
| 記憶體的型號和大小 | U-Boot 的設定，還有 device tree 的 `memory` | 用 EVB 的 U-Boot，QEMU 有 1 GiB |
| flash 多大、幾顆、接在哪個片選 | `FLASH_SIZE`，device tree 的 `&fmc` 和分區表 | 64 MB 一顆，用 kernel 附的分區表 |
| console 是哪一個 UART | machine 設定的 `SERIAL_CONSOLES`，device tree 的 `chosen` | UART5 |
| 網路接哪個 MAC，中間是 PHY 還是和主機共用（NC-SI） | device tree 的 `&macN` | MAC0 加一顆 PHY |
| MAC 位址存在哪裡 | E3C246D4I 放在 EEPROM，用 `nvmem-cells` 指過去 | 沒有做，每次開機都隨機產生 |
| 每一條 I2C 上有什麼、位址、有沒有開關（mux） | device tree 的 `&i2cN`。會換的卡和零件交給 entity-manager | 兩條，各一顆晶片 |
| 板子的身分（FRU）在哪顆 EEPROM | entity-manager 的 JSON 裡的 `Probe`。出廠時要把內容燒進去 | `boot-bmc.sh` 每次開機後替你寫 |
| 每一支 GPIO 接到哪裡、高電位還是低電位有效 | device tree 的 `gpio-line-names`，名稱照 [OpenBMC 的規則](https://github.com/openbmc/docs/blob/master/designs/device-tree-gpio-naming.md) | 一支都沒有接 |
| 電源按鈕、電源好了的訊號、重置 | 電源控制的設定，E3C246D4I 是 `x86-power-control` 的 `power-config-host0.json` | 沒有電源控制。把開機時等它的服務遮掉，再補一支不用等的關機服務，見下面 |
| 風扇的轉速和 PWM 接到哪裡 | device tree 的風扇節點，加上 [phosphor-pid-control](https://github.com/openbmc/phosphor-pid-control) 的設定 | 沒有風扇 |
| 電壓接到哪一個 ADC、分壓電阻多大 | device tree 的 `&adc`，換算的比例寫在 entity-manager 的 JSON | 沒有 |
| LED 接在哪裡 | device tree 的 `gpio-leds`，加上 `led-group-config.json` | 給一份空的 |
| 和主機之間走 LPC 還是 eSPI，IPMI 用哪個位址 | device tree 的 `&kcsN`、`&vuart`，加上 `obmc-console` 的設定 | 沒有主機 |

### 電源控制最容易漏

OpenBMC 的開關機流程指名要一支 `phosphor-wait-power-off@.service`，卻沒有附，因為怎麼知道電關好了，每塊板子都不同。少了它，編得過，BMC 也會到 Ready，要等到主機第一次開機失敗、流程要先關電再重試，才會出事：`phosphor-host-state-manager` 當掉，Redfish 的 `Systems/system` 有十秒左右回 500。

`learn-board` 補了[一支](../meta-learn-board/recipes-phosphor/state/phosphor-state-manager/phosphor-wait-power-off@.service)，它不等，因為電從來沒有開過。真的板子要在這裡等 power good 的訊號放掉。

## 不在電路圖上，也要決定的

- **簽章用的私鑰放哪裡。** 這裡是放在編譯的電腦上，實驗用可以。產品的私鑰要有專門保管的地方，編譯的電腦不該碰得到
- **要不要開 secure boot。** `SOCSEC_SIGN_ENABLE` 打開之後，還要把設定燒進晶片，燒了就改不回來
- **放不放得下。** E3C246D4I 只有 32 MB 的 flash，拿掉了網頁、遠端桌面和好幾支服務
- **預設密碼。** `0penBmc` 每個人都知道，產品不能這樣出廠
- **壞了怎麼救。** 只有一份韌體的話，更新到一半斷電就要拆機重燒。先想好第二份放哪裡，或燒錄的接頭留在哪裡
- **device tree 送上游。** OpenBMC 的原則是 [upstream first](https://github.com/openbmc/docs/blob/master/kernel-development.md)：送進 Linux，不要一直留在自己的 layer 當 patch

## 什麼時候不要再沿用 EVB 的設定

`learn-board.conf` 用 `MACHINEOVERRIDES =. "evb-ast2600:"`，把 `meta-learn` 寫給 EVB 的設定都拿來用。這塊板子和 EVB 有同樣的晶片，才可以這樣。

換成真的板子，就一項一項搬進自己的 layer，都搬完之後，拿掉那一行：

- 感測器的 JSON
- LED 的設定
- 遮掉的電源控制服務
- kernel 能載入 module 的設定（`modules.cfg`）
- image 裡要裝的套件，溫度驅動 `learn-lm75` 是在這裡裝的

漏了也編得過，沒有錯誤訊息。後兩項漏了，溫度感測器就不見了。`grep -r evb-ast2600 meta-learn` 找得到全部。
