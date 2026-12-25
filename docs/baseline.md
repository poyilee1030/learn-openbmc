# 基線

每一步量到的數據、對照的方法和踩過的坑。做下一步之前先讀這裡。

## 怎麼對照

1. 用同一台電腦、同一個 QEMU、同一個 image 跑 `scripts/accept-step01.sh`。
2. 先看登入提示，它最穩，五次只差 1 到 2.5 秒。
3. 再看 `Ready` 和 `multi-user`。它們每次可以差十幾秒，要兩組五次的範圍分得開，才算有變。
4. 換了電腦就重量一份，不要和別台的秒數比。

Step 2 不用開 BMC。用 Ubuntu 24.04 的 GCC 13，重跑 `scripts/accept-step02.sh` 應該每一列都一樣，和電腦快慢無關。換了編譯器版本，`threshold/bugs/` 的結果可能不同：錯誤訊息的字會變，新的標準函式庫也可能多抓到一些原本沒人發現的錯。

Step 5 也不用開 BMC。重跑 `scripts/accept-step05.sh`，每一列都應該一樣，和電腦快慢無關。

Step 6 起，image 可以自己編。同一個 commit 編出來的內容應該相同，用 `tools/image-diff` 比，不用看秒數。編譯時間只看數量級，它跟著機器、網路和快取走。

Step 7 起，比開機時間用中位數，每一次的秒數另外列出來。三次裡碰到一次特別慢的，不算變慢。

## Step 1：開一台 BMC

### 環境

| 項目 | 值 |
| --- | --- |
| 日期 | 2026-12-23 |
| 機器 | GitHub Actions `ubuntu-24.04` runner，4 vCPU |
| image | Romulus，官方 Jenkins 的 `latest-master` |
| `VERSION_ID` | `3.2.0-dev-396-g8be19ee475`，`BUILD_ID` 是 `20261222025047` |
| image 的 SHA-256 | `f5a751da520ac2eefe4e7c5a739e0f523722b8d5c1961a8d6bffe350ed53aae4` |
| kernel | 6.18.68 |

Jenkins 每天會換新的 image，舊的不一定找得到。這一個留在 [Actions 的 artifact](https://github.com/poyilee1030/learn-openbmc/actions/runs/51223918855/artifacts/17618706127)，要登入 GitHub 才能下載，保留到 2027-03-23。要長期對照，請自己存一份。

同一天稍晚 Jenkins 就換成 `3.2.0-dev-412-g851a1c4d56`（SHA-256 `f1e54b5ee730351b18cc044857a36b97e5671a65596e89918fe846d9de82d4a4`）。它也通過驗收，但 CPU 不同，所以沒有和下表比。

### 開機時間

同一個 image 開機五次，單位是秒。

| QEMU | CPU | 登入提示 | `Ready` | `multi-user` |
| --- | --- | --- | --- | --- |
| Ubuntu 套件 8.2.2 | INTEL XEON PLATINUM 8573C | 72.4 到 74.9 | 87.1 到 99.2 | 74.8 到 87.2 |
| 官方 Jenkins 11.0.2 | AMD EPYC 7763 64-Core | 70.0 到 71.5 | 83.3 到 97.7 | 71.1 到 85.9 |

- 登入提示和 `Ready` 從啟動 QEMU 算起，由腳本在外面量。
- `multi-user` 是 systemd 記的「服務都啟動完」，從 kernel 啟動算起，不含 U-Boot 的五六秒。
- **容差：** 登入提示 2.5 秒，`Ready` 和 `multi-user` 15 秒，都是在同一種 CPU 上。這是上表兩組五次裡最大的差距，取整數。
- `Ready` 每次都比 `multi-user` 多 11 到 16 秒，前者晚，後者也晚。所以散開的是 BMC 開機的後半段，不是量的方法。原因見 [Step 12](#第一次開機為什麼慢又忽快忽慢)。
- 對照實驗：看到登入提示後多等 25 秒才連 SSH，`multi-user` 一樣散開。交錯各開五次，馬上問是 54.7 到 61.9 秒，晚問是 55.2 到 70.6 秒（Xeon 6973P-C）；換一台是 79.4 到 86.6 和 76.4 到 88.3 秒（EPYC 7763）。

**CPU 不同，秒數不能比。** 另外幾次驗收用同一個 image 和同一個官方 QEMU 11.0.2，只有 GitHub 給的 CPU 不同：

| CPU | 登入提示 | `Ready` |
| --- | --- | --- |
| AMD EPYC 9V45 | 46.8 到 49.3 | 49.6 到 54.5 |
| Intel Xeon Platinum 8573C | 65.4 到 67.4 | 77.1 到 92.4 |

### 驗收

| 檢查 | 結果 |
| --- | --- |
| `obmcutil state` 回報 `BMCState.Ready` | ✅ 每次都有 |
| 結束後 `pgrep` 找不到 QEMU | ✅ 每次開機、每種壞 image 之後都沒有 |
| 只有前 1 MiB 的 image | ✅ 0.5 秒失敗，QEMU 說大小不對 |
| 內容全是 0 的 image | ✅ 等到時限失敗，console 沒有輸出 |
| kernel 被清掉 64 KiB 的 image | ✅ 等到時限失敗，停在 U-Boot 的 `ast#`，訊息是 `Bad Data Hash` |

重跑方式：在 Actions 頁手動觸發 [Step 1](../.github/workflows/step01.yml)，或在自己的電腦上執行：

```bash
scripts/accept-step01.sh qemu-system-arm ~/openbmc-lab/obmc-phosphor-image-romulus.static.mtd
```

### 還沒量

- 自己電腦上的數字。上表全部來自 GitHub 的機器。

### 踩到的坑

| 原本以為 | 實際上 |
| --- | --- |
| 看到登入畫面就是開好了 | 登入畫面比 Ready 早幾秒，那時服務還在啟動 |
| 迴圈裡問到 Ready 就一定是自己開的那台 | port 被別台佔住時，自己的 QEMU 會馬上結束，SSH 卻連到別台，2.2 秒就「成功」。每一圈都要確認 QEMU 還活著 |
| `Ready` 每次差很多，是因為從外面用 SSH 量，不準 | 加印 BMC 自己記的 `multi-user` 之後，它一樣差十幾秒，而且兩者一起變動。SSH 只讓 `Ready` 晚一段，不是散開的主因 |
| 同一種 GitHub runner，速度就一樣 | 每次給的 CPU 可能不同，到 Ready 約 50 到 99 秒都出現過。驗收結果要連 CPU 一起記 |
| 登入提示出現前就開始問 SSH，會拖慢開機 | 交錯各開 6 次：沒提早問是 63.3 到 67.8 秒，提早問是 66.0 到 72.5 秒，兩組重疊，不能下結論。原本註解寫了這個理由，已經改掉 |
| 設了 `trap`，收到訊號就會馬上清理 | bash 要等前景的指令結束才執行 trap。用卡住 30 秒的假 SSH 測，`kill` 之後 32 秒才停；`--` 後面的指令沒跑完，就完全不理。改成放到背景再 `wait`，真的開機時測，0.2 秒內就關掉 |
| 放到背景再 `wait` 就沒有副作用 | 背景的指令預設讀不到鍵盤，也會忽略 Ctrl+C，`-- bash` 會變得很難用。要加 `<&0` 和 `env --default-signal=INT,QUIT` |
| 壞 image 有失敗，就代表擋下來了 | 磁碟滿了、port 被佔住也會失敗，卻被算成通過。驗收現在會檢查失敗的原因 |
| QEMU 的錯誤訊息每一版都一樣 | 檔案太小時，8.2.2 說 `device requires ... bytes`，11.0.2 說 `n25q256a device '...' requires ... bytes`。比對 `block backend provides`，兩版都有 |
| 在驗收途中按 Ctrl+C 會整個停下來 | 只中斷正在開的那一台，接著又開下一台，還記成一次失敗。外層的腳本也要有自己的 trap |
| 用 `pgrep qemu-system-arm` 就能確認沒有殘留 | QEMU 換成別的檔名時，這個檢查永遠會過。改用執行檔自己的名稱找 |

## Step 2：現代 C++ 的門檻判斷函式庫

### 環境

GitHub Actions `ubuntu-24.04`，GCC 13.3.0、Meson 1.3.2、GoogleTest 1.14.0，都是 Ubuntu 的套件。另外在只有基本系統的 `ubuntu:24.04` container 裡，照教學頁從安裝開始跑過一次，結果相同。判斷規則對照 `openbmc/dbus-sensors` 的 `9cbe163`。

### 驗收

| 檢查 | 結果 |
| --- | --- |
| 兩個版本跑同一組測試 | ✅ 各 21 條全過，名稱相同 |
| 十萬個隨機讀值，兩版的事件相同 | ✅ 7,548 個事件，種子固定，每次都一樣 |
| ASan 和 UBSan | ✅ 沒有回報 |
| 現代版沒有 `new` 和 `delete` | ✅ 拿掉註解後找不到 |
| `-Wall -Wextra -Werror` | ✅ 現代版用 C++23，經典版用 C++98 |
| `threshold-replay` 餵同一串溫度 | ✅ hysteresis 是 2 時 2 個事件，是 0 時 6 個 |
| `threshold/bugs/` 的 14 個小程式 | ✅ 每個都和第一行寫的預期相同 |

測試夠不夠嚴，用改壞程式的方式試過：在兩個版本共改壞 42 處（例如 `>=` 改成 `>`、拿掉 `delete`、少檢查一個欄位），每一處都有測試、sanitizer 或編譯器抓到。

重跑方式：在 Actions 頁手動觸發 [Step 2](../.github/workflows/step02.yml)，或在自己的電腦上執行：

```bash
sudo apt install g++ meson libgtest-dev
scripts/accept-step02.sh
```

### 編出來的大小

`g++ -Os -c`，x86-64，單位是 byte。

| 版本 | text |
| --- | --- |
| 經典版 | 2338 |
| 現代版 | 4884 |

**容差：** 同一個編譯器每次都一樣。換編譯器版本就重量。

### 給 Step 9 的已知差異

讀 `Thresholds.cpp` 和 `sensor.hpp` 得到的。Step 9 都在 BMC 上試過了，第二列當時判斷錯：

| 情況 | 這個函式庫 | dbus-sensors |
| --- | --- | --- |
| 沒寫 `Hysteresis` | 0 | 感測器量程的 1% |
| 同一個警告設了兩個門檻 | 拒絕 | ~~兩個都收~~ 整支服務當掉（[Step 9](#step-9溫度門檻與事件) 實測） |
| 其中一份設定看不懂 | 全部拒絕 | 等級或方向不認得就跳過那一份；缺欄位就停止，回傳 `false` |

### 還沒量

- 在自己的電腦上跑。
- 交叉編譯到 ARM 之後的大小。

### 踩到的坑

| 原本以為 | 實際上 |
| --- | --- |
| 開了 UBSan，有問題測試就會失敗 | 它預設只印一行 `runtime error`，結束碼還是 0。要設 `UBSAN_OPTIONS=halt_on_error=1` |
| OpenBMC 的 `.clang-format` 可以直接拿來用 | Ubuntu 24.04 的 clang-format 18 不認得 `BreakAfterReturnType` 和 `BreakTemplateDeclarations`，整份設定都不讀。repo 裡的版本改掉了這兩個鍵 |
| 讀錯 `union` 的成員、`void*` 轉錯型別，sanitizer 會抓到 | 兩種都沒有任何回報，只是數字不對 |
| `std::optional` 不會讓人用到不存在的值 | 用 `*` 直接拿不會檢查，ASan 和 UBSan 也沒有回報。`.value()` 才會丟例外 |
| 經典版用 C++23 編也沒有警告 | GCC 會警告 `double` 和 `enum` 比大小在新標準已經不建議。所以經典版固定用 C++98 編 |
| 只要沒找到 `new`，檢查就算通過 | 前處理器沒跑成功時，什麼都找不到，也顯示通過。現在先確認它有跑、有輸出（自審發現） |
| 用 `grep` 找 `new` 就知道有沒有用到 | 註解和 `= delete` 也會被找到。先用前處理器拿掉註解，再排除 `= delete` |

## Step 3：用 Redfish 和 IPMI 問同一件事

### 環境

| 項目 | 值 |
| --- | --- |
| 日期 | 2026-12-23 |
| 機器 | GitHub Actions `ubuntu-24.04` runner，4 vCPU |
| image | Romulus `3.2.0-dev-412-g851a1c4d56`，SHA-256 `f1e54b5ee730351b18cc044857a36b97e5671a65596e89918fe846d9de82d4a4` |
| QEMU | Ubuntu 套件 8.2.2，和官方 Jenkins 11.0.2 |
| ipmitool | 1.8.19 |

換算規則對照 bmcweb `7a92009` 和 phosphor-host-ipmid `bd0a97c`，是讀原始碼得到的，再和實測比對。image 裡的版本不一定剛好是這兩個。

### 驗收

| 檢查 | 結果 |
| --- | --- |
| 剛到 Ready，兩邊都是關機 | ✅ 兩種 QEMU 都是 `Off`、`Off`、`off`，`obmcutil state` 也是 |
| 密碼不對 | ✅ 結束碼 2，Redfish 回 401，IPMI 建立不了連線 |
| `obmcutil poweron` 途中 | ✅ 看得到不一致，結束碼 1 |
| 停下來之後，工具的判斷和 `obmcutil state` 相符 | ✅ 停在哪一種組合都相符 |

重跑方式：在 Actions 頁手動觸發 [Step 3](../.github/workflows/step03.yml)，或在自己的電腦上執行：

```bash
sudo apt install qemu-system-arm sshpass ipmitool
scripts/accept-step03.sh qemu-system-arm ~/openbmc-lab/obmc-phosphor-image-romulus.static.mtd
```

### Romulus 在 QEMU 裡開機會怎樣

三個說法讀的是兩個不同的狀態：Redfish 的主機看 `CurrentHostState`，Redfish 的機殼和 IPMI 都看 `CurrentPowerState`。

| 動作 | 次數 | 結果 |
| --- | --- | --- |
| `obmcutil poweron`，QEMU 8.2.2 | 43 | 16 次停在主機 `Off`、機殼 `Off`；18 次停在主機 `Quiesced`、機殼 `Off`；9 次機殼卡在 `TransitioningToOff`（8 次主機 `Quiesced`，1 次 `Off`） |
| 同上，但讓別的程式搶同一顆 CPU | 4 | 都是主機 `Quiesced`、機殼 `Off` |
| `obmcutil poweron`，QEMU 11.0.2 | 3 | 2 次 `Off`、`Off`，1 次主機 `Quiesced`、機殼 `Off` |
| Redfish 的 `On` | 1 | `Quiesced` |
| `ipmitool power on` | 1 | 兩個都是 `Off` |
| `obmcutil chassison` | 5 | 都是 `Off`，約 10 秒後停下來 |

- **開不起來的原因：** `avsbus-disable@0.service` 要寫 I2C 4 號和 5 號線路上的電壓調節器。QEMU 沒有這些晶片（`i2cdetect -y 4` 是空的），`obmc-chassis-poweron@0.target` 就失敗，systemd 接著關機。主機的狀態管理服務最多再試三次。
- **為什麼主機有時 `Quiesced`、有時 `Off`：** OpenBMC 把 systemd 的上限設成 30 秒內最多啟動 2 次。看另外六次開機，從第一次失敗到第三次啟動，停在 `Quiesced` 的三次隔了 33 到 39 秒，停在 `Off` 的三次隔了 25 到 28 秒。隔得短的被擋下來，log 裡有 `start-limit-hit`。
- **為什麼機殼有時卡住：** 九次都發生在一直從外面問它的時候，至少 40 秒沒有再變。讀 `chassis_state_manager.cpp` 的推論：關機流程跑完時，服務會再確認那個流程還在，才記成 `Off`，流程剛好被下一個動作停掉就不會記。沒有錄到當時的 log。
- **停在 `Quiesced`、`Off` 時：** Redfish 的主機一直是 `On`，IPMI 一直是 `off`，`bmc-status` 一直回 1。`obmcutil poweroff`、Redfish 的 `ForceOff`、`obmcutil chassisoff` 都不會讓它離開。在 BMC 上先 `systemctl reset-failed`，再執行一次 `obmcutil chassison`，15 秒後主機回到 `Off`，三次都是。
- **容差：** 停在哪裡不能當基線，同一台機器連開兩次也會不同。能比的是驗收的五個 ✅：一開始都是關機、開機途中至少一次不一致、停下來之後工具和 `obmcutil` 的說法相符。

### 問一次要多久

BMC 到 Ready 之後，在同一台機器上各問五次：

| 問法 | 秒 |
| --- | --- |
| Redfish 一頁，用帳號密碼 | 0.36 到 0.41 |
| `ipmitool power status` | 0.20 到 0.21 |

另一台機器上，同一頁用帳號密碼是 0.26 到 0.30 秒，換成 token 是 0.13 到 0.14 秒，各三次。

### 還沒量

- 主機真的開著（`On`、`On`、`on`）的時候。QEMU 裡做不到，只用改過的假資料測過。
- 自己電腦上的結果。

### 踩到的坑

| 原本以為 | 實際上 |
| --- | --- |
| Redfish 和 IPMI 的電源狀態是同一個東西 | 主機和機殼是兩個狀態，各讀各的。開機失敗後會一直不一致，兩邊都沒有錯 |
| 開機指令成功，代表開起來了 | `obmcutil poweron` 結束碼是 0，Redfish 回 204，`ipmitool` 印 `Up/On`，十幾秒後就自己關了 |
| 開不起來時，每次都會停在同一個狀態 | 至少有四種組合，同一台機器連開兩次也會不同。驗收不能寫死其中一種 |
| `ipmitool` 失敗時會說原因 | 密碼不對和沒有人在聽，印的是同一句。差別是前者 0.1 秒內就失敗，後者要等 20 秒；加 `-v` 才會多說一行 |
| 給連線設 10 秒的 timeout，就是最多等 10 秒 | 四頁各算一次。而且每收到一點資料就重新計時：每 0.7 秒送一個 byte 的伺服器，讓 1 秒的時限等了 8.5 秒。改用整趟一個的鬧鐘（自審發現） |
| Python 程式出錯，結束碼不會和自己定的撞在一起 | 沒接住的例外是 1，剛好等於「不一致」。最外層要接住，改成 2（自審發現） |
| 給 BMC 10 秒一定夠 | 開機途中它很忙，有一次四頁沒回答完，驗收因此沒過。驗收改成給 30 秒 |
| 開機五六次，就看得到所有的結局 | 前 12 次只看到兩種，機殼卡住是之後才出現的。驗收因為比的是 BMC 自己的說法，所以沒有誤判 |
| 測試全過，工具就不會當掉 | 連結裡有中文時，`http.client` 丟的是 `UnicodeEncodeError`，不在原本接住的例外裡。寫教學頁時重讀才發現，補了測試 |
| 把指令一行行餵給 `bash` 的 stdin 就能重跑 | `ssh` 會把後面的指令當成自己的輸入讀掉。要放進檔案，或給 `ssh` 接上 `< /dev/null` |

## Step 4：從 Redfish 追到 D-Bus

### 環境

和 Step 3 相同：GitHub Actions `ubuntu-24.04`，Romulus `3.2.0-dev-412-g851a1c4d56`，QEMU 8.2.2 和 11.0.2。

這個 image 用的 bmcweb 剛好就是 `7a92009`：`VERSION_ID` 的 `g851a1c4d56` 是 openbmc 的 commit，那一版的 `bmcweb_git.bb` 寫著它。追蹤表的行號都是這一版的。

### 驗收

| 檢查 | 結果 |
| --- | --- |
| 七個欄位，Redfish 和 D-Bus 換算後相等，而且 bmcweb 真的問過那個 property | ✅ 兩種 QEMU 都是七個 |
| 追蹤表的七個行號，那一行有那個 property 的名稱 | ✅ 從 GitHub 抓那一版來比 |
| 只在 D-Bus 上把 `PowerRestorePolicy` 改成 `Restore` | ✅ Redfish 變成 `LastState` |
| 七個 daemon 各停一次 | ✅ 狀態碼、少的欄位和 `Status.State` 都和下表相同，其他欄位不受影響，啟動後全部恢復 |
| 錄一次狀態改變的 signal | ✅ `TransitioningToOn`、`TransitioningToOff`、`Off` |

重跑方式：在 Actions 頁手動觸發 [Step 4](../.github/workflows/step04.yml)，或在自己的電腦上執行：

```bash
sudo apt install qemu-system-arm sshpass curl
scripts/accept-step04.sh qemu-system-arm ~/openbmc-lab/obmc-phosphor-image-romulus.static.mtd
```

### 停掉一個 daemon，Redfish 會怎樣

| 停掉 | 那一頁 | 變了什麼 |
| --- | --- | --- |
| `State.Host@0` | 200 | 少了 `PowerState`，`Status.State` 從 `Disabled` 變成 `Enabled` |
| `State.Chassis@0` | 200 | 機殼少了 `PowerState`，`Status.State` 從 `StandbyOffline` 變成 `Enabled`。主機那一頁少了 `LastResetTime` |
| `State.BMC` | 200 | 少了 `LastResetTime` |
| `Settings` | 500 | 內容還在，只少了 `Settings` 給的欄位 |
| `User.Manager` | 500 | 內容是空的。用帳號密碼登入時，連 `/redfish/v1` 都是 |
| `Network` | 404 | 說沒有 `eth0` |
| `Software.BMC.Updater` | 404 | 說沒有這個韌體 |

`ObjectMapper` 停了會被 D-Bus 叫起來，所以沒有放進驗收。手動停了六次，第一個請求都回 500，接下來那一頁有時回 404。30 秒內停第三次時，systemd 不再啟動它。

### 一頁背後問了幾次

BMC 剛到 Ready，各拿一次。次數只算 bmcweb 發出去的：

| 頁面 | 次數 | 秒 |
| --- | --- | --- |
| `/redfish/v1/Systems/system` | 25 | 0.77 |
| `/redfish/v1/Chassis/chassis` | 12 | 0.40 |
| `/redfish/v1/Managers/bmc` | 10 | 0.34 |
| `/redfish/v1/UpdateService/FirmwareInventory/3f02c098` | 8 | 0.27 |
| `/redfish/v1/AccountService` | 4 | 0.26 |
| `/redfish/v1/Chassis/chassis/Sensors` | 3 | 0.25 |
| `/redfish/v1/Managers/bmc/EthernetInterfaces/eth0` | 2 | 0.28 |
| `/redfish/v1/Systems/system/LogServices/EventLog/Entries` | 1 | 0.23 |

**容差：** 驗收的每一項都應該相同，和電腦快慢無關。換了 image，行號和次數可能會變。signal 的結局不能當基線，Step 3 量到機殼偶爾會停在 `TransitioningToOff`。

### 還沒量

- 自己電腦上的結果。
- 別的 machine。追蹤表的名稱在 `evb-ast2600` 上不一定相同。
- Redfish 的 EventService，也就是讓外面的程式訂閱改變。

### 踩到的坑

| 原本以為 | 實際上 |
| --- | --- |
| 兩邊的值一樣，就找到來源了 | 主機和機殼平常都是 `Off`，寫反了也會「相符」。要錄下 bmcweb 問了什麼才算數 |
| Redfish 的資料都從 D-Bus 來 | `DateTime`、NetworkProtocol 的 `HostName`、EventLog 都不是。見 [redfish-dbus.md](redfish-dbus.md) |
| 回 200 就沒事 | 問不到主機狀態時也是 200，而且 `Status.State` 留著預設的 `Enabled` |
| 頁面變成 404，就是停掉 daemon 造成的 | 第一次在真的 BMC 上驗收時，韌體的編號取錯，那一頁本來就是 404，卻通過了。現在停之前先確認那一頁是 200 |
| `busctl monitor` 一啟動就在聽 | 它連上 bus 要一點時間，之前的訊息會漏掉。工具一直送記號，聽見了才開始 |
| 等一秒就能把兩頁的訊息分開 | 忙的時候會切錯。改成在兩頁之間送記號，訊息的順序是固定的 |
| `row "$(...)" $?` 的 `$?` 是前一行的結果 | 同一行的 `$(...)` 先執行，`$?` 變成它的結束碼，所以永遠是通過。測試抓到的 |
| BMC 上有一般 Linux 的指令 | 沒有 `timeout`、`jq`、Python，`head` 要寫 `-n 1` |
| 等 Redfish 回答完，再去讀一次 D-Bus 來比就好 | 兩次之間值可能剛好變了，會誤報成不同。改用 bmcweb 自己聽到的那個回答 |
| 韌體清單的第一個就是 BMC 的 | Romulus 只有一個，剛好對。有主機的機器還會列出主機的韌體，由別的 daemon 管。自己看程式審查出來的 |
| `systemctl start` 回來，daemon 就能用了 | 它還要一點時間才會把資料放上 D-Bus。沒等就停下一個，問不到的欄位會算到下一個頭上 |
| 停掉的 service 會一直停著 | 登記過 D-Bus activation 的，有人找就會再啟動，例如 ObjectMapper |

## Step 5：第一個 D-Bus 服務

### 環境

GitHub Actions `ubuntu-24.04`，GCC 13.3.0、Meson 1.3.2、systemd 255、GoogleTest 1.14.0，都是 Ubuntu 的套件。sdbusplus `69b33d9` 和 stdexec `e3ceb3e` 由 Meson 下載。另外在只有基本系統的 `ubuntu:24.04` container 裡，照教學頁從安裝開始跑過。

### 驗收

| 檢查 | 結果 |
| --- | --- |
| 單元測試，一般和開 ASan、UBSan 各一次 | ✅ 各 30 條全過 |
| `busctl --user introspect` | ✅ `Count`、`Reset`、`Cleared`，和 YAML 相同 |
| 第一次啟動、`kill -9` 後重啟、換 boot ID 兩次 | ✅ `Count` 是 1、1、2、3 |
| 從外面改 `Count` | ✅ 被拒絕 |
| 呼叫 `Reset` | ✅ `Count` 和次數檔都變成 0，重啟後還是 0，下次開機是 1 |
| `busctl monitor` | ✅ `PropertiesChanged` 說 0，`Cleared` 帶著歸零前的 3 |
| 次數檔損壞、無法寫入、讀不到 | ✅ 從 1 開始並留下壞掉的、照樣服務、不啟動 |
| 存檔的順序，用 `strace` 看 | ✅ 寫暫存檔、`fsync`、改名、`fsync` 目錄 |
| 用 `strace` 讓 `Reset` 途中的 `fsync` 失敗 | ✅ 暫存檔那次回報錯誤，`Count` 不變；目錄那次已經換好了，`Count` 是 0。都和次數檔相同 |
| 在存檔的五個步驟各砍一次 | ✅ 次數檔裡是 7、7、7、7、8，都是完整的一行，再啟動都是 8 |

重跑方式：在 Actions 頁手動觸發 [Step 5](../.github/workflows/step05.yml)，或在自己的電腦上執行：

```bash
sudo apt install git g++ meson pkg-config libsystemd-dev libgtest-dev \
    nlohmann-json3-dev python3-yaml python3-mako python3-inflection \
    python3-jsonschema dbus strace
scripts/accept-step05.sh
```

### 大小和時間

x86-64，`--buildtype=minsize`，再用 `strip` 拿掉除錯資訊：

| 檔案 | byte |
| --- | --- |
| `boot-counter` | 72,016 |
| `libsdbusplus.so`，BMC 上所有服務共用一份 | 1,373,440 |

GitHub 的 4 核心機器：

| 動作 | 秒 |
| --- | --- |
| 第一次編譯，含 sdbusplus，不含下載 | 18.0 |
| 只改 `main.cpp` 再編 | 1.5 |
| 只改 `counter.cpp` 再編 | 0.9 |
| `accept-step05.sh` 從頭跑 | 約 50 |
| 同一個編譯目錄再跑一次 | 約 10 |

**容差：** 都只量了一次。換編譯器或 sdbusplus 的版本就重量，秒數跟著機器走，只看數量級。

### 給 Step 7 的對照

| 項目 | 電腦上 | BMC 上要確認 |
| --- | --- | --- |
| bus | 臨時的 session bus | system bus，會管誰可以登記名稱 |
| 重開機 | 用第二個參數換掉 boot ID | kernel 真的給新的 |
| `Count` 的型別 | `t`（`uint64`） | 應該相同，這是不用 `size` 的原因 |
| 斷電 | 只測過 `kill -9` | 可以直接關掉 QEMU |

### 還沒量

- 在自己的電腦上跑。
- 真的斷電。`kill -9` 時 kernel 還活著，證明不了 `fsync` 有用，只能用 `strace` 確認它有做。
- 交叉編譯到 ARM 之後的大小。

### 踩到的坑

| 原本以為 | 實際上 |
| --- | --- |
| 照 sdbusplus 的 README 裝套件就夠 | `meson setup` 會過，編譯時才停在 `No module named 'jsonschema'`，要多裝 `python3-jsonschema` |
| 用 sdbusplus 就要裝 Boost（ROADMAP 記的坑） | 那是編它的範例才需要。當成子專案用時，範例和測試預設不編，沒有 Boost 也編得過 |
| `busctl` 每台都有 | 它在 `systemd` 套件裡，`ubuntu:24.04` 的 container 沒有裝。一般的 Ubuntu 都有 |
| 第二支用同一個名稱啟動會失敗 | sdbusplus 的 `request_name()` 會把名稱搶過來，兩支都不報錯，舊的那支還在跑 |
| method 丟出例外，呼叫的人會收到錯誤 | 只有 YAML 列出的會。其他的會讓整支服務結束，呼叫的人只看到斷線 |
| `kill -9` 測過，就不怕斷電 | 程式死掉時 kernel 還活著，會把資料寫完。拿掉 `fsync`，單元測試照樣全過，只有用 `strace` 看順序才抓得到 |
| 隨機的時間點多砍幾次，就會碰到危險的那一刻 | 直接改寫檔案時，檔案是空的時間很短，隨機砍很難碰到。改用 `strace -e inject=write:signal=KILL`，指定砍在哪一步，直接改寫的版本馬上就留下空的檔案 |
| 存檔的每一步失敗，都能說「沒存成」 | 改名成功之後才失敗的話，檔案已經是新的了。原本照樣丟例外，`Count` 說 7，檔案裡是 0。用 `strace` 讓 `fsync` 失敗重現（自審發現） |
| 啟動時沒蓋掉損壞的檔案，它就安全了 | 之後的 `Reset` 也會存檔，照樣蓋掉。兩邊改成走同一個函式（自審發現） |
| 驗收腳本等服務自己結束，不用設時限 | 程式壞掉時它可能一直跑，驗收就卡住，不是顯示 ❌（自審發現） |
| `timeout` 停得掉 `strace` | 用了 `-o` 的 `strace` 預設不理 SIGTERM，要加 `-I 1`。它結束時還會放著被追蹤的程式繼續跑，要加 `--kill-on-exit` |
| 按 Ctrl+C，背景的程式也會收到 | bash 讓背景的程式不理 Ctrl+C，外面結束了，裡面還在跑。要放進自己的 process group，離開時整組關掉（自審發現） |
| 用背景函式跑 `busctl monitor`，`kill $!` 就會停 | 函式放到背景會多一層 shell，只殺到外面那層。舊的 monitor 還在寫，紀錄檔前面多出一堆空的 byte，`grep` 說是 binary file |
| `char` 比大小，在哪裡都一樣 | 有沒有正負號看 CPU：x86 有，ARM 沒有。檢查「看得見的字元」要上下限都寫，單靠 `> ' '` 在 BMC 上擋不住中文 |

## Step 6：自己編出 image

### 環境

| 項目 | 值 |
| --- | --- |
| 日期 | 2026-12-23 |
| 機器 | GitHub Actions `ubuntu-24.04` runner，4 核心、16 GB 記憶體 |
| openbmc | `851a1c4d56`，寫在 [`image/openbmc.commit`](../image/openbmc.commit) |
| 官方的 image | Jenkins 用同一個 commit 編的 `3.2.0-dev-412-g851a1c4d56`，SHA-256 `f1e54b5ee730351b18cc044857a36b97e5671a65596e89918fe846d9de82d4a4`。留在 [Actions 的 artifact](https://github.com/poyilee1030/learn-openbmc/actions/runs/51301568621)，到 2027-03-23 |
| 自己編的 image | SHA-256 `23a6b7fcf720d7fcaed3bb48bd4682a05a2653d5f4b4dfef78d63c89af12a130`。留在 [Actions 的 artifact](https://github.com/poyilee1030/learn-openbmc/actions/runs/51364178313)，到 2027-03-23 |

### 編譯時間和磁碟

| 情況 | CPU | 沿用快取 | 分鐘 |
| --- | --- | --- | --- |
| 第一次，只有 `evb-ast2600` 的快取 | AMD EPYC 7763 | 3,496 項裡的 1,548 項 | 158 |
| 什麼都沒改，在另一台重編 | Intel Xeon 6975P-C | 3,496 項裡的 3,470 項 | 4，下載 openbmc 另外算 |
| 接著編 Hello World 版 | 同上 | 只重做變了的部分 | 8 |

- 都是 6,708 個 task 左右，開了 `rm_work`。
- **磁碟：** 第一次最多比開始前多用 27 GB。結束時下載的原始碼 12 GB、快取 3.8 GB、編譯目錄 8.7 GB。有完整的快取時只多用 4 GB。
- **時間花在哪裡：** 四個核心一共算了 603 分鐘。最多的是 `phosphor-dbus-interfaces`（9.5%）、kernel（8.1%）、`cli11`（5.2%）、`qemu-system-native`（4.9%）。最久的一步是 `phosphor-dbus-interfaces` 的 `do_compile`，2,018 秒。
- **容差：** 時間都只量了一次，只看數量級。

### 驗收

`scripts/accept-step06.sh` 在兩種 QEMU 上各跑一次，八項全過，要 12 到 20 分鐘：

| 檢查 | QEMU 11.0.2（Jenkins 的） | QEMU 8.2.2（Ubuntu 的） |
| --- | --- | --- |
| 自己編的到 Ready | ✅ 3 次裡有 3 次 | ✅ 3 次裡有 3 次 |
| `VERSION_ID` 和官方相同 | ✅ `3.2.0-dev-412-g851a1c4d56` | ✅ 相同 |
| 登入提示，官方 | 66.9 到 69.4 秒 | 77.5 到 80.1 秒 |
| 登入提示，自己編的 | ✅ 67.9 到 69.9 秒 | ✅ 77.5 到 78.6 秒 |
| Ready，官方 | 79.0 到 92.5 秒 | 92.3 到 101.6 秒 |
| Ready，自己編的 | ✅ 78.1 到 79.3 秒 | ✅ 90.7 到 100.1 秒 |
| 內容和官方比 | ✅ 名單以外的不同：0 個 | ✅ 0 個 |
| Step 3 的驗收 | ✅ 5 項全過 | ✅ 5 項全過 |
| Step 4 的驗收 | ✅ 12 項全過 | ✅ 12 項全過 |
| Hello World 在 `journalctl` 裡 | ✅ 改過的 1 次，沒改過的 0 次 | ✅ 相同 |
| Hello World 改到的檔案 | ✅ 只有 `phosphor-bmc-state-manager` | ✅ 相同 |
| CPU | Intel Xeon Platinum 8573C | AMD EPYC 7763 |

- 兩個 image 輪流開，各三次。時間只能和同一欄的比，兩欄是不同的機器。
- **容差：** 和 Step 1 一樣，登入提示 2.5 秒、Ready 15 秒，加在官方那三次的範圍前後。
- 另外照教學頁的指令，在第三台機器（AMD EPYC 9V45）上從頭跑過，也是八項全過，編出來的 SHA-256 相同。

重跑方式：在 Actions 頁手動觸發 [Step 6 build](../.github/workflows/step06-build.yml)，或在自己的電腦上執行（官方的 image 從上面的 artifact 下載）：

```bash
sudo apt install qemu-system-arm sshpass ipmitool curl squashfs-tools
scripts/build-image.sh ~/openbmc-lab/build
scripts/build-image.sh -H ~/openbmc-lab/build
scripts/accept-step06.sh qemu-system-arm 官方.static.mtd \
    ~/openbmc-lab/build/romulus.static.mtd ~/openbmc-lab/build/romulus-hello.static.mtd
```

### 和官方 image 差在哪裡

u-boot、它的設定、可寫區、device tree、initramfs 每個 byte 都相同。根目錄有 2,658 個檔案和目錄，2,613 個相同，沒有多也沒有少，權限和擁有者都一樣。剩下的：

| 檔案 | 差多少 | 原因 | 怎麼知道的 |
| --- | --- | --- | --- |
| 40 支程式和函式庫 | 各 23 或 24 byte，只在 build ID 和除錯檔的檢查碼 | 它們引用 phosphor-logging 產生的 `elog-errors.hpp`。產生它的 `elog-gen.py` 用 `os.walk()`，沒有排序，行的順序跟著檔案系統走 | 重編 led-manager、state-manager、watchdog：用快取裡的標頭檔，和 image 裡的每個 byte 相同；換成重新產生的，差 24 byte。其他 37 支是推論 |
| `phosphor-log-manager`、`phosphor-inventory` | 大部分 | 同上，函式的順序不同。後者的工具是 `pimgen.py` | 讀原始碼，另一台機器重編後順序又變了 |
| `/usr/lib/os-release` | 6 byte | `BUILD_ID` 是編譯的時間 | 打開看 |
| `bmcweb` | `.text` 44 byte | 指令的順序和暫存器不同，推論來自官方的編譯環境 | 在另一台 GitHub 機器重編，和自己編的每個 byte 相同 |
| `libstdc++.so.6` | `.text` 8 byte | 同上，沒有再往下查 | 看那幾個 byte |
| kernel，解壓縮後 | 24 byte，20 個是 build ID | 同上，沒有再往下查 | 看那幾個 byte |
| kernel 外面那層解壓縮的程式 | 60 byte，另外少 4 byte 的對齊 | kernel 差那 24 byte，壓縮後就長了 1,324 byte，排在它後面的東西跟著移，寫在程式裡的位址也跟著變 | 每個不同的數字都剛好多 1,320 或 1,324 |

- 在 GitHub 的機器上，換目錄或換機器重編，整個 image 的 SHA-256 都是 `23a6b7fc…`。這是有快取的情況，沿用了大部分的結果。
- **容差：** 每個檔案最多差幾個 byte 寫在 [`image/known-differences`](../image/known-differences)，超過就算不符合。換 openbmc 的 commit 時，名單要重查。

### 還沒量

- 在自己的筆電上編。做法二（只放行 bitbake）只在 GitHub 的 Ubuntu 24.04 機器上試過，那裡的限制也是預設打開的。
- 完全沒有快取時的時間。
- 在 Docker 裡編完整的 image，只試過一個小工具。
- `libstdc++` 和 kernel 為什麼差那幾個指令。
- 真的 Romulus 板子。

### 踩到的坑

| 原本以為 | 實際上 |
| --- | --- |
| Ubuntu 24.04 只能照官方文件，關掉整台電腦的限制 | 寫一份 AppArmor 設定，只放行一份 openbmc 裡的工具就夠 |
| AppArmor 設定寫 `openbmc/scripts/` 就行 | 那是連結，AppArmor 看的是真正的路徑。`bitbake` 可以，`devtool modify` 被擋 |
| 在 Docker 裡編，沒有錯誤就是一切正常 | 預設的 seccomp 擋住 user namespace，BitBake 只是安靜地放棄網路隔離。要加 `--security-opt seccomp=unconfined`；`--privileged` 反而又會被 AppArmor 擋住 |
| 固定 commit，淺的 clone 就夠 | 版本號來自 `git describe`，少了 tag 就算不出來 |
| 編之前先刪掉舊的 image，才不會拿錯 | 材料都沒變時，BitBake 什麼都不做，也不會把刪掉的放回來。照教學頁的指令原樣跑才發現，一般版和 Hello World 版各編一次時碰不到 |
| kernel 那一塊差了 411 萬個 byte，是整個不同 | 那是壓縮過的。解開再比，只差 24 個 |
| 解開 kernel 再比，就比完了 | 外面還有一層解壓縮的程式，和寫著載入位址的標籤，它們也會執行或影響開機。原本 kernel 差一點就只說 kernel，把這兩個蓋過去了（自審發現） |
| 記下「有人要求停」就夠了 | 訊號剛好在兩個指令中間來時，腳本照樣開始編好幾個小時，編完才停（自審發現） |
| 每一步都設時限，加起來就不會超過上限 | 320、60、60 分鐘，總共可以超過 360。快取要在第一次編完就存，不能等到最後（自審發現） |
| `bitbake` 失敗時說明 AppArmor 就夠 | 先用 `-H` 的話，是 `devtool modify` 先被擋，只看到「devtool 失敗」（自審發現） |
| 同一個 commit 編出來的程式會一樣 | 有兩支工具沒有排序，42 個檔案跟著變。看總共差幾個 byte 看不出來，要看差在哪一段 |
| workflow 的 `run:` 寫 `指令 \| tee 檔案`，失敗時會停 | GitHub 預設的 shell 沒有 `pipefail`，要寫 `shell: bash` 才有 |
| `row "$(...)" $?` 傳的是前一個指令的結果 | `$(...)` 先執行，`$?` 變成它的結束碼。失敗的檢查顯示成 ✅，寫測試時抓到 |
| `wait -n -p who` 之後 `who` 一定有值 | 被訊號打斷時它會被清掉，配上 `set -u` 腳本就死了 |

## Step 7：把服務放進 image

### 環境

| 項目 | 值 |
| --- | --- |
| 日期 | 2026-12-24 |
| 機器 | GitHub Actions `ubuntu-24.04` runner，4 核心、16 GB 記憶體 |
| openbmc | `851a1c4d56`，和 Step 6 相同 |
| 沒有計數器的 image | SHA-256 `23a6b7fcf720d7fcaed3bb48bd4682a05a2653d5f4b4dfef78d63c89af12a130`，和 Step 6 編出來的相同 |
| 有計數器的 image | SHA-256 `91ca63b03ca75c520b4df2130c396f0b760d8126ae3171446a328552784a7e77`。在四台機器上各編一次，都相同 |

兩個都留在 [Actions 的 artifact](https://github.com/poyilee1030/learn-openbmc/actions/runs/51404792639)，到 2027-03-24。

### 編譯時間

| 情況 | CPU | 分鐘 |
| --- | --- | --- |
| 沒有計數器的，快取裡什麼都有 | Intel Xeon 6975P-C | 4 |
| 接著加上 `meta-learn` | 同上 | 2 |

加上 layer 之後，601 項裡有 582 項沿用快取，重做的是 `boot-counter` 和組 image 的步驟。

### 驗收

`scripts/accept-step07.sh` 在兩種 QEMU 上各跑一次：

| 檢查 | 官方 QEMU 11.0.2，Xeon 6975P-C | Ubuntu QEMU 8.2.2，Xeon Platinum 8573C |
| --- | --- | --- |
| 多了哪些檔案 | ✅ 剛好五個：執行檔、unit、preset、`multi-user.target.wants` 裡的連結、D-Bus 設定。其他的每個 byte 都相同 | ✅ 同一對 image |
| 根目錄大了多少 | ✅ 從 24,135,750 變成 24,151,734 byte，多 15,984 | ✅ 同左 |
| 登入提示，沒有它 | 51.7、52.2、53.8 秒 | 76.5、77.0、78.5 秒 |
| 登入提示，有它 | ✅ 52.2、52.7、52.7 秒 | ✅ 76.5、77.0、77.5 秒 |
| Ready，沒有它 | 60.4、62.9、75.3 秒 | 92.1、93.7、94.6 秒 |
| Ready，有它 | ✅ 57.2、57.8、64.6 秒 | ✅ 91.4、93.1、94.8 秒 |
| 從啟動到登記好名稱 | 10.6 到 11.0 秒 | 16.1 到 16.8 秒 |
| 重開機兩次 | ✅ `Count` 是 1、2、3 | ✅ 1、2、3 |
| `kill -9` 之後 | ✅ `Count` 還是 3，systemd 重新啟動了一次 | ✅ 同左 |
| `Reset` 之後馬上斷電 | ✅ 再開機是 1 | ✅ 1 |
| 在 `Reset` 的每一筆寫入之間斷電 | ✅ 寫了 16 筆，17 個位置：前 14 個是 4，後 3 個是 1 | ✅ 寫了 16 筆，17 個位置：前 11 個是 4，後 6 個是 1 |
| Step 3 的驗收 | ✅ 5 項 | ✅ 5 項 |
| Step 4 的驗收 | ✅ 12 項 | ✅ 12 項 |

- **容差：** 登入提示 2.5 秒、Ready 15 秒，和 Step 6 相同，但比的是中位數，理由在下面。根目錄最多大 65,536 byte，實際是 15,984 byte；超過就要看是不是把測試或除錯資訊也裝進去了。
- **大小：** 執行檔 38,376 byte，加上三個小的文字檔和一個連結，壓縮之後多 15,984 byte。需要的函式庫 BMC 上本來就有。
- **它自己花的時間：** 開機時從啟動到登記好名稱要 11 到 17 秒，開機完成後重新啟動只要不到 1 秒，因為開機時所有服務在搶同一顆 CPU。它和別人同時啟動，不會讓整台慢這麼多。

### 計數器讓開機慢多少

第一次完整驗收有一項沒過：官方的 QEMU 上，沒有計數器的三次 Ready 是 80.0、82.8、83.4 秒，有它的是 82.6、95.4、102.7 秒。所以另外開了 120 次來分辨：12 台 GitHub 的機器，每台輪流各開五次，都用官方的 QEMU 11.0.2。八台[沒有挑 CPU](https://github.com/poyilee1030/learn-openbmc/actions/runs/51398386349)，其中三台和沒過的那次同一種，EPYC 7763；四台[只挑 Xeon Platinum 8573C](https://github.com/poyilee1030/learn-openbmc/actions/runs/51404930678)。

| CPU | 登入提示，沒有它 → 有它 | Ready，沒有它 → 有它 |
| --- | --- | --- |
| AMD EPYC 7763 | 69.7 → 69.7 | 81.6 → 84.3 |
| AMD EPYC 7763 | 71.8 → 72.1 | 84.8 → 85.9 |
| AMD EPYC 7763 | 72.6 → 73.3 | 89.3 → 88.9 |
| AMD EPYC 9V45 | 47.8 → 47.4 | 54.2 → 55.6 |
| AMD EPYC 9V45 | 49.0 → 50.5 | 54.6 → 59.0 |
| AMD EPYC 9V74 | 71.7 → 72.3 | 84.2 → 89.1 |
| Intel Xeon 6975P-C | 52.3 → 53.0 | 59.9 → 57.2 |
| Intel Xeon Platinum 8370C | 76.3 → 76.9 | 91.8 → 91.7 |
| Intel Xeon Platinum 8573C | 65.5 → 65.8 | 78.8 → 77.7 |
| Intel Xeon Platinum 8573C | 66.7 → 67.5 | 77.8 → 79.2 |
| Intel Xeon Platinum 8573C | 67.2 → 67.1 | 79.3 → 78.5 |
| Intel Xeon Platinum 8573C | 70.0 → 69.9 | 82.5 → 82.6 |

一格是五次的平均，單位是秒。

- **差多少：** 登入提示平均晚 0.4 秒，95% 信賴區間是 0.1 到 0.7 秒。Ready 平均晚 0.9 秒，區間是 −0.5 到 2.3 秒，所以分不出是真的慢，還是每次開機自己的浮動。
- **那次慢了 20 秒：** 沒有重現，也沒有找到原因。這 120 次裡，比同一台的平均晚最多的是 8.1 秒，那一次還沒有計數器。Step 1 量過沒有計數器的 image，同一種 CPU 上五次裡最快和最慢可以差 14 秒；上面那次完整驗收裡，沒有計數器的三次也差了 15 秒。原因見 [Step 12](#第一次開機為什麼慢又忽快忽慢)。
- **驗收改成比中位數：** 原本是「有它的每一次，都要在沒有它的範圍加減容差裡」，開三次碰到一次特別慢的就會紅。拿這 120 次重新抽樣，再假設每 20 次有一次多慢 10 到 20 秒：沒有變慢卻說變慢，舊的 4.2%，新的 0.4%；真的慢了 20 秒而抓得到，舊的 83%，新的 94%。每一次的秒數都會印出來，慢的那次看得到。
- **沒過的那次照新的方法算：** 中位數差 12.6 秒，也在容差裡，但這只能說容差很寬，不能說沒有變慢。能說沒有變慢的是上面的 120 次。

重跑方式：在 Actions 頁手動觸發 [Step 7 build](../.github/workflows/step07-build.yml)，或在自己的電腦上執行：

```bash
sudo apt install qemu-system-arm sshpass ipmitool curl squashfs-tools
scripts/build-image.sh ~/openbmc-lab/build
scripts/build-image.sh -L ~/openbmc-lab/build
scripts/accept-step07.sh qemu-system-arm ~/openbmc-lab/build/romulus.static.mtd \
    ~/openbmc-lab/build/romulus-learn.static.mtd
```

### 斷電

用 QEMU 的 `blklogwrites` 記下每一筆寫進 flash 的資料，再用 `tools/flash-replay` 還原成只寫了前 N 筆的樣子，每個 N 開機一次。

- 一次 `Reset` 期間有 14 到 19 筆寫入，一筆是 512 byte。其中屬於次數檔的只有五段（JFFS2 叫 node）：新檔案、名稱 `count.tmp`、內容、名稱 `count`、刪掉名稱 `count.tmp`。其他的是 BMC 把 SSH 登入寫進 log。
- 第四段寫完之前斷電，再開機是舊的次數加一；寫完之後是 1。沒有任何一個位置留下 `count.corrupt`。
- 沒有 `sync` 的檔案，寫完馬上斷電也還在。JFFS2 在這種 flash 上，`write()` 時就寫進去了，所以這個實驗**證明不了 `fsync()` 有用**，只證明有它的時候是對的。

### systemd 和 D-Bus 的行為

都在 BMC 上手動試過，QEMU 8.2.2：

| 做什麼 | 結果 |
| --- | --- |
| 砍掉一次 | 1 秒後重新啟動，`NRestarts` 是 1，次數不變 |
| 30 秒內砍第三次 | `start-limit-hit`，不再啟動，`systemctl start` 也被拒絕。`systemctl reset-failed` 之後才可以 |
| 手動再開一支，搶走名稱 | systemd 還是說 `active (running)`。客戶端讀到的和 `Reset` 的都是另一支 |
| 搶名稱的那支結束 | 名稱沒有人用，systemd 停掉原本的服務再啟動，次數正確 |
| 拿掉 `org.openbmc.conf`，只留自己的 D-Bus 設定 | 正常 |
| 只留 `org.openbmc.conf` | 正常 |
| 兩份都拿掉 | `sd_bus_request_name: … AccessDenied`，啟動失敗 |

`org.openbmc.conf` 來自 `dbus-perms`，准任何使用者登記任何名稱。

### 還沒量

- 在自己的筆電上編和驗收。
- 真的板子。真的 flash 在寫一筆的途中斷電，那幾個 byte 可能半新半舊；QEMU 的一筆不是全有就是全無。
- 更新韌體之後，次數檔會不會照 `obmc-init.sh` 的名單被清掉。只讀過原始碼。
- 拿掉 `fsync()` 會怎樣。在這台上推論看不出差別，在 ext4 或 UBIFS 上會。

### 踩到的坑

| 原本以為 | 實際上 |
| --- | --- |
| 沒有授權就寫 `LICENSE = "CLOSED"` | 編得過，但 bitbake 警告它快要淘汰了，要換成指到授權檔案的寫法。這個 repo 還沒有授權檔案，先留著 |
| 裝了什麼檔案，就是 `do_install` 寫的那些 | `inherit systemd` 還會多一個 `98-boot-counter.preset`。第一次比兩個 image 才看到 |
| 斷電後 `Count` 是 1，就是歸零有存進去 | 全新的 flash 也是 1，檔案壞掉從頭數也是 1。驗收拿掉「同一塊 flash」這個條件，測試照樣全過（改壞腳本時發現），所以再比 `/etc/machine-id` 和有沒有 `count.corrupt` |
| 三次都在容差裡才算符合，比較嚴格 | 同一個 image 每次開機本來就可以差十幾秒，開越多次越容易紅，真的變慢時反而不一定抓得到。比中位數，再把每一次都印出來 |
| 用 `pkill -f 路徑` 砍 QEMU 就是斷電 | 路徑會被當成 regex，裡面有 `+` 就對不到。沒砍到的話，後面會正常關機，資料好好地寫完，驗收照樣通過。改成記下 PID，砍不到就算失敗（自審發現） |
| 服務一直是 `active`，就是它在回答 | 名稱可能在別人手上，見上面的表 |
| `paste -sd'、'` 可以用中文的符號接 | 它一次只拿一個 byte，會變成亂碼。用 `awk` 接 |
| `awk` 的 `printf "%s", n > 1 ? "、" : ""` 是比大小 | `>` 被當成寫到檔案，要加括號 |
| 比兩個字串相等，就能確認結果 | 上面那個 `awk` 壞掉時兩邊都是空的，空的等於空的，驗收顯示 ✅。改成數有幾行符合 |
| 少了工具，一開始就會說 | `ipmitool` 只有前幾步的驗收才用到，要開完五十分鐘的機才知道。開頭就檢查（自審發現） |
| GitHub 的步驟寫了 `if:`，前面失敗也會跑 | 沒有寫 `!cancelled()` 之類的，GitHub 會自動加上「前面都成功」。編了幾小時才失敗，快取就沒存到（自審發現） |

## Step 8：一顆感測器，從硬體走到 Redfish

### 環境

| 項目 | 值 |
| --- | --- |
| 日期 | 2026-12-24 |
| 機器 | GitHub Actions `ubuntu-24.04` runner，4 核心、16 GB 記憶體 |
| openbmc | `851a1c4d56`，和 Step 6、7 相同 |
| machine | `evb-ast2600`，QEMU 用 `-M ast2600-evb`，記憶體 1 GiB、兩顆 CPU |
| image | SHA-256 `e8a20e4ebf7b06dbde6068822a57909658f82cb2795be2edb20074c48444f23b`。私鑰每次編譯都不同，但簽章不在這個檔案裡，只在更新用的 `.tar` 裡（Step 15 用三把不同的私鑰編 `learn-board`，SHA-256 都相同） |

留在 [Actions 的 artifact](https://github.com/poyilee1030/learn-openbmc/actions/runs/51427644439)，到 2027-03-24。

### 編譯時間

| 情況 | CPU | 分鐘 | 沿用的快取 |
| --- | --- | --- | --- |
| 第一次編 `evb-learn`，只有 Romulus 的快取 | Intel Xeon 6975P-C | 41 | 3382 項裡的 2983 項 |
| 改了幾份設定再編 | AMD EPYC 9V74 | 11 | 3382 項裡的 3336 項 |

同一次執行裡也重編了 `romulus-learn`，SHA-256 和 Step 7 的 `91ca63b0…` 相同：這一步加的東西沒有影響到 Romulus。

### 驗收

`scripts/accept-step08.sh` 在兩種 QEMU 上各跑一次：

| 檢查 | 官方 QEMU 11.0.2，EPYC 9V45 | Ubuntu QEMU 8.2.2，Xeon 6975P-C |
| --- | --- | --- |
| 登入提示 | 49.4 秒 | 57.8 秒 |
| Ready | ✅ 62.5 秒 | ✅ 75.9 秒 |
| 沒有卡住的服務 | ✅ 失敗 0 個，還在等的 0 個 | ✅ 同左 |
| 設定檔在 image 裡，不是開機後放的 | ✅ | ✅ |
| 到 Ready 之後，感測器多久出現 | ✅ 1 秒 | ✅ 1 秒 |
| 從 `Chassis` 找得到感測器 | ✅ | ✅ |
| 42、25、61.5 度 | ✅ 四層都相同 | ✅ 四層都相同 |
| 42.3 度 | ✅ QEMU 42.296，其他三層都是 42 | ✅ 同左 |
| −10.3 度 | ✅ QEMU −10.296，其他三層都是 −10.5 | ✅ 同左 |
| Redfish 幾秒看得到，中位數 | ✅ 0.410 秒 | ✅ 0.210 秒 |

照著教學頁的指令再跑兩次（Ubuntu QEMU，EPYC 7763 和 9V74），也全部符合：登入 72.6、73.2 秒，Ready 102.4、97.3 秒，中位數 0.560、0.555 秒。Web UI 的 Sensors 頁也看得到 42 度。

### 改溫度之後，每一層幾秒看得到

每一台各量 40 次，寫法是「最快／中位數／最慢」，單位是秒：

| 哪一層 | 官方 QEMU，EPYC 9V45 | Ubuntu QEMU，Xeon 6975P-C | Ubuntu QEMU，EPYC 7763 | Ubuntu QEMU，EPYC 9V74 |
| --- | --- | --- | --- | --- |
| sysfs | 0.03／0.05／0.07 | 0.03／0.06／0.14 | 0.05／0.09／0.30 | 0.04／0.09／0.15 |
| D-Bus | 0.25／0.42／1.77 | 0.09／0.24／1.99 | 0.15／0.49／0.71 | 0.16／0.44／4.97 |
| Redfish | 0.35／0.41／2.96 | 0.15／0.21／2.68 | 0.25／0.56／0.64 | 0.26／0.56／6.33 |

- **容差：** Redfish 的中位數 1.0 秒以內。dbus-sensors 每 0.5 秒讀一次，加上問一次 Redfish 約 0.2 秒，所以平常在 0.2 到 0.8 秒。
- **比中位數，不比最慢的：** 上表四次裡有三次，最慢的那次要 3 到 6 秒。sysfs 沒有變慢，所以慢在後面的服務，原因沒有查。在舊的 image 上試跑時也有一次 4.6 秒，那次連 sysfs 都要 1.6 秒。最慢的照樣印出來。
- **這是看得到的時間，不是變了的時間。** 工具一直輪流問，問一次 sysfs 約 0.04 秒、D-Bus 約 0.07 秒、Redfish 約 0.2 秒，再停 0.05 秒，所以秒數最多會多出一輪。

### 0.5 度一格

設定值不在格子上時，各層實際讀到的（QEMU 8.2.2）：

| 設定 | QEMU 存的 | sysfs、D-Bus、Redfish |
| --- | --- | --- |
| 42.3 | 42.296 | 42 |
| 85.1 | 85.097 | 85 |
| 127.9 | 127.898 | 127.5 |
| −10.3 | −10.296 | −10.5 |

device tree 寫的是 `national,lm75`，驅動只取最高的 9 個 bit，往下捨去。JSON 的 `Type` 寫 `TMP75` 不影響，因為裝置在開機時就已經綁好驅動了。Step 1 到 7 之間試的 42、25、61.5 度剛好都在格子上，所以那時沒有看出來。

### 到不了 Ready 的兩個原因

都在舊的 image 上試過（[第一次](https://github.com/poyilee1030/learn-openbmc/actions/runs/51421653918)、[第二次](https://github.com/poyilee1030/learn-openbmc/actions/runs/51424078991)），兩種 QEMU 都一樣：

| 做了什麼 | 結果 |
| --- | --- |
| 什麼都沒改 | `NotReady`。`list-jobs` 有 11 個，`running` 的是 LED Group Manager 和 `mapper-wait@-org-openbmc-control-power0` |
| 給 LED 一份空的設定 | LED 的服務好了，還是 `NotReady`，重開機後等了 254 秒也一樣 |
| 再把 `mapper-wait@-org-openbmc-control-power0` 遮掉 | 官方 QEMU 65.2 秒、Ubuntu QEMU 73.9 秒到 `Ready`，沒有服務失敗 |

### 弄斷其中一層

都在新的 image 上試過（[第一次](https://github.com/poyilee1030/learn-openbmc/actions/runs/51435952564)、[第二次](https://github.com/poyilee1030/learn-openbmc/actions/runs/51437504614)）。QEMU 裡的溫度一直是 42 度：

| 弄斷什麼 | sysfs | D-Bus 的 `Value` | Redfish 的感測器 | `Chassis` 底下 |
| --- | --- | --- | --- | --- |
| 拿掉 kernel 驅動（`unbind`） | 沒有檔案 | `nan` | 200，`Reading` 是 `null`，`Health` 是 `OK` | 感測器還列著 |
| 再綁回來，等 8 秒 | 42000 | 還是 `nan`，要重啟 hwmontempsensor | 還是 `null` | 同上 |
| 停掉 hwmontempsensor | 42000 | 名稱不見 | 404 | 感測器清單是空的 |
| 停掉 entity-manager | 42000 | 名稱不見，hwmontempsensor 也跟著停 | 404 | 整塊板子不見 |
| 只再啟動 entity-manager，等 25 秒 | 42000 | 名稱不見，要自己啟動 hwmontempsensor | 404 | 板子回來，感測器清單是空的 |
| JSON 的 `Address` 改成 `0x4e` | 42000 | 沒有這個物件 | 404 | 感測器清單是空的 |
| JSON 的 `Type` 改成 `LM999` | 42000 | 沒有這個物件 | 404 | 感測器清單是空的 |
| JSON 多一個逗號 | 42000 | 沒有這個物件 | 404 | 整塊板子不見 |

後三個都要先停掉 entity-manager、刪掉 `/var/configuration/system.json` 再啟動。不刪的話，改了 JSON 沒有作用：`Address` 改成 `0x4e`，D-Bus 上還是 77（0x4d），溫度照樣讀得到。

### 還沒量

- 在自己的筆電上編和驗收。
- 真的感測器。真的晶片有轉換時間和雜訊，I2C 也可能出錯，QEMU 都沒有。
- 主機開著的時候。這塊板子 `obmcutil poweron` 會失敗。
- 為什麼偶爾有一次要 3 到 6 秒。[Step 9](#redfish-偶爾要好幾秒的原因) 查到了：和感測器無關。

### 踩到的坑

| 原本以為 | 實際上 |
| --- | --- |
| LED 服務一直失敗，就是它擋住 `Ready` | 只是其中一個。另一個在等永遠不會出現的東西，沒有時限，所以沒有錯誤訊息，`systemctl --failed` 也是空的。要看 `systemctl list-jobs` |
| JSON 寫 `TMP75`，解析度就是 TMP75 的 | 驅動由 device tree 決定，這裡是 LM75，0.5 度一格 |
| 設 42、25、61.5 度都對，數值就沒有問題 | 三個剛好都在 0.5 度的格子上。要設 42.3 才看得出捨去 |
| 到了 `Ready`，感測器就讀得到 | 還要再等一秒左右，entity-manager 和 dbus-sensors 還沒忙完。工具改成會等 |
| `FILESEXTRAPATHS` 只是多找一個目錄，不用限定 machine | Romulus 的 layer 也有一份 `led-group-config.json`，沒限定的話它會拿到這份空的，LED 全部不見（自審發現）。第一次編出來的 Romulus 真的和 Step 7 不同，限定之後就相同了 |
| 連續改好幾次溫度就能量時間 | 下一次剛好接在 dbus-sensors 讀完之後，每次都要等滿 0.5 秒，量出來偏慢。改成每次重新登入 |
| 改溫度就一定有新的值可以等 | 亂數剛好選到和上一次同一格時，沒有東西會變，那一次沒有秒數。改成整數和 .5 輪流 |
| 換一把簽章的私鑰，重編就會用新的 | BitBake 只看檔名。名稱相同時，它會沿用快取裡舊的公鑰（讀原始碼，沒有實測），所以檔名帶公鑰的 SHA-256 |
| 在 BMC 上改 JSON，重啟 entity-manager 就會生效 | 它先用 `/var/configuration/system.json` 存的那份，要刪掉才會重讀。第一次試時沒注意到，差點寫下「位址寫錯也讀得到」 |

## Step 9：溫度門檻與事件

### 環境

| 項目 | 值 |
| --- | --- |
| 日期 | 2026-12-24 |
| 機器 | GitHub Actions `ubuntu-24.04` runner，4 核心、16 GB 記憶體 |
| openbmc | `851a1c4d56`，和 Step 6 到 8 相同。dbus-sensors 是 `9cbe163`，bmcweb 是 `7a92009` |
| machine | `evb-ast2600`，和 Step 8 相同 |
| 門檻 | 警告 80 度、嚴重 90 度，hysteresis 都是 2 度 |
| image | SHA-256 `f8abfc42811feaa4b4e93b28c80ed1c14982c67b297a71f1e56eba07866de557` |

留在 [Actions 的 artifact](https://github.com/poyilee1030/learn-openbmc/actions/runs/51454090469)，到 2027-03-23。這個分支第一次編花了 43 分鐘，之後重編 5 分鐘，兩次的 SHA-256 相同。同一次執行裡重編的 `romulus-learn`，SHA-256 和 Step 7 的 `91ca63b0…` 相同。

### 驗收

`scripts/accept-step09.sh` 在兩種 QEMU 上各跑一次：

| 檢查 | 官方 QEMU 11.0.2，EPYC 9V74 | Ubuntu QEMU 8.2.2，Xeon 8573C |
| --- | --- | --- |
| 門檻從 JSON 走到 D-Bus 和 Redfish | ✅ 80 和 90 | ✅ 同左 |
| 固定的 12 個溫度，警告和 `Health` 在該變的時候變 | ✅ 10 個事件，和函式庫每一個都相同 | ✅ 同左 |
| 60 個隨機的溫度 | ✅ 48 個事件，每一個都相同 | ✅ 44 個事件，每一個都相同 |
| 改溫度到 D-Bus 送出警告（最快／中位數／最慢） | 0.22／0.29／0.64 秒 | 0.11／0.24／1.26 秒 |
| 改溫度到 Redfish 的 `Health` 改變 | ✅ 0.45／0.55／7.90 秒 | ✅ 0.36／0.52／8.33 秒 |
| 沒寫 `Hysteresis` | ✅ 只差在 79.5、77、89.5、87 度 | ✅ 同左 |
| 把 2.55 給函式庫 | ✅ 每一個都相同 | ✅ 同左 |
| 有一個 `Severity` 看不懂 | ✅ 函式庫不收，90 度的照樣警告 | ✅ 同左 |
| 同一個警告設兩次 | ✅ 函式庫不收，hwmontempsensor 當掉 2 次，Redfish 回 404 | ✅ 同左，Redfish 回 500 |

同一個 image 也再跑了 `scripts/accept-step08.sh`，兩種 QEMU 都全部符合。Redfish 的中位數是 0.41 秒和 0.56 秒，最慢 0.65 秒和 9.45 秒。

審查之後 `alarm-trace` 又改過，所以用同一個 image 在兩種 QEMU 上[再驗收一次](https://github.com/poyilee1030/learn-openbmc/actions/runs/51459236040)，還是全部符合，Redfish 的中位數是 0.56 秒和 0.50 秒。

- **容差：** 事件和 `Health` 沒有容差，每一個溫度都要剛好相同。時間看 Redfish 的中位數，1.5 秒以內。不看最慢的：剛開機的頭一分鐘會有一兩次要好幾秒，見下面[Redfish 偶爾要好幾秒的原因](#redfish-偶爾要好幾秒的原因)。
- **秒數不要和 Step 8 比。** 工具看到新的值、問完 Redfish 才改下一個，每次都接在 dbus-sensors 讀完之後差不多的時間。Step 8 是在隨機的時間點改。
- **隨機的那段每次都不同，** 所以事件的個數也不同。60 個溫度有 34 到 51 個事件（五次）。

### 設定寫錯時，兩邊各怎麼做

都在 BMC 上實測，JSON 一次改一個地方（[第一次](https://github.com/poyilee1030/learn-openbmc/actions/runs/51444615720)、[第二次](https://github.com/poyilee1030/learn-openbmc/actions/runs/51447964550)、[第三次](https://github.com/poyilee1030/learn-openbmc/actions/runs/51454733481)）：

| JSON | Step 2 的函式庫 | dbus-sensors |
| --- | --- | --- |
| 沒寫 `Hysteresis` | 當成 0 | 當成量程的 1%，2.55 度。80 度的警告在 77.5 還在，77 解除 |
| `Hysteresis` 是 −2 | 整份不收 | 收下，不報錯 |
| `Severity` 是 7，或 `Direction` 是 `above` | 整份不收 | 跳過那一個，90 度的照樣警告 |
| 少了 `Value`，寫在第一個 | 整份不收 | 一個門檻都沒有，95 度也是 `OK`。log 有 `Malformed threshold` |
| 少了 `Value`，寫在最後 | 整份不收 | 前面的還在 |
| `Value` 是 `"hot"` | 整份不收 | hwmontempsensor 當掉：`Cannot translate type … to double` |
| 同一個警告設兩次 | 整份不收 | hwmontempsensor 當掉：`sd_bus_add_object_vtable: … File exists`。重新啟動之後又當掉。較快的 QEMU 上 systemd 約 17 秒後放棄（`start-limit-hit`），Redfish 先回 500，之後是 404；Ubuntu 的 QEMU 上它一直重試，一分鐘內 Redfish 都是 500 |

當掉的是讀**所有**溫度感測器的那支服務，不是只有設錯的那一顆。

### 其他行為

| 做了什麼 | 結果 |
| --- | --- |
| 85 度時拿掉 kernel 驅動 | `Reading` 是 `null`，警告留著，`Health` 還是 `Warning` |
| 85 度降到 79 度，重新啟動 hwmontempsensor | 警告不見，`Health` 變成 `OK`。它只把狀態記在記憶體裡 |
| 85 度時重新啟動 hwmontempsensor | 第一次讀就再警告 |
| 95 度只停一下子，隨機的時間點，兩種 QEMU 各 20 次 | 0.1 秒看到 9 次，0.25 秒 15 次，0.5 秒 34 次，0.75 秒和 1 秒 40 次都看到 |
| 門檻的 `Severity` 設成 4 | D-Bus 有 `HardShutdownAlarmHigh`，85 度時 Redfish 還是 `OK`，bmcweb 只看 warning 和 critical |
| 找事件紀錄 | Redfish 的 `EventLog` 是空的，這個 image 裡沒有服務聽 `ThresholdAsserted`。log 只印前 9 次「超過」，不是狀態改變才印，解除時不印 |
| 看 `Chassis` 那一頁 | `Status` 只有 `State`，沒有 `Health`，不會反映底下的感測器 |

### Redfish 偶爾要好幾秒的原因

Step 8 留下的問題。連續改溫度約三分鐘，同時錄 bmcweb 在 D-Bus 上的對話，八台機器（[第一次](https://github.com/poyilee1030/learn-openbmc/actions/runs/51446212615)、[第二次](https://github.com/poyilee1030/learn-openbmc/actions/runs/51446654877)）：

- **八台都有，** 超過 1 秒的每台 1 到 4 次，共 18 次，每台最慢的是 3.7 到 7.6 秒。都在量測開始後 36 秒內，之後的兩分多鐘，最慢的一次 0.65 秒。
- **18 次都發生在 `systemd-hostnamed` 或 `systemd-timedated` 結束的前後，** 最早早 2 秒，最晚晚 7 秒。這兩支有人問才啟動，閒置一陣子就自己結束。
- **慢的不是 D-Bus，也不是感測器。** 那幾次 bmcweb 都是過了 1.2 到 7.4 秒才送出第一個 D-Bus 問題，送出之後每一個都在 0.6 秒內有回答。那幾秒兩顆 CPU 幾乎都在 kernel 裡忙。
- **故意停掉它們，就會慢。** [另外一次](https://github.com/poyilee1030/learn-openbmc/actions/runs/51449037290)，兩種 QEMU 各一台，每支各停 3 次：這 12 次，停掉之後最慢的那次 Redfish 都要 3.5 到 6.9 秒，停之前最慢 0.5 秒。停別的服務（`boot-counter`，和三支臨時的 `sleep`）24 次，最慢 0.6 秒。停它們要 2.6 到 6.6 秒，CPU 沒有閒置，約七成在 kernel。
- **沒有往下查** kernel 那幾秒在收拾什麼。只給一支臨時服務加上它們的 `PrivateNetwork` 或 `ProtectSystem`、`PrivateTmp`，不會慢。

所以 BMC 剛到 `Ready` 的頭一分鐘，量到的最慢時間不算數。

### 還沒量

- 在自己的筆電上編和驗收。
- 太冷的警告（下限），只在假的 BMC 上測過。
- 真的感測器。在門檻附近會有雜訊，QEMU 沒有。
- `PollRate` 改短之後，能不能看到更短的高溫。

### 踩到的坑

| 原本以為 | 實際上 |
| --- | --- |
| 同一個警告設兩次，dbus-sensors 兩個都收，會來回跳 | 讀原始碼的結論，錯了。它替每個門檻登記一個 property，名稱重複，sdbusplus 丟例外，服務當掉。驗收腳本第一版等著看它來回跳，跑了才知道 |
| 一直當掉的服務，systemd 很快就會放棄 | 30 秒內啟動第三次才會被拒絕。每次要等 5 秒才重新啟動，QEMU 慢的時候湊不到，會一直重試。驗收改成數它當掉幾次 |
| 只熱一下子的試驗，次數可以用「輸出不是 0 個事件」來數 | 連線斷掉時輸出也不是「0 個」，全部算成看到。第一次的結果丟掉，改成直接數收到的事件重量 |
| entity-manager 給的 `Severity` 是整數 | 清單裡的數字一律是小數，`Severity` 是 0.0。工具拿它當編號，一碰到真的 BMC 就會停。先錄了一份真的回答，再照著改假資料，測試才紅 |
| SSH 斷線，BMC 上的 `busctl monitor` 就會結束 | 不會，它要等到下一次有東西要印才發現沒有人聽。跑六十幾次工具之後，BMC 就不收新的連線。現在斷線時會把它關掉 |
| D-Bus 的 `Value` 變了，警告可能還沒變 | 同一次處理裡先改 `Value` 再比門檻，做完才回答別人。一次拿全部的 property，兩個一定一致 |
| 兩邊都沒有事件，算相同 | 門檻寫錯、兩邊都不警告，也會通過。驗收要求事件要夠多，另外有一段固定的溫度，答案寫死在腳本裡 |

## Step 10：FRU 資料

### 環境

| 項目 | 值 |
| --- | --- |
| 日期 | 2026-12-24 |
| 機器 | GitHub Actions `ubuntu-24.04` runner，4 核心、16 GB 記憶體 |
| openbmc | `851a1c4d56`，和 Step 6 到 9 相同。entity-manager（含 fru-device）是 `bf230e1`，kernel 是 6.18.68 |
| machine | `evb-ast2600`，和 Step 8 相同。EEPROM 換成 QEMU 的 `at24c-eeprom`，256 byte，在 I2C bus 7、位址 `0x50` |
| 板子的身分 | `BOARD_PRODUCT_NAME` 是 `QEMU Learn Board`，由 `tools/fru` 產生，用掉 136 byte |
| image | SHA-256 `0257f5ed4afc97557f6ecb26c7a5b446fa7c26d6707ba1072ce3994f3c7af643` |

留在 [Actions 的 artifact](https://github.com/poyilee1030/learn-openbmc/actions/runs/51468398636)，到 2027-03-24。這個分支[第一次編](https://github.com/poyilee1030/learn-openbmc/actions/runs/51463262582)花了 43 分鐘，之後重編 4 分鐘，兩次的 SHA-256 相同。同一次執行裡重編的 `romulus-learn`，SHA-256 和 Step 7 的 `91ca63b0…` 相同。

### 驗收

`scripts/accept-step10.sh` 在兩種 QEMU 上[各跑一次](https://github.com/poyilee1030/learn-openbmc/actions/runs/51474657021)：

| 檢查 | 官方 QEMU 11.0.2，Xeon 6975P-C | Ubuntu QEMU 8.2.2，EPYC 7763 |
| --- | --- | --- |
| EEPROM 是空的 | ✅ D-Bus 上 0 個，Redfish 回 404 | ✅ 同左 |
| 自己寫的產品名稱出現在 D-Bus | ✅ `QEMU Learn Board`，10 個欄位都相同 | ✅ 同左 |
| 名稱對，感測器出現 | ✅ 寫完 2.0 秒後有名稱，再過 2.5 秒有感測器，Redfish 回 200 | ✅ 3.6 秒，再過 2.2 秒，200 |
| EEPROM 裡就是那 256 個 byte | ✅ | ✅ |
| 換成別的名稱，感測器不見 | ✅ 寫完 2.4 秒後，Redfish 回 404 | ✅ 3.3 秒，404 |
| 名稱後面多一個 2，也不認 | ✅ 404 | ✅ 404 |
| `tools/fru` 看得出三種都壞了 | ✅ | ✅ |
| 開頭的 checksum 錯 | ✅ `WriteFru` 照收，之後讀不到，404 | ✅ 同左 |
| 長度錯 | ✅ `WriteFru` 不收，直接寫進去就讀不到，404 | ✅ 同左 |
| 一區的 checksum 錯 | ✅ `WriteFru` 不收，直接寫進去照樣認，200 | ✅ 同左 |
| 重開機之後，沒有人寫也認得 | ✅ 200 | ✅ 200 |

同一個 image 也再跑了 Step 8 和 9 的驗收，兩種 QEMU 都全部符合，指令一個字都沒有改。Redfish 的中位數，Step 8 是 0.405 秒和 0.545 秒，Step 9 都是 0.51 秒。

反過來，把 `accept-step10.sh` 跑在 Step 9 的 image 上（`Probe` 還是 `TRUE`），[結果是紅的](https://github.com/poyilee1030/learn-openbmc/actions/runs/51466650783)：空的、換名稱、多一個 2、開頭的 checksum 錯、長度錯，這 5 列都抓到感測器還在。那次用的也是等 10 秒的版本。

- **容差：** 沒有。每一列不是有就是沒有，FRU 的欄位要一字不差。秒數只印出來，不當標準。
- **「感測器不出現」怎麼算：** D-Bus 上先看到新的 FRU，再等 30 秒，D-Bus 上的板子和感測器都沒有，Redfish 兩頁都回 404。依據在下面：名稱出現之後，40 次裡最慢 8.2 秒就有感測器。
- **本來定 10 秒，太短。** 編好 image 的[那次執行](https://github.com/poyilee1030/learn-openbmc/actions/runs/51468398636)用 10 秒驗收過，也是全部符合。但之前試驗時，有一次寫完 [16.1 秒](https://github.com/poyilee1030/learn-openbmc/actions/runs/51465264122)感測器才出現，只等 10 秒可能把「還沒出現」當成「不出現」，所以改成 30 秒，用同一個 image 再驗收。上面是改過之後的結果。

### 寫進 FRU 之後，幾秒才有反應

在 BMC 上計時，每種 QEMU 各寫 20 次，中間都換成別的名稱（[執行頁面](https://github.com/poyilee1030/learn-openbmc/actions/runs/51474657021)）。第一次是剛到 `Ready` 就寫：

| 從名稱出現在 D-Bus，到感測器出現 | 最快 | 中位數 | 最慢 |
| --- | --- | --- | --- |
| 官方 QEMU 11.0.2，Xeon 6975P-C | 2.35 秒 | 2.47 秒 | 2.71 秒 |
| Ubuntu QEMU 8.2.2，EPYC 7763 | 2.69 秒 | 2.78 秒 | 8.20 秒 |

這張表是 BMC 的秒。Step 12 發現這台 machine 的 BMC 走 1 秒，外面過了 1.2 秒，所以最慢的 8.20 秒在外面是 9.84 秒。驗收等的 30 秒是外面的，結論不變。

從這台電腦看，每次都要重新連一次 SSH，所以比較慢。Ubuntu 的 QEMU，各 12 次：

| 從開始呼叫 `WriteFru` 算起 | 最快 | 中位數 | 最慢 |
| --- | --- | --- | --- |
| 寫對的名稱，感測器出現 | 5.2 秒 | 5.7 秒 | 6.6 秒 |
| 寫別的名稱，感測器不見 | 3.2 秒 | 3.3 秒 | 4.0 秒 |

偶爾會慢很多：驗收時量過一次 16.1 秒才出現，一次 10.2 秒才不見。原因沒有查，像是 Step 9 看到的，[整台 BMC 忙了幾秒](#redfish-偶爾要好幾秒的原因)。

### FRU 壞掉時，三個地方各怎麼做

每次只改壞一個地方，在 BMC 上實測（[第一次](https://github.com/poyilee1030/learn-openbmc/actions/runs/51462462280)、[第二次](https://github.com/poyilee1030/learn-openbmc/actions/runs/51462999892)、[第三次](https://github.com/poyilee1030/learn-openbmc/actions/runs/51470776222)）：

| 壞在哪裡 | `tools/fru` | `WriteFru` | 已經在 EEPROM 裡，fru-device 去讀 |
| --- | --- | --- | --- |
| 開頭的 checksum | 結束碼 1 | **照收，寫完就讀不到** | 當成沒有 FRU，沒有 log |
| 一區的 checksum | 結束碼 1 | `Invalid argument` | **照用**，log 有 `Checksum error in FRU area` |
| 一區的長度是 0 | 結束碼 1 | `Invalid argument` | 整份不要，log 有 `Length of a common FRU area can't be zero` |
| 一區的長度超出 EEPROM | 結束碼 1 | `Invalid argument` | 整份不要，log 是 `failed to read eeprom` |
| 第一個欄位的長度超出那一區 | 結束碼 1 | `Invalid argument` | 整份不要，log 有 `FRU data field extends past end of FRU area data` |
| BOARD 的語言是 1，不是 0 或 25 | 結束碼 1 | `Invalid argument` | 整份不要，log 有 `Error while parsing BOARD_MANUFACTURER` |
| 欄位只有一個字（`0xC1`） | 不肯產生 | `Invalid argument` | 名稱還在的話照用，後面的欄位不見，log 有 `Mandatory fields absent` |

### 其他行為

| 做了什麼 | 結果 |
| --- | --- |
| 用 QEMU 自己的 EEPROM，寫好 FRU 之後重開 BMC | 內容全部變成 0，板子和感測器都不見。兩種 QEMU 都一樣 |
| 換成 `at24c-eeprom`，一樣重開 | 內容還在，沒有人寫，感測器自己出現 |
| 讀整個 `7-0050/eeprom` | 讀到 256 byte 之後 `Connection timed out`。device tree 寫的是 `atmel,24c08`，1024 byte，QEMU 只有前 256 |
| 名稱是 `QEMU Learn Board 2`，`Probe` 沒寫 `$` | 也認了 |
| 只改 `PRODUCT_PRODUCT_NAME` | 感測器還在，`Probe` 看的是 BOARD |
| `BOARD_PRODUCT_NAME` 是空的 | D-Bus 上的物件改用 PRODUCT 的名稱，感測器不見 |
| 看 `Chassis/QEMU_Board` | 沒有 `Manufacturer`、`Model`、`SerialNumber`。設定檔沒有寫，bmcweb 就不會列 |
| 官方的 QEMU 11.0.2，看 FruDevice 底下 | 多了 `4_29` 和 `5_29`：那兩條 bus 的 `0x1d` 有東西會回答，但不是 FRU。Ubuntu 的 8.2.2 沒有 |

### 還沒量

- 在自己的筆電上編和驗收。
- 真的 EEPROM。真的寫一次要等幾 ms，也可能有寫入保護，QEMU 都沒有。
- 兩塊相同的板子，或 FRU 在 mux 後面。
- MULTIRECORD 那一區。`tools/fru` 不產生，也不看。

### 踩到的坑

| 原本以為 | 實際上 |
| --- | --- |
| 寫進 QEMU 的 EEPROM，重開 BMC 還在 | QEMU 自己放的那顆，reset 時會回到最初的內容，也就是 0。原始碼的註解說真的 EEPROM 不是這樣 |
| 把檔案接給 `at24c-eeprom`，一開機就有內容 | QEMU 的檔案大小以 512 byte 為單位，256 的接不上：`Backing file size 512 != 256`。所以改成到 `Ready` 之後再寫 |
| 版本寫 `1` 很正常 | 長度 1 的 ASCII 欄位開頭是 `0xC1`，就是結束的記號。checksum 全對，但後面的欄位都不見。第一輪試驗的 `WriteFru` 全部被拒絕，就是這個原因 |
| `WriteFru` 會先檢查，所以寫得進去的一定讀得出來 | 它不看開頭的 checksum。驗收腳本第一版寫「不收」，跑了才知道 |
| 測試裡手算的標準答案不會錯 | 第一版的長度多算了兩個 8 byte，日期也換算錯，和工具不同時才發現。兩邊各自算，才抓得到 |
| 重新掃一次之後，感測器馬上就在 | fru-device 等 1 秒才掃，內容有變的話，先拿掉舊的物件，再放新的。太快看，會看到還沒變的樣子 |

## Step 11：在 bmcweb 加一個欄位

### 環境

| 項目 | 值 |
| --- | --- |
| 日期 | 2026-12-24 |
| 機器 | GitHub Actions `ubuntu-24.04` runner，4 核心、16 GB 記憶體 |
| openbmc | `851a1c4d56`，和 Step 6 到 10 相同。bmcweb 是 `7a92009`，sdbusplus 是 `69b33d9` |
| machine | `romulus`。`evb-ast2600` 也套同一個 patch，用來重跑 Step 8 到 10 |
| 欄位 | `Managers/bmc` 的 `Oem.poyilee1030_github_io`，有 `@odata.type` 和 `BootCount` |
| `romulus-learn` | SHA-256 `200bef8bf7f82d8d691f2a557188dd12b92653580fc4cc471e7f56d7015b24d8` |
| `evb-learn` | SHA-256 `8bfc3a34ae5f65ef02f65eb50a158511d150856909e6ac0e1b77796f8bf91a92` |

兩個都留在 [Actions 的 artifact](https://github.com/poyilee1030/learn-openbmc/actions/runs/51485774779)，到 2027-03-24。Step 7 的 `romulus-learn`（`91ca63b0…`）和 Step 10 的 `evb-learn`（`0257f5ed…`）沒有這個欄位，要和這一步比，就用這裡的。沒有 `meta-learn` 的 Romulus 沒變，SHA-256 還是 Step 6 的 `23a6b7fc…`。

有快取時，`-L` 重編一次 4 分鐘，bmcweb 和打包重做，其他沿用。`evb-learn` 在這個分支[第一次編](https://github.com/poyilee1030/learn-openbmc/actions/runs/51480981124)花了 41 分鐘，之後 7 分鐘。兩次編出來的 image，SHA-256 都相同。

### 驗收

`scripts/accept-step11.sh` 在兩種 QEMU 上[各跑一次](https://github.com/poyilee1030/learn-openbmc/actions/runs/51493612389)，這是 `romulus-learn` 的：

| 檢查 | 官方 QEMU 11.0.2，Xeon 6975P-C | Ubuntu QEMU 8.2.2，Xeon 8573C |
| --- | --- | --- |
| 第一次開機 | ✅ Redfish 和 `busctl` 都說 1 | ✅ 同左 |
| 說得出這個欄位是什麼 | ✅ JSON schema 拿得到，名稱對得上，`$metadata` 也有 | ✅ 同左 |
| 重開機之後加 1 | ✅ 從 1 變成 2，`busctl` 也是 2 | ✅ 同左 |
| 停掉開機計數器 | ✅ `Managers/bmc` 回 200，沒有這一塊，其他欄位沒變 | ✅ 同左 |
| 啟動回來 | ✅ 兩邊都是 2 | ✅ 同左 |
| 歸零之後 | ✅ 兩邊都是 0 | ✅ 同左 |
| Step 4 的驗收 | ✅ 12 項全過 | ✅ 12 項全過 |

`evb-learn` 沒有 Step 4 那一列，其他 6 項在每種 QEMU 上各跑 3 次，也都全過。

同一批 image 也再跑了前幾步的驗收（[執行頁面](https://github.com/poyilee1030/learn-openbmc/actions/runs/51485774779)）：Step 7 到 10，兩種 QEMU 都全部符合。Step 7 那一份包含 Step 3 和 4，這次斷電只試 5 個位置，因為計數器沒有改。根目錄比沒有 `meta-learn` 的多 17,284 byte，Step 7 時是 15,984。

- **容差：** 沒有。次數要一模一樣，而且要是整數。停掉前後，除了 `DateTime` 和我們的那一塊，整頁一個字都不能變。
- **第一次驗收有一項沒過，是腳本的問題：** 在[那次執行](https://github.com/poyilee1030/learn-openbmc/actions/runs/51485774779)裡，Ubuntu QEMU 上的 `evb-learn` 說「其他欄位變了」。比對兩份內容，差別只有 `Links` 多了 `ManagerForChassis`：板子在重開機後幾秒才從 entity-manager 出現，剛好在停掉計數器的時候。改成等整頁連續 30 秒都一樣才開始比，上面是改過之後，用同一批 image 再驗收的結果。
- **比 ROADMAP 多驗的：** ROADMAP 只要求加 1、停掉仍回 200、Step 4 全過。欄位的說明書、停掉時整塊不見、啟動回來、歸零之後是 0，是這裡加的。

單元測試用 `scripts/test-bmcweb.sh` 編，[在 GitHub 上](https://github.com/poyilee1030/learn-openbmc/actions/runs/51482383314)第一次 5.5 分鐘。故意把 patch 改錯七種（不寫欄位、錯誤回 500、錯誤當成 0、留下空殼、只讀 32 位元、0 當成沒有、型別名稱寫錯），[七種都抓到](https://github.com/poyilee1030/learn-openbmc/actions/runs/51481047149)。

### 多問這一次，慢了多少

`Managers/bmc` 現在問 D-Bus 11 次，Step 4 是 10 次。同一台 BMC 上輪流量，有欄位和停掉計數器各 60 次（[執行頁面](https://github.com/poyilee1030/learn-openbmc/actions/runs/51483057683)，Ubuntu QEMU 8.2.2，Xeon 6975P-C）：

| | 最快 | 中位數 | 最慢 |
| --- | --- | --- | --- |
| 有欄位 | 0.206 秒 | 0.235 秒 | 0.483 秒 |
| 計數器停掉 | 0.193 秒 | 0.230 秒 | 0.334 秒 |

中位數差 5 ms，比同一種做法每次之間的差別還小，分不出是不是真的變慢。

### 計數器出事時，Redfish 會怎樣

| 做了什麼 | 結果 |
| --- | --- |
| 停掉 | 200，0.25 秒，整塊不見，其他欄位不變 |
| 卡住（`kill -STOP`） | 200，但要 **25.3 秒**，整塊不見。同時問 `Systems/system` 只要 0.37 秒 |
| 讓它繼續跑 | 馬上恢復 |
| 歸零 | `BootCount` 是 `0`，欄位還在 |
| 別的程式搶走 D-Bus 名稱，說 999 | **Redfish 照樣顯示 999**，`systemctl is-active boot-counter` 還是 `active`。搶的人走了就恢復 |

25 秒是 D-Bus 預設的時限。這一頁問的其他服務卡住也是一樣，所以沒有替這個欄位另外設。

### 其他行為

| 做了什麼 | 結果 |
| --- | --- |
| 沒有登入就問 | 401 |
| 用 `PATCH` 改 `BootCount` | 400，`PropertyUnknown` |
| 內容沒變時帶 `If-None-Match` | `Chassis/chassis`、`Systems/system`、`eth0` 回 304，`Managers/bmc` 永遠回 200。上游的問題，記在 ROADMAP 的 Step 18 |
| 主 handler 發生錯誤，底下又有 `Oem` 的子 handler | 內容有 `error`，狀態碼卻是 200。只在單元測試裡看到，也記在 Step 18 |
| 看自己的 schema 的 `PublicationUri` | bmcweb 自己填 `redfish.dmtf.org` 底下的網址，那裡沒有這一份。要看 `Uri` |

### 還沒量

- 在自己的筆電上編、測和驗收。
- 用 DMTF 的 Redfish Service Validator 檢查 schema。
- 真的有 callback 用 `&` 時，bmcweb 本身會怎樣。教學頁用小程式和 ASan 看，沒有改壞 bmcweb 放進 image。
- bmcweb 換版本之後，patch 還套不套得上。

### 踩到的坑

| 原本以為 | 實際上 |
| --- | --- |
| 加在現成的 `Oem.OpenBmc` 底下最省事 | 規格要每個組織用自己的網域當名稱，上游也說自己改過的 schema 要換名稱。所以另外開一塊 |
| 讀不到就不寫欄位，整頁就不受影響 | 內容不受影響，時間會。計數器卡住時，整頁等 25 秒。第一版的 commit 訊息寫錯了，自審才發現 |
| 回 200 就代表那一頁沒事 | 有子 handler 的頁面，bmcweb 合併時沒有搬狀態碼。所以驗收比的是整頁的內容 |
| 到了 `Ready`，頁面就不會自己變 | evb-ast2600 的板子要再過幾秒才出現，`Links` 會多一項。前後比對之前，要先等它穩定 |
| `test-bmcweb.sh` 每次重套 patch 最乾淨 | 會蓋掉你正在改的程式。改成有改過就照改過的測，meta-learn 那邊也變了才停下來 |

## Step 12：開機流程時間軸

### 環境

| 項目 | 值 |
| --- | --- |
| 日期 | 2026-12-24 |
| 機器 | GitHub Actions `ubuntu-24.04` runner，4 核心、16 GB 記憶體 |
| machine | `evb-ast2600`。有 SPL 的是它，Romulus 的 AST2500 直接從 U-Boot 開始 |
| image | Step 11 的 `evb-learn`，SHA-256 `8bfc3a34ae5f65ef02f65eb50a158511d150856909e6ac0e1b77796f8bf91a92`。這一步沒有編 image |

每一行 console 是第幾秒，由 `boot-bmc.sh` 從外面記，0 是啟動 QEMU 的那一刻，每 5 毫秒看一次。

### 驗收

`scripts/accept-step12.sh` 在兩種 QEMU 上[各跑一次](https://github.com/poyilee1030/learn-openbmc/actions/runs/51509982476)，每次開機六次：五次用乾淨的 flash，第六次接著用第五次那一份。單位是秒：

| 哪一段 | 官方 QEMU 11.0.2，Xeon 6975P-C | 同一份 flash 再開 | Ubuntu QEMU 8.2.2，Xeon 8573C | 同一份 flash 再開 |
| --- | --- | --- | --- | --- |
| 通電到 console 第一個字 | 0.25 到 0.30 | 0.26 | 0.30 到 0.39 | 0.30 |
| SPL | 0.13 到 0.14 | 0.14 | 0.14 到 0.16 | 0.14 |
| U-Boot | 3.34 到 3.42 | 3.38 | 3.83 到 3.97 | 3.83 |
| kernel | 5.21 到 5.27 | 5.12 | 7.22 到 7.34 | 7.39 |
| initramfs | 3.21 到 3.26 | 2.20 | 5.35 到 5.58 | 4.12 |
| systemd，到登入提示為止 | 39.72 到 45.56 | 35.58 | 54.20 到 63.91 | 52.53 |
| 從通電到登入提示 | 51.93 到 57.76 | 46.66 | 71.25 到 81.06 | 68.30 |
| 從通電到 `multi-user` | 62.25 到 68.99 | 44.72 | 90.37 到 93.19 | 71.53 |
| 從通電到 `Ready` | 63.90 到 69.12 | 44.88 | 90.55 到 93.43 | 71.75 |

最慢的服務，五次的中位數，單位是 BMC 的秒（乘 1.2 才是外面的）：

| 服務 | 官方 QEMU | Ubuntu 的 QEMU |
| --- | --- | --- |
| `dropbearkey.service` | 23.9 | 35.0 |
| `logrotate.service` | 18.6 | 28.9 |
| `mapper-wait@-xyz-openbmc_project-state-host0.service` | 20.0 | 22.9 |

| 檢查 | 標準 | 官方 QEMU | Ubuntu 的 QEMU |
| --- | --- | --- | --- |
| 每一次都順利結束 | 結束碼都是 0 | 6 次 | 6 次 |
| 五段都有起點 | 每一次 | 5 次 | 5 次 |
| 加起來就是登入提示 | 差 1 秒以內 | 0.05 到 0.37 秒 | 0.05 到 0.34 秒 |
| `Ready` 對得上 `boot-bmc.sh` 問到的 | 晚 −0.5 到 30 秒 | 1.90 到 3.81 秒 | 3.16 到 15.81 秒 |
| systemd 的起點對得上它自己記的 | 晚 0 到 1 秒 | 0.26 到 0.29 秒 | 0.36 到 0.42 秒 |
| 同一份 flash 再開一次比較快 | 比第一次開機的中位數早到 `Ready` | 67.41 → 44.88 秒 | 91.99 → 71.75 秒 |

- **「相符」怎麼算：** ROADMAP 沒有寫，這裡定為同一次開機，各段的總和和 `boot-bmc.sh` 看到登入提示的時間差 1 秒以內。它每 0.5 秒看一次，印到小數第一位，所以正常會晚 0 到 0.6 秒。
- **和 Step 8 比：** Step 8 的秒數也是 `boot-bmc.sh` 量的，只能和同一種 CPU、同一種 QEMU 比。Ubuntu 的 QEMU 加 EPYC 7763，Step 8 是登入 72.6 秒、Ready 102.4 秒。這一步[同樣的組合](https://github.com/poyilee1030/learn-openbmc/actions/runs/51502022486)五次，`boot-bmc.sh` 說登入 72.7 到 78.7 秒、Ready 94.5 到 105.2 秒，在 Step 1 定的容差（2.5 秒和 15 秒）裡。
- **三個標準是量了才改的，** 都是我一開始定得太緊：
  - 第二次開機時 `dropbearkey.service` 要在 5 秒內。EPYC 7763 上要 9.1 秒，它什麼都沒產生，只是在排隊等 CPU，所以[紅了](https://github.com/poyilee1030/learn-openbmc/actions/runs/51502022486)。改成比 `Ready`。
  - 第二次開機要比每一次第一次開機都早到 `Ready`。[有一次](https://github.com/poyilee1030/learn-openbmc/actions/runs/51507607936)第一次開機只要 49.05 秒，第二次是 48.64 秒，差一點就紅。改成和中位數比。
  - `boot-bmc.sh` 問到 `Ready` 最多晚 15 秒。[有一次](https://github.com/poyilee1030/learn-openbmc/actions/runs/51505529561) 15.94 秒，紅了，改成 30 秒。這一列要抓的是時鐘換算錯，那樣會早十秒左右，靠的是下限。
- **容差：** 同一台機器上，前四段每次最多差 0.74 秒，之後改到 bootloader、kernel 或 device tree，超過 1 秒就要說得出原因。`systemd` 那一段和 `Ready` 沿用 Step 1 的。

### BMC 的時鐘比外面慢

`ast2600-evb` 在兩種 QEMU 裡都一樣，BMC 走 1 秒，外面過 1.200 秒；Romulus 是 1.000。kernel 印 `arch_timer: cp15 timer running at 1200.00MHz`，而 QEMU 的計時器[最快 1 GHz](https://github.com/qemu/qemu/blob/v8.2.2/target/arm/cpu.c#L1436)，比例剛好是 1.2。

- `boot-bmc.sh` 印的 `multi-user`、journal、`systemd-analyze` 都是 BMC 的秒。`tools/boot-timeline` 會換算。
- 之前的紀錄受影響的只有 [Step 10](#寫進-fru-之後幾秒才有反應) 那張在 BMC 上計時的表，那裡已經補上說明。Step 8、9 的秒數是在電腦上量的。

### 第一次開機為什麼慢，又忽快忽慢

Step 1 和 Step 7 留下的問題。

每個量測都和同一台機器比。先看三種開機，11 台機器，每一種各四次（[執行頁面](https://github.com/poyilee1030/learn-openbmc/actions/runs/51500730502)），單位是秒：

| `Ready` 的中位數，比「同一份 flash 再開一次」晚多少 | `evb-ast2600`，6 台 | Romulus，5 台 |
| --- | --- | --- |
| 第一次開機 | 11.6 到 30.2 | 6.1 到 12.4 |
| 只刪掉 SSH 金鑰再開 | 0.4 到 3.4 | 1.8 到 4.5 |

同一種開機的四次之間，第一次開機最快和最慢可以差 16.3 秒，再開一次的只差 0.6 到 5.1 秒。

再把第一次開機才產生的檔案分組，開好機之後只刪掉一組，然後重開（[執行頁面](https://github.com/poyilee1030/learn-openbmc/actions/runs/51509804974)）。每一格是兩次開機，比什麼都不刪的多幾秒到 `Ready`：

| 刪掉什麼 | evb，官方 QEMU | evb，Ubuntu 的 | Romulus，官方 QEMU | Romulus，Ubuntu 的 |
| --- | --- | --- | --- | --- |
| `/var/lib/systemd` | −0.2、9.6 | −0.3、7.1 | −0.3、0.8 | 0.0、0.2 |
| 三把 SSH 金鑰 | 0.7、1.0 | 1.5、7.7 | 7.9、11.7 | 1.8、2.9 |
| `/etc` 裡金鑰以外的檔案 | 12.7、13.7 | 9.6、10.2 | 3.0、5.8 | 4.8、5.4 |
| 整個可寫區 | 20.9、24.8 | 11.6、21.4 | 8.5、9.5 | 5.6、11.3 |
| （真的第一次開機） | 6.1、15.7 | 14.9、18.3 | 9.4、9.9 | 5.8、9.0 |

- **固定變慢的是 `/etc`：** 刪掉它，8 次都慢。`evb-ast2600` 只有這幾次的 journal 裡有 `usermod` 和 `groupadd`；Romulus 沒有這兩支，也慢了 3 到 6 秒，所以不只這個原因。再往下沒有拆。
- **忽快忽慢的是金鑰：** `dropbearkey.service` 產生 RSA 金鑰要一直抽亂數，88 次裡用掉 1.0 到 13.6 秒的 CPU。它擋住 `multi-user.target`，也擋住每一條 SSH 連線。
- **還有 `logrotate`：** 刪掉 `/var/lib/systemd` 之後它才會在開機時跑，只有 `evb-ast2600` 會。它沒有擋住誰，但會搶 CPU，四次裡有兩次讓 `Ready` 晚 7 到 10 秒。只刪裡面的 `timers/` 和對時的紀錄，它不會跑。
- **排除了兩件事：** 刪掉 `machine-id` 和 `.updated`（[執行頁面](https://github.com/poyilee1030/learn-openbmc/actions/runs/51506824065)），`Ready` 只晚 0.1 到 1.3 秒。也猜過 jffs2 第一次要整理整塊空白的 flash，所以先把每一塊都寫好標記再開機，它確實少忙了 0.4 到 2.5 秒，`Ready` 卻沒有變早（[執行頁面](https://github.com/poyilee1030/learn-openbmc/actions/runs/51504216712)，8 台、96 次）。
- **Step 7 那次慢了 20 秒：** 還是沒有重現。只刪金鑰的那一組裡，Romulus 有一次用了 12.7 秒 CPU 產生金鑰，`Ready` 比同一台的其他三次晚了 11 秒以上，所以抽亂數的運氣可以解釋一大半。

### 其他行為

| 做了什麼 | 結果 |
| --- | --- |
| 在電腦上執行 `systemd-analyze -H` 問 BMC | 可以。`blame` 約 10 到 20 秒，`critical-chain` 要 40 到 50 秒，每一支服務都要問一次 |
| 看 kernel 的第一行 `[0.000000]` 什麼時候出現 | 比 `Starting kernel ...` 晚 1.8 到 3.6 秒，這段時間 kernel 在解壓縮自己 |
| 看 `systemd 262 running in system mode` 什麼時候出現 | 比 systemd 印的第一個字晚 1.4 到 1.6 秒。它先問終端機問題，console 接檔案時沒有人回答，每題等 333 毫秒 |
| 同一份 flash 開第二次 | 在 `evb-ast2600` 上，`Ready` 可能比登入提示早一秒左右 |

### 還沒量

- 在自己的筆電上量。
- 真的板子。flash 比較慢，CPU 也不同，各段的比例會不一樣。
- kernel 裡面每一個驅動各花多久。

### 踩到的坑

| 原本以為 | 實際上 |
| --- | --- |
| image 裡沒有 `systemd-analyze`，就要自己算 | 它可以在電腦上執行，隔著 SSH 問。BMC 只要有 `systemd-stdio-bridge` |
| kernel 印 `[0.000000]` 的時候，就是 kernel 開始的時候 | 前面還有兩三秒在解壓縮。交棒的是 U-Boot 的 `Starting kernel ...` |
| BMC 記的秒數，加上起點就是外面的秒數 | 差距越拉越大。畫出來是一條直線，斜率 1.2 |
| 慢的那幾次 SSH 金鑰也慢，所以是它造成的 | 只對了一半。刪掉金鑰再開一次才分得出來：它讓時間忽快忽慢，固定慢的那一段主要是 `/etc` |
| 第二次開機不用產生金鑰，那支服務一定很快 | 還是要 5 到 9 秒，幾乎都在排隊等 CPU |
| 登入提示一定比 `Ready` 早 | 第二次開機時可能反過來，工具本來印出「之後 −1.40 秒」 |

## Step 13：改 device tree

### 環境

| 項目 | 值 |
| --- | --- |
| 日期 | 2026-12-24 |
| 機器 | GitHub Actions `ubuntu-24.04` runner，4 核心、16 GB 記憶體 |
| openbmc | `851a1c4d56`，和 Step 6 到 12 相同。kernel 是 6.18.68（`5127917e`），dbus-sensors 是 `9cbe163` |
| machine | `evb-ast2600`，和 Step 8 相同 |
| `evb-learn` | 沒有改 device tree，SHA-256 `3b63e176a74d0960ec48fbbae576403122b51da81af97284ec81a0915088b102` |
| `evb-no-lm75` | device tree 沒有 `lm75@4d`，SHA-256 `213277026940fb2ad574c494b3ca14885938b066f16b9dd689c4298d16bb09b9` |
| `evb-tmp105` | `compatible` 是 `ti,tmp105`，SHA-256 `246d49fb58d08df52eaf92b6eafd9eff3b44847ba9af7b48c5c67c4f6699e4a7` |

三個 image 是[同一次執行](https://github.com/poyilee1030/learn-openbmc/actions/runs/51519377500)編的，用同一把私鑰簽，留到 2027-03-24。

### 編譯時間

EPYC 7763。`evb-ast2600` 在這個分支上還沒有快取，只接得到 Romulus 的：

| image | 花多久 | 多用多少硬碟 |
| --- | --- | --- |
| `evb-learn` | 69 分鐘，3382 個 task 裡有 2981 個來自快取 | 16 GB |
| `evb-no-lm75`，接著編 | 12 分鐘 | 不到 1 GB |
| `evb-tmp105`，接著編 | 18 分鐘 | 9 GB |

自己用 `devtool` 改（[執行頁面](https://github.com/poyilee1030/learn-openbmc/actions/runs/51520500428)）：

| 做什麼 | 花多久 |
| --- | --- |
| `devtool modify linux-aspeed` | 78 秒，原始碼 1.7 GB |
| 第一次 `devtool build` | 6 分 16 秒 |
| 只改 device tree 再 `devtool build` | 27 秒 |
| `devtool reset -r` | 24 秒，不留東西 |

### 三個 image 差在哪裡

拆開來比（[執行頁面](https://github.com/poyilee1030/learn-openbmc/actions/runs/51535371858)）：

- **相同：** 唯讀的根目錄、U-Boot、它的環境變數、initramfs，每個 byte 都一樣。kernel 的設定檔也一樣。
- **`.dtb`：** 只差那一個節點，42,039 → 41,979 byte（`tmp105` 是 42,035）。
- **kernel 的程式：** 16,597,592 byte 裡差 71 或 72 個。都是編譯時間、build ID 和內建 cpio 的檔案時間：`devtool` 的原始碼改過、沒有 commit，它就填現在的時間。

### 驗收

`scripts/accept-step13.sh` 在兩種 QEMU 上[各跑一次](https://github.com/poyilee1030/learn-openbmc/actions/runs/51541692775)，每次開機四次，九到十二分鐘。「官方」是 Jenkins 的 11.0.2，`Ubuntu` 是 8.2.2：

| 檢查 | 官方 QEMU | Ubuntu 的 QEMU | 符合 |
| --- | --- | --- | --- |
| device tree 有寫，裝置就在 | sysfs 是 lm75 national,lm75；entity-manager 不認得板子，Redfish 回 404 | 相同 | ✅ ✅ |
| device tree 加的，用 delete_device 拿不掉 | sysfs 還是 lm75 national,lm75 | 相同 | ✅ ✅ |
| device tree 沒寫，就沒有裝置 | sysfs 是 none，device tree 裡是 none | 相同 | ✅ ✅ |
| 晶片其實還在 | 直接問 0x4d，回 0x0000；旁邊的 0x4e 沒有人回答 | 相同 | ✅ ✅ |
| 手動加回來，kernel 就有了 | sysfs 是 lm75 by-hand，42.3 度讀到 42 | 相同 | ✅ ✅ |
| 手動加的，拿得掉 | sysfs 是 none | 相同 | ✅ ✅ |
| 型號寫成 tmp105，還是 0.5 度一格 | sysfs 是 tmp105 by-hand，42.3 度讀到 42 | 相同 | ✅ ✅ |
| 手動加的，寫了 update_interval 就是 0.0625 度一格 | 42.3 度讀到 42.25 | 相同 | ✅ ✅ |
| 重開機之後，手動加的就不見了 | sysfs 是 none | 相同 | ✅ ✅ |
| 認得板子的話，裝置自己回來 | 等了 5.1 秒，sysfs 是 tmp75 by-hand，device tree 裡是 none | 等了 5.5 秒，sysfs 是 tmp75 by-hand，device tree 裡是 none | ✅ ✅ |
| 自己回來的，寫了 update_interval，四層都是 0.0625 度一格 | 42.3 和 -10.3 度，讀到 42.25、-10.313 | 相同 | ✅ ✅ |
| 換成別的板子，裝置又不見 | 等了 12.9 秒，sysfs 是 none | 等了 3.3 秒，sysfs 是 none | ✅ ✅ |
| device tree 裡的型號換了，kernel 跟著換，還是 0.5 度一格 | sysfs 是 tmp105 ti,tmp105，42.3 度讀到 42 | 相同 | ✅ ✅ |
| device tree 加的，寫了 update_interval，四層都是 0.0625 度一格 | 42.3 和 -10.3 度，讀到 42.25、-10.313 | 相同 | ✅ ✅ |
| 每一次開機都順利 | 4 次都到了 Ready，沒有服務失敗 | 相同 | ✅ ✅ |

- **怎樣算「不見」：** ROADMAP 只寫了看 `8-004d`。這裡多要求 bus 8 還在、指令有做完，不然斷線看起來也像不見。
- **0.0625 度的標準是量了才改的。** 原本定的是「換成 12 bit 的型號就會變成 0.0625 度一格」，[第一次](https://github.com/poyilee1030/learn-openbmc/actions/runs/51535089947)三列都紅，讀到的還是 42 和 −10.5。原因在 kernel 的驅動，不在 device tree，見下一節。改成兩件事：只換型號還是 0.5 度，寫過 `update_interval` 之後是 0.0625 度。
- **「還是 0.5 度一格」的兩列，** kernel 換成修好的版本就會紅，那時要改文件。

### 型號是 12 bit，讀到的卻是 9 bit

`evb-tmp105` 開機之後，和寫了 `update_interval` 之後（[執行頁面](https://github.com/poyilee1030/learn-openbmc/actions/runs/51537556213)，兩種 QEMU 相同）：

| 做了什麼 | `update_interval` | 晶片的設定暫存器 | 42.3 度，每一層讀到 |
| --- | --- | --- | --- |
| 剛開機 | 220 | `0x00`，9 bit | 42 |
| 寫 55 | 55 | `0x20`，10 bit | 42.25 |
| 寫 110 | 110 | `0x40`，11 bit | 42.25 |
| 寫 220 | 220 | `0x60`，12 bit | 42.25，−10.3 度是 −10.3125 |
| 寫 28 | 28 | `0x00`，9 bit | 42 |

原因是 `drivers/hwmon/lm75.c` 的 `lm75_write_config()`：呼叫 `regmap_update_bits()` 時，要設成 1 的 bit 沒有放進 mask，所以被略過，也沒有錯誤。寫 `update_interval` 時，mask 剛好就是那兩個 bit。上游在 2026-05-07 的 `05aaac8746c5` 修好了；6.18.71 和 OpenBMC 的 `dev-6.18`（到 2026-12-15）都還是舊的。

設定留多久，看裝置是誰加的：

| 之後做了什麼 | device tree 加的 | dbus-sensors 加的 |
| --- | --- | --- |
| 重新啟動 `hwmontempsensor` | 還是 `0x60` | 變回 `0x00` |
| 解除綁定再綁定 | 變回 `0x00` | 變回 `0x00` |

### 兩份清單各有、沒有時

| device tree | entity-manager | `8-004d` | 誰加的 | Redfish |
| --- | --- | --- | --- | --- |
| 有寫 | 認得 | `lm75` | device tree | 看得到 |
| 有寫 | 不認得 | `lm75` | device tree | 404 |
| 沒寫 | 認得 | `tmp75` | dbus-sensors，照 JSON 的 `Type` | 看得到 |
| 沒寫 | 不認得 | 沒有 | — | 404 |

### 其他行為

| 做了什麼 | 結果 |
| --- | --- |
| 對 device tree 加的裝置寫 `delete_device` | `No such file or directory`，裝置還在 |
| 裝置已經在，再寫 `new_device` | `Device or resource busy` |
| `new_device` 寫 `national,lm75` | 可以，驅動照樣綁定 |
| `new_device` 寫 `TMP75`（大寫），或寫沒有晶片的 `0x4e` | 裝置建好了，沒有驅動，也沒有錯誤訊息 |
| device tree 寫了一顆不存在的 `adt7490`（bus 7 的 `0x2e`，上游就這樣寫） | 裝置在，沒有驅動，dmesg 一行都沒有 |
| dbus-sensors 正在用的時候，拿掉它加的裝置 | D-Bus 變成 `nan`，Redfish 是 `null`。它不會自己加回來，要重新啟動服務 |
| 換成手動加的 `lm75`，再重新啟動服務 | 它拿掉重加，型號變回 `tmp75` |
| 執行中 `mv` 走 `/usr/share/entity-manager` 裡的 JSON | `Invalid argument`，沒有移走。驗收用 `-e none` 代替 |

### 開機時間

同一台機器，三個 image 各開三次，`tools/boot-timeline` 量的，單位是秒（[執行頁面](https://github.com/poyilee1030/learn-openbmc/actions/runs/51535093394)）：

| 從通電到 | 官方 QEMU，EPYC 7763：`learn` | `no-lm75` | `tmp105` | Ubuntu QEMU，Xeon 8370C：`learn` | `no-lm75` | `tmp105` |
| --- | --- | --- | --- | --- | --- | --- |
| kernel 開始 | 4.41 到 4.43 | 4.37 到 4.43 | 4.38 到 4.41 | 4.19 到 4.38 | 4.24 到 4.35 | 4.24 到 4.38 |
| initramfs 開始 | 12.40 到 12.89 | 12.28 到 12.38 | 12.30 到 12.40 | 11.70 到 12.16 | 11.70 到 11.93 | 11.74 到 11.94 |
| systemd 開始 | 17.24 到 17.80 | 17.00 到 17.11 | 17.11 到 17.16 | 17.28 到 17.75 | 17.26 到 17.45 | 17.39 到 17.59 |
| `Ready` | 82.18 到 91.97 | 83.29 到 92.59 | 82.81 到 91.10 | 89.39 到 116.40 | 89.68 到 91.94 | 88.75 到 90.69 |

到 systemd 為止最多差 0.80 秒，在 Step 12 定的 1 秒裡。116.40 秒的那一次是沒有改過的 image，第一次開機本來就會這樣忽快忽慢。

### 還沒量

- 在自己的筆電上編和驗收。
- 真的晶片。12 bit 量一次要 220 毫秒，QEMU 是馬上就好。
- 真的板子上改 device tree。這裡的兩個 patch 都是故意寫錯，只有練習用。
- 把 `05aaac8746c5` 放進 kernel 之後，不寫 `update_interval` 是不是就對了。

### 踩到的坑

| 原本以為 | 實際上 |
| --- | --- |
| 換成 12 bit 的型號，讀數就會變細 | 驅動認得型號，卻沒有把設定寫進晶片。`update_interval` 說 220，那是驅動自己記的，要直接讀暫存器才知道 |
| `8-004d` 在，就是 device tree 有寫 | 也可能是 dbus-sensors 加的。看有沒有 `of_node` |
| 只改 device tree，kernel 的程式應該完全相同 | 差了 71 個 byte，全部是時間和 build ID |
| `delete_device` 失敗就是拿不掉 | 斷線也是失敗。要由 BMC 自己說「不收」，才算試過 |

## Step 14：I2C 溫度感測器驅動

### 環境

| 項目 | 值 |
| --- | --- |
| 日期 | 2026-12-24 |
| 機器 | GitHub Actions `ubuntu-24.04` runner，4 核心、16 GB 記憶體 |
| openbmc | `851a1c4d56`，和 Step 6 到 13 相同。kernel 是 6.18.68（`5127917e`） |
| machine | `evb-ast2600`，和 Step 8 相同 |
| `evb-learn` | 用內建的 `lm75`，SHA-256 `a525ae4ae41152ae8ff0e9f8236aba7ba99a7590fc61359506e6a99f3071f54b`。和 Step 13 的不同：kernel 打開了 module，根目錄多了驅動 |
| `evb-learn-lm75` | 只差 device tree 的型號，SHA-256 `d1ce6e9fcbd5abf27190719dafac93f20678b05f25747b23f49dfbc104bec257` |

兩個 image 是[同一次執行](https://github.com/poyilee1030/learn-openbmc/actions/runs/51603935178)編的，用同一把私鑰簽，留到 2027-03-24。

### 編譯時間

Xeon Platinum 8573C。這個分支原本什麼快取都沒有，前面幾次沒編完，先存了一部分；nodejs 和 rust 這些工具是拿 Step 6 編好的：

| image | 花多久 | 多用多少硬碟 |
| --- | --- | --- |
| `evb-learn` | 44 分鐘，3404 個 task 裡有 3175 個來自快取 | 6 GB |
| `evb-learn-lm75`，接著編 | 26 分鐘 | 17 GB |

- **什麼快取都沒有時編不完：** 從零開始要跑 6,569 個 task，170 分鐘的時限不夠，兩次都停在一半。時限改成 250 分鐘，停下來時會先存好，再跑一次接著編。
- **`fitImage`：** 5,696,652 byte，kernel 那一區有 9 MB。唯讀的根目錄 27,758,592 byte。驅動本身 7,372 byte。

### 驗收

`scripts/accept-step14.sh` 在兩種 QEMU 上[各跑一次](https://github.com/poyilee1030/learn-openbmc/actions/runs/51616513561)，每次開機三次，約八分鐘。「官方」是 Jenkins 的 11.0.2，`Ubuntu` 是 8.2.2：

| 檢查 | 官方 QEMU | Ubuntu 的 QEMU | 符合 |
| --- | --- | --- | --- |
| checkpatch.pl 沒有 error | learn-lm75.c：total: 0 errors, 0 warnings, 185 lines checked；convert.h：total: 0 errors, 0 warnings, 48 lines checked | 相同 | ✅ ✅ |
| 對照組用的是內建的驅動 | lm75 national,lm75 | 相同 | ✅ ✅ |
| 內建的，十個溫度都往下捨去到 0.5 度 | -128 -55 -10.5 -0.5 0 0 25 42 85.5 127.5 | 相同 | ✅ ✅ |
| 開機就用自己的驅動，沒有人動手 | learn-lm75 poyilee1030,learn-lm75 | 相同 | ✅ ✅ |
| 十個溫度，和內建的相同 | 10 個相同 | 相同 | ✅ ✅ |
| 寫上下限，和內建的相同 | 寫 80250 -10250 200000 -200000，兩個檔案都讀回 80500 -10500 125000 -55000 | 相同 | ✅ ✅ |
| 卸載之後，裝置還在，讀不到溫度 | 驅動是 none | 相同 | ✅ ✅ |
| 再載入就回來了 | 驅動是 learn-lm75 | 相同 | ✅ ✅ |
| Step 8 的驗收，一個字不改 | 10 項符合，0 項不符合 | 相同 | ✅ ✅ |
| 每一次開機都順利 | 都到了 Ready，沒有服務失敗 | 相同 | ✅ ✅ |

十個溫度，兩種 QEMU 讀到的完全相同：

| 設成 | 內建的 lm75 | 自己的 | 相同 |
| --- | --- | --- | --- |
| -128 | -128 | -128 | ✅ |
| -55 | -55 | -55 | ✅ |
| -10.3 | -10.5 | -10.5 | ✅ |
| -0.1 | -0.5 | -0.5 | ✅ |
| 0 | 0 | 0 | ✅ |
| 0.4 | 0 | 0 | ✅ |
| 25 | 25 | 25 | ✅ |
| 42.3 | 42 | 42 | ✅ |
| 85.7 | 85.5 | 85.5 | ✅ |
| 127.9 | 127.5 | 127.5 | ✅ |

- **比到多細：** ROADMAP 只說「相同」。這裡要求兩邊印出來的數字一字不差，而且都是往下捨去到 0.5 度的那一格，兩邊錯得一樣不算。
- **為什麼沒有碰到 `05aaac8746c5` 那個 bug：** 它只影響 12 bit 的型號。這裡兩邊都是 9 bit，不需要先寫 `update_interval`。
- **換算另外在電腦上比過：** 暫存器的 65,536 種值、-130 到 130 度的每一個千分之一度，都和從 `lm75.c` 抄來的算法相同。
- **`checkpatch.pl`：** 用 kernel 6.18.68 的，也沒有 warning。加上 `--strict` 會說中文註解那幾行超過 100 欄，因為它算的是 byte。

### 打開 module 之後，其他東西有沒有變

新的 `evb-learn` 再跑一次 Step 8 到 12 的驗收，[全部通過](https://github.com/poyilee1030/learn-openbmc/actions/runs/51616520058)。Romulus 的 image 和 Step 11 的[每個 byte 都相同](https://github.com/poyilee1030/learn-openbmc/actions/runs/51603941255)（SHA-256 開頭都是 `200bef8b`），因為設定只給 `evb-ast2600`。

**開機慢了一點。** 和 Step 13 的 `evb-learn` 比，每個 image 在兩種 QEMU 各開八次（[執行頁面](https://github.com/poyilee1030/learn-openbmc/actions/runs/51623773785)，EPYC 9V74 和 Xeon 6975P-C），從通電起算的秒數，中位數和範圍：

| 從通電到 | 官方：Step 13 | `evb-learn` | `evb-learn-lm75` | Ubuntu：Step 13 | `evb-learn` | `evb-learn-lm75` |
| --- | --- | --- | --- | --- | --- | --- |
| kernel 開始 | 3.9 | 3.9 | 3.9 | 3.8 | 3.8 | 3.8 |
| systemd 開始 | 13.3（13.3 到 13.4） | 13.5（13.4 到 13.8） | 13.6（13.5 到 14.4） | 13.1（13.0 到 13.2） | 13.4（13.2 到 13.6） | 13.4（13.2 到 13.5） |
| 登入提示 | 58.0（55.2 到 60.5） | 59.8（56.8 到 66.5） | 63.2（57.9 到 69.5） | 59.3（56.2 到 60.6） | 61.1（58.6 到 64.5） | 62.2（61.0 到 63.5） |
| `Ready` | 69.3（60.8 到 71.2） | 70.5（65.0 到 73.8） | 75.5（65.3 到 78.6） | 69.3（66.8 到 82.6） | 75.6（69.7 到 82.7） | 77.1（72.4 到 85.3） |

- **打開 module、裝了驅動，但沒有用到：** 登入提示晚 1.8 秒，`Ready` 晚 1.2 和 6.3 秒。
- **真的用自己的驅動：** 登入提示晚 5.2 和 2.9 秒，超過 Step 1 定的 2.5 秒容差。`Ready` 晚 6.2 和 7.8 秒，在 15 秒的容差裡。
- **原因沒有查。** 到 systemd 為止只差 0.3 秒，所以是之後的事。這段時間多了 udev 為每個 I2C 裝置跑一次 `modprobe`，QEMU 又特別慢，但沒有分開量過。

### 其他行為

| 做了什麼 | 結果 |
| --- | --- |
| 看驅動什麼時候載入 | 開機後第 24 到 28 秒，讀溫度的 `hwmontempsensor` 第 37 到 50 秒才啟動。16 次開機都是驅動先到，早 13 到 25 秒。沒有人保證這個順序，反過來的話，要重新啟動那個服務才看得到感測器 |
| 刪掉 `80-learn-modprobe.rules` 再開機 | 裝置在，沒有驅動，Redfish 回 404。沒有服務失敗，也沒有錯誤訊息。之後手動 `modprobe`，Redfish 還是 404 |
| `rmmod` 之後看 Redfish | 感測器還在，`Reading` 是 `null`，D-Bus 是 `nan` |
| 再 `modprobe` | sysfs 馬上讀得到，Redfish 還是 `null`，要重新啟動 `hwmontempsensor` |
| 沒有驅動時把晶片設成休眠，再載入 | 設定暫存器從 `0x01` 變回 `0x00` |
| 那顆被叫醒的晶片，再卸載一次 | 還是醒著。內建的 `lm75` 卸載時會放回原本的設定，自己的沒有（讀原始碼，沒有實測） |
| 在沒有晶片的 `0x4e` 加一個裝置 | probe 失敗，dmesg 說 `error -ENXIO: the chip does not answer`，沒有 hwmon。內建的在 Step 13 是一行都沒有 |
| 對 `temp1_max` 寫 `abc` | `Invalid argument`，暫存器沒變 |
| 寫 `temp1_input` | `Permission denied`，root 也一樣 |
| device tree 寫 `poyilee1030,lm75` | 被內建的 `lm75` 拿走，溫度讀得到，沒有任何警告。手動載入自己的驅動也搶不回來 |
| 把編給 x86 的 `.ko` 放進 BMC | `Invalid module format`，dmesg 說 `Invalid architecture in ELF header: 62` |

### 還沒量

- 在自己的筆電上編和驗收。
- 真的 LM75。QEMU 的晶片不用時間量溫度，也不會偶爾沒有回應。
- 休眠時讀到的是不是舊的溫度。QEMU 收下休眠的設定，讀數卻不受影響，所以只確認過 probe 會把它清掉。
- 晶片的警告腳位。上下限寫得進去、讀得回來，腳位有沒有動沒有看。
- 12 bit 的型號。這支驅動不支援。

### 踩到的坑

| 原本以為 | 實際上 |
| --- | --- |
| 把 `.ko` 裝進 image 就會自動載入 | OpenBMC 的 kernel 關掉了 module，systemd 也沒有 `kmod`。兩個都要補 |
| 廠商寫自己的，型號就可以叫 `lm75` | I2C 配對時也會只比逗號後面，內建的驅動先拿走了，沒有錯誤訊息 |
| 載入了驅動，感測器就會出現 | 讀溫度的服務只在啟動時找一次。晚到的驅動，要重新啟動它 |
| 「kernel 拒絕這個 `.ko`」就是版本不合 | 也可能是 CPU 不對。`insmod` 兩種都說同一句，`dmesg` 才分得出來 |

## Step 15：移植一個新 machine

### 環境

| 項目 | 值 |
| --- | --- |
| 日期 | 2026-12-25 |
| 機器 | GitHub Actions `ubuntu-24.04` runner，4 核心、16 GB 記憶體 |
| openbmc | `851a1c4d56`，和 Step 6 到 14 相同。kernel 是 6.18.68（`5127917e`） |
| machine | `learn-board`，在 QEMU 的 `ast2600-evb` 上跑 |
| `learn-board` | SHA-256 `60aa2df63dcb9f8ead6bdb42bc252c20c38f061717822f2bb92b6a1173be6f95` |
| 對照用的三個 | `learn-board-lm75`、`learn-board-no-lm75`、`learn-board-tmp105`，只差 device tree 的感測器那一段，給 Step 13 和 14 的驗收用 |

四個 image 是[同一次執行](https://github.com/poyilee1030/learn-openbmc/actions/runs/51649091749)編的，用同一把私鑰簽，留到 2027-03-25。

`learn-board` 前後編了三次（兩次用 `build-image.sh`，一次照 README 手動編），每次產生的私鑰都不同，SHA-256 都相同。簽章不在這個檔案裡，只在更新用的 `.tar` 裡。所以自己從這個版本編出來的，可以拿 SHA-256 來比對。

### 編譯時間

AMD EPYC 9V74 80-Core Processor，依序編：

| image | 花多久 | 沿用快取的 task | 多用多少硬碟 |
| --- | --- | --- | --- |
| `learn-board` | 14 分鐘 | 3,351 / 3,404 | 5 GB |
| `learn-board-lm75` | 26 分鐘 | 559 / 604 | 17 GB |
| `learn-board-no-lm75` | 17 分鐘 | 555 / 600 | 10 GB |
| `learn-board-tmp105` | 16 分鐘 | 555 / 600 | 10 GB |

[更早的一次](https://github.com/poyilee1030/learn-openbmc/actions/runs/51631920087)只有 Step 6 和 14 留下的一部分快取，`learn-board` 花了 42 分鐘。從乾淨的 clone 照 README 編，在另一台機器上、沿用這一次的快取，11 分鐘。編出來的那一個，[這塊板子自己的 9 項](https://github.com/poyilee1030/learn-openbmc/actions/runs/51664316612)也都符合。

### 這塊板子自己的檢查

`scripts/accept-step15.sh -s 15`，[兩種 QEMU 各跑一次](https://github.com/poyilee1030/learn-openbmc/actions/runs/51660531426)，約三分鐘：

| 檢查 | 官方 QEMU | Ubuntu 的 QEMU | 符合 |
| --- | --- | --- | --- |
| 說自己是誰 | OPENBMC_TARGET_MACHINE 和主機名稱：learn-board learn-board | 相同 | ✅ ✅ |
| 自己的 device tree | Learn Board BMC poyilee1030,learn-board aspeed,ast2600 | 相同 | ✅ ✅ |
| 只有板子上有的 | 網路和 I2C：eth0 lo i2c-7 i2c-8 | 相同 | ✅ ✅ |
| 開機計數器 | Count 是 1 | 相同 | ✅ ✅ |
| 自己的驅動，溫度走到 Redfish | 管那顆晶片的，和載入了幾支：learn-lm75 1 | 相同 | ✅ ✅ |
| 驅動比服務早 | 驅動第 29.4 秒載入，服務第 47.0 秒啟動 | 驅動第 31.5 秒載入，服務第 53.0 秒啟動 | ✅ ✅ |
| 重新啟動服務，驅動就回來 | rmmod 之後重新啟動，管那顆晶片的，和載入了幾支：learn-lm75 1 | 相同 | ✅ ✅ |
| 主機開機失敗，程式沒有當掉 | 關電的服務跑過了，管主機狀態的重新啟動過 0 次 | 相同 | ✅ ✅ |
| 這次開機順利 | 到了 Ready，沒有服務失敗 | 相同 | ✅ ✅ |

### 前面每一步的驗收

同一次執行，分成六份同時跑。每一格是那一步的驗收表，符合的項數：

| Step | 看什麼 | 官方 QEMU | Ubuntu 的 QEMU |
| --- | --- | --- | --- |
| 1 | 開機五次，再開一個弄壞的 | 8 項 ✅ | 8 項 ✅ |
| 7 | 計數器，重開機兩次、`kill -9`、在寫入途中斷電，再加 Step 3 和 4 的 | 9 項 ✅ | 9 項 ✅ |
| 8 | 溫度從 QEMU 走到 Redfish | 10 項 ✅ | 10 項 ✅ |
| 9 | 超過門檻時發出警告 | 9 項 ✅ | 9 項 ✅ |
| 10 | EEPROM 的內容決定要不要用這份設定 | 11 項 ✅ | 11 項 ✅ |
| 11 | Redfish 上的開機次數 | 6 項 ✅ | 6 項 ✅ |
| 12 | 開機時間軸 | 7 項 ✅ | 7 項 ✅ |
| 13 | device tree 加減感測器，三個 image | 15 項 ✅ | 15 項 ✅ |
| 14 | 自己的驅動和內建的比 | 20 項 ✅ | 20 項 ✅ |

- **「前面所有 step」不包括三個：** Step 2 和 5 只用到電腦，Step 6 是拿自己編的 Romulus 和官方的比，都和 machine 無關。
- **Step 7 少比三項：** 多了哪些檔案、image 大多少、開機晚多少，都要有一個「沒有計數器的 image」才能比，這塊板子一定有計數器。換成看每次都開得起來。
- **Step 13 和 14 用的是另外三個 image，** 和原本一樣，一個 device tree 一個。

### 開機時間

這塊板子的第一份基線，是 Step 1 的驗收量的，乾淨的 flash 各開五次，從啟動 QEMU 算起的秒數：

| QEMU | CPU | 登入提示 | `Ready` |
| --- | --- | --- | --- |
| 官方 11.0.2 | AMD EPYC 9V45 96-Core Processor | 44.8 到 49.3 | 50.6 到 52.6 |
| Ubuntu 8.2.2 | AMD EPYC 7763 64-Core Processor | 71.1 到 75.2 | 81.6 到 97.1 |

容差沿用 Step 1：和同一顆 CPU、同一種 QEMU 的中位數比，登入提示 2.5 秒，`Ready` 15 秒。比之前的 `evb-learn-lm75` 有沒有變快，沒有放在同一台機器上比過。

### 驗收腳本改了什麼

原本寫死 Romulus，換一塊板子就不對的地方。改過之後在 Romulus 上也重跑了 Step 1、3、4、7、10、14 的驗收，全部通過：

| 哪一支 | 原本 | 現在 | 為什麼 |
| --- | --- | --- | --- |
| Step 1、3、4 | QEMU 一定開 `romulus-bmc` | 看環境變數 `BMC_MACHINE`，沒有就是 Romulus | 換一塊板子 |
| Step 1 | 清掉 1 MiB 處的 64 KiB，把 kernel 弄壞 | 清 2 MiB 處的 | AST2600 的 kernel 從 1 MiB 開始，那裡是檔頭，U-Boot 說的原因就不同 |
| Step 3 | 剛到 `Ready` 就要問得到 | 最多等 60 秒，等了多久寫在表裡。兩邊說的不同不等，馬上算錯 | 機殼要等 entity-manager 認出板子才有 |
| Step 4 | 機殼叫 `chassis`，韌體問 `Software.BMC.Updater` | 都從 Redfish 和 bmcweb 問的對象查出來 | 這塊板子是 `QEMU_Board` 和 `Software.Manager` |
| Step 7 | 一定要兩個 image | `-M` 換板子時只要一個 | 沒有「沒有計數器的」可以比 |

### 開機為什麼變慢

Step 14 量到登入提示晚了 3 到 5 秒，猜是 udev 為每個 I2C 裝置跑一次 `modprobe`。拿 Step 13、14 編好的 image，只改根目錄裡的檔案，再開機比。

[第一次](https://github.com/poyilee1030/learn-openbmc/actions/runs/51634665200)：四個 image 各開 12 次，QEMU 8.2.2，Xeon 6975P-C。秒數是 BMC 的時鐘，中位數和範圍：

| 什麼時候 | Step 13 的 `evb-learn` | 打開 module | 同左，拿掉 `modprobe` 和 udev 規則 | 真的用自己的驅動 |
| --- | --- | --- | --- | --- |
| `sysinit.target` | 18.3（17.8 到 18.8） | 19.8（19.5 到 20.8） | 19.4（19.1 到 20.1） | 20.0（19.5 到 20.6） |
| `basic.target` | 24.2（23.5 到 25.2） | 26.3（25.5 到 26.9） | 25.6（25.3 到 26.6） | 27.8（25.1 到 29.2） |
| 登入提示的服務啟動 | 33.4（32.0 到 34.9） | 35.1（34.3 到 36.6） | 34.7（33.7 到 36.7） | 37.2（35.5 到 38.4） |

[第二次](https://github.com/poyilee1030/learn-openbmc/actions/runs/51630315270)：兩種 QEMU 各開 10 次，從通電算起的秒數，中位數。「服務自己載入」是拿掉 udev 規則，改成 `ExecStartPre=modprobe`：

| | 官方：Step 13 | 自己的驅動，udev 載入 | 服務自己載入 | Ubuntu：Step 13 | udev 載入 | 服務自己載入 |
| --- | --- | --- | --- | --- | --- | --- |
| 登入提示 | 70.5 | 74.0 | 72.4 | 65.9 | 70.7 | 68.7 |
| `Ready` | 92.4 | 94.2 | 97.2 | 80.0 | 93.0 | 94.0 |

- **打開 module：多 1.7 秒，** 分散在整段開機，不集中在哪一支服務。整套 `modprobe` 都拿掉只快 0.4 秒，所以不是它跑很多次。數過，為 I2C 裝置跑的只有 6 次。
- **載入自己的驅動：再多 2.1 秒，** 從載入的那幾秒開始。讓服務自己載入，登入提示就快 1.6 和 2.0 秒，因為載入移到登入提示之後了。
- **沒有改：** `Ready` 沒有變快，留著 udev 規則，別的裝置也用得到。
- **還沒確定的：** 為什麼載入一個 7 KB 的檔案要兩秒。可能是 QEMU 要重新翻譯 kernel 的程式，這是推測，真的板子要重量。

### 主機開機失敗，程式當掉

`evb-learn-lm75` 上，`obmcutil poweron` 之後六秒，`phosphor-host-state-manager` 記了 `NoSuchUnit: Unit phosphor-wait-power-off@0.service not found`，接著 `terminate called`、`code=dumped, status=6/ABRT`，十秒後重新啟動完。那十秒 Redfish 的 `Systems/system` 回 500。

| | `evb-learn-lm75` | 加上那支服務 |
| --- | --- | --- |
| Step 3 的驗收 | 「開機過程」1 次問不到 | 全部符合，0 次問不到 |
| `NRestarts` | 1 | 0 |
| 停下來之後 | 機殼卡在 `TransitioningToOn` | 機殼是 `Off` |

`Romulus` 沒有這個問題，它裝的 `phosphor-skeleton-control-power` 裡有這支服務。

### 還沒量

- 在自己的筆電上編和驗收。
- 真的板子。`docs/porting.md` 是讀原始碼整理的。
- 完全沒有快取時，從乾淨的 clone 編要多久。這裡沿用了編好的 sstate。
- 主機的電源。沒有接，`obmcutil poweron` 一定失敗。

### 踩到的坑

| 原本以為 | 實際上 |
| --- | --- |
| 編得過、到得了 `Ready`，板子就算好了 | 少一支服務，要到主機開機失敗時才會當掉。是 Step 3 的驗收抓到的 |
| `systemctl --failed` 是空的，就沒有服務出事 | 當掉又自己好的不會在裡面，要看 `NRestarts` |
| 開機變慢是 udev 一直跑 `modprobe` | 大半不是。`modprobe` 全部拿掉只快 0.4 秒，載入驅動本身要 2.1 秒，打開 module 之後 kernel 整體又慢了 1.3 秒 |
| `. oe-init-build-env build/learn-board` 會自己建目錄 | 上一層的 `build/` 要先在。自己的電腦上早就有了，全新的 clone 才會停下來 |
| Step 14 編完時，快取有存好 | 沒有。bitbake 的 hash server 還沒關，打包到一半檔案不見，整份都沒存到，執行頁面還是綠的。現在會先等它關 |
| `devtool modify` 拿到的原始碼，就是這塊板子編的那一份 | patch 寫了 `:learn-board`，它就另開一個分支放，拿到的是沒有套的那一份，自己的 device tree 不在裡面。加 `-O` 才會全部套好 |
| 把 `meta-learn-openbmc` 做成連結，`. setup` 就找得到 | `setup` 用 `find`，不跟著連結走。腳本改成直接呼叫 `oe-init-build-env` |

## Step 16：追一個 crash

### 環境

| 項目 | 值 |
| --- | --- |
| 日期 | 2026-12-25 |
| 機器 | GitHub Actions `ubuntu-24.04` runner，4 核心、16 GB 記憶體 |
| openbmc | `851a1c4d56`，和 Step 6 到 15 相同 |
| gdb | `gdb-multiarch` 15.1（Ubuntu 24.04 的） |
| 有 bug 的 | `learn-board-crash`，SHA-256 `4bb04ded91dc2eafac8d6495fb289acd507c33869ae9824ac7fc4b7a3b01d070` |
| 修好的 | `learn-board`，SHA-256 `dcc2a7f07f5173a86f8357f7f09ce24b9e5556c72c8767654381fdae7c18e717` |

兩個 image 和各自的除錯資訊是[同一次執行](https://github.com/poyilee1030/learn-openbmc/actions/runs/51689041467)編的，留到 2027-03-24 。計數器多了「過一陣子再存」，所以 `learn-board` 和 Step 15 的不同。

### 編譯時間

AMD EPYC 9V74 80-Core Processor，依序編：

| image | 花多久 | 沿用快取的 task | 多用多少硬碟 | 除錯資訊 |
| --- | --- | --- | --- | --- |
| `learn-board` | 6 分鐘 | 3,377 / 3,404 | 8 GB | 431 MB |
| `learn-board-crash` | 4 分鐘 | 563 / 580 | 3 GB | 430 MB |

這是最後一次編的，沿用前面留下的快取。[第一次](https://github.com/poyilee1030/learn-openbmc/actions/runs/51668821886)是 57 分鐘（沿用 3,004 / 3,404 項）和 4 分鐘。之後計數器的事件迴圈改過，所以重編，見下面「踩到的坑」。

`-g` 不影響 image 的內容，只是多留一份檔案。解開約 1.7 GB，十幾秒。

### 驗收

`scripts/accept-step16.sh`，[兩種 QEMU 各跑一次](https://github.com/poyilee1030/learn-openbmc/actions/runs/51690568025)，約七分鐘：

| 檢查 | 官方 QEMU | Ubuntu 的 QEMU | 符合 |
| --- | --- | --- | --- |
| 等著再存的時候呼叫 Reset | code=dumped, status=6/ABRT | 相同 | ✅ ✅ |
| 當掉之後，從外面看 | 服務是 active，Count 是 0，失敗的服務：沒有 | 相同 | ✅ ✅ |
| gdb 指到的檔案和行號 | src/counter.cpp:24 ← src/counter.cpp:38 ← src/counter.cpp:24 ← src/event_loop.hpp:30 ← src/main.cpp:117；出錯的 callback 在第 24 行 | 相同 | ✅ ✅ |
| core 檔案去了哪裡 | 原來的位置：空的；在 obmcdump_1_1798157201.tar.xz 裡 | 原來的位置：空的；在 obmcdump_1_1798157180.tar.xz 裡 | ✅ ✅ |
| 連續結束兩次之後 | 2 failed start-limit-hit 1 0 active（第幾次之後不再啟動、狀態、原因；直接 start 的結束碼；reset-failed 之後 start 的結束碼、狀態） | 相同 | ✅ ✅ |
| 別人的程式當掉 | SIGABRT，碰到 noexcept 才結束；stack 的殘留裡，丟例外的是 host_state_manager.cpp:161，NoSuchUnit: Unit phosphor-wait-power-off@0.service not found. | 相同 | ✅ ✅ |
| 有 bug 的 image | 到了 Ready，也關得掉 | 相同 | ✅ ✅ |
| 修好的，同樣的步驟 | 三十秒後是同一個 process，Count 是 0，次數檔是 0 | 相同 | ✅ ✅ |
| 再試一次也存不進去，之後又可以了 | 自己補存，次數檔是 1 | 相同 | ✅ ✅ |
| 修好的，這次開機 | 當掉過幾次、有幾個服務失敗：0 0 | 相同 | ✅ ✅ |
| 沒有 bug 的 image | 到了 Ready，也關得掉 | 相同 | ✅ ✅ |

- **「指到正確的檔案和行號」怎麼算：** ROADMAP 沒有寫是哪一行，是這一步定的：gdb 的 backtrace 裡，一定要有寫錯的那一行，也就是 `src/counter.cpp` 的 `[this] { run(); }`。原本還要求最上面那一層是用到壞掉的記憶體的那一行，實測之後拿掉，因為每次停的地方不同，見下面的表。行號從套了 patch 的原始碼找，不是寫死的。
- **「別人的程式當掉」：** `phosphor-host-state-manager` 的例外碰到 sdbusplus 的 `noexcept` 才結束，丟出來的那幾層已經收掉，backtrace 裡沒有。從 stack 的殘留找得到 `host_state_manager.cpp:161` 的 `throw;`，在三台機器上看的都一樣。這是線索，不是保證，所以也要和 log 對。
- **新測試：** `CounterTest.ResetWhileWaitingToRetry`。套上 patch 時結束碼 139（SIGSEGV），開 ASan 是 heap-use-after-free；修好之後全過。`tests/test_accept_step05.py` 每次都會把 bug 放回去確認它會紅。

### 當掉之後的時間

在 BMC 上一直看那兩個目錄，看了三次（QEMU 8.2.2，BMC 的時鐘）：

| 什麼時候 | 秒 |
| --- | --- |
| 當掉到 core 寫好，`systemd-coredump` 在壓縮 | 約 7 到 9 |
| core 在原來的目錄待多久 | 2 到 3 |
| 不見之後，到 dump 收好 | 約 15 |

所以從當掉算起，約半分鐘才拿得到。dump 約 76 KB，裡面的 core 約 62 KB，解開是 778 KB。

### 同一個 bug，停在哪裡

在兩種 QEMU 上[各重複十次](https://github.com/poyilee1030/learn-openbmc/actions/runs/51679326546)一樣的步驟。用的是第一次編的 image，`counter.cpp` 和 patch 之後都沒有改，但後來的事件迴圈不同，次數的比例可能也不同。有三次拿不到新的 core：當得比較晚，下一輪已經開始了。其他 17 次：

| 自己的程式裡，停在哪一行 | 怎麼結束的 | 幾次 |
| --- | --- | --- |
| `state_file.cpp:161` | SIGABRT，`bad_alloc`，要配置十幾億個 byte | 9 |
| `counter.cpp:24` | SIGSEGV，跳到不是程式的位址 | 3 |
| `counter.cpp:24` | SIGABRT，`bad_function_call` | 2 |
| `state_file.cpp:114` | SIGSEGV，檔名的位址是亂的 | 2 |
| `state.cpp:29` | SIGSEGV，字串的長度是亂的 | 1 |

17 次的 backtrace 裡都有 `counter.cpp:24` 的 callback。

### 同一個 bug，三種寫法

都是「callback 抓 `this`」，只差物件怎麼建。x86 電腦上，`-O2`：

| 寫法 | 新測試，不開 ASan | 新測試，開 ASan |
| --- | --- | --- |
| `make_unique` 加 `[this]`（patch 用的） | 當掉 | heap-use-after-free |
| `make_shared` 加 `[this]` | **通過** | heap-use-after-free |
| `[self = shared_from_this()]` | 通過，物件真的還在 | 通過。但計數器先消失的話照樣當掉，另一條測試 `CounterThatIsGoneIsNotSaved` 抓得到 |

第二種沒有當掉，是因為 glibc 寫壞的是 `shared_ptr` 自己放在前面的欄位，不是 `Counter&`。

### 前面的步驟

計數器改了，所以用這一次的 `learn-board` 把前面的驗收[再跑一次](https://github.com/poyilee1030/learn-openbmc/actions/runs/51690572030)：

| Step | 看什麼 | 官方 QEMU | Ubuntu 的 QEMU |
| --- | --- | --- | --- |
| 1 | 開機五次，再開一個弄壞的 | 8 項 ✅ | 8 項 ✅ |
| 7 | 計數器，重開機兩次、`kill -9`、在寫入途中斷電，再加 Step 3 和 4 的 | 9 項 ✅ | 9 項 ✅ |
| 8 | 溫度從 QEMU 走到 Redfish | 10 項 ✅ | 10 項 ✅ |
| 9 | 超過門檻時發出警告 | 9 項 ✅ | 9 項 ✅ |
| 10 | EEPROM 的內容決定要不要用這份設定 | 11 項 ✅ | 11 項 ✅ |
| 11 | Redfish 上的開機次數 | 6 項 ✅ | 6 項 ✅ |
| 12 | 開機時間軸 | 7 項 ✅ | 7 項 ✅ |
| 15 | 這塊板子自己的 | 9 項 ✅ | 9 項 ✅ |

Step 13 和 14 用的是另外三個 image，和計數器無關，沒有重編。

### 還沒量

- 在自己的筆電上編和驗收。
- 真的板子。
- core 太大、放不進 200 KB 的 dump 時會怎樣。原始碼說會留在原來的目錄。
- 換了計數器之後，Romulus 的 image 沒有重編，也沒有重新驗收。
- 用 OpenBMC 的 SDK 裡的 gdb。這裡用 Ubuntu 的 `gdb-multiarch`。

### 踩到的坑

| 原本以為 | 實際上 |
| --- | --- |
| core 十幾秒後被 systemd 清掉了（Step 9 的紀錄） | 是 `dreport` 收進 dump 之後刪的，檔案還在，換了地方 |
| 用測試跑過、沒有當掉，就沒有 use-after-free | `make_shared` 的寫法會過，開 ASan 才紅 |
| gdb 有檔名和行號，就是對的 | 除錯資訊不是同一次編的，也會印出行號，只是錯的。所以工具先比 build ID |
| 測試結束時會自己清掉暫存目錄 | 當掉的話來不及，所以 `accept-step05.sh` 把它放在自己的暫存目錄裡一起清 |
| core 裡一定有 build ID | AST2600 的 kernel 設定把 `CONFIG_CORE_DUMP_DEFAULT_ELF_HEADERS` 關掉了，沒有。改成比 BMC 上的執行檔 |
| use-after-free 會停在用到它的那一行 | 十七次停在五個地方，兩種 signal。每次都有的是呼叫它的那個 callback，所以驗收看的是那一行 |
| 例外沒有人接，gdb 會指到 `throw` 的那一行 | 中間有 `noexcept` 而且要收掉區域變數的話，丟的那幾層已經不在了。`phosphor-host-state-manager` 就是這樣，要從 stack 的殘留找 |
| 拿一般的 `gdb` 開 ARM 的 core，它會說看不懂 | Ubuntu 的 15.1 自己先當掉 |
| 當掉就會有 core | 48 次裡有 4 次沒有：`Cannot store coredump: No space left on device`。壞掉的長度讓程式先配置很多記憶體，core 又是先不壓縮寫進 flash，那裡只有 22 MB。驗收碰到就再試一次，最多三次 |
| 測試裡的假 timer 可以在 callback 裡再約一次，真的也可以 | `sdbusplus::Timer` 執行完 callback 會把自己停掉，在裡面約的那一次就不見了，沒有錯誤。計數器原本因此只會再試一次，是第二次程式碼審查找到的。改用每隔一段時間的 timer，到了先自己停掉；`event_loop_test.cpp` 用真的 timer 測，驗收時也讓再試的那一次失敗 |
| 把工作移到 callback 外面做，只是換個地方 | 沒有人接的例外就會傳到 `main()`，被那裡的 `catch` 接住，結束碼 1，沒有 core。[在 BMC 上試過](https://github.com/poyilee1030/learn-openbmc/actions/runs/51687933643)，所以又移回 callback 裡：在那裡丟出來的，會當場 SIGABRT |

## Step 17：自動化測試

### 環境

| 項目 | 值 |
| --- | --- |
| 日期 | 2026-12-25 |
| 機器 | GitHub Actions `ubuntu-24.04` runner，4 核心、16 GB 記憶體 |
| 每個 PR 的檢查 | `.github/workflows/verify-roadmap.yml`，七個 job 同時跑 |
| 開機用的 image | `learn-board`，[這一次執行](https://github.com/poyilee1030/learn-openbmc/actions/runs/51706636129)編的，SHA-256 `416f0986dd35950b3c790c6ef037d8722d2a599cf8eef68e2cdb544b1e59b84a`，留到 2027-03-25 |
| 開機用的 QEMU | Ubuntu 套件的 8.2.2 |
| 替 BMC 編程式的編譯器 | `g++-arm-linux-gnueabihf` 13.3.0 |
| 官方的 Docker 流程 | `openbmc-build-scripts` 的 `0fe3d07ff1`，Ubuntu 26.04、GCC 16.2、clang-format 23.1.9、meson 1.12.1 |

計數器的原始碼只改了排版和兩句註解，但規定改了就要重編 image，所以編了一次。雜湊和 Step 16 的那一份不同，差在哪裡沒有逐一比對；Step 16 的驗收用新的重跑過。

### 驗收

`scripts/accept-step17.sh 17 1e8a1d1`：

| 檢查 | 結果 | 符合 |
| --- | --- | --- |
| Broken on purpose, 1 of 2: read an ID that never changes | 紅了：boot | ✅ |
| Broken on purpose, 2 of 2: count starts instead of boots | 紅了：boot、service | ✅ |
| Fixed: everything should be green | 紅了：style | ✅ |
| Take the shellcheck fix from step-17 | 全綠，7 個 job | ✅ |
| 故意弄壞的 PR #17 | 推了 4 次，關掉了，沒有合併 | ✅ |
| 同一個 commit 連跑 | 10 次，全綠，每次 6 分 46 秒到 19 分 55 秒 | ✅ |

- **故意弄壞的 PR** 是 [#17](https://github.com/poyilee1030/learn-openbmc/pull/17)，已經關掉，沒有合併。
- **「連跑十次」怎麼算：** ROADMAP 沒有寫清楚，是這一步定的。在同一個 commit 上手動觸發十次完整的檢查，每一次七個 job 都要綠，按過重跑的不算，中間紅過也要算進去。
- **十次的 `boot` 借到的機器：AMD EPYC 9V45 96-Core Processor 3 次、Intel(R) Xeon(R) 6973P-C 2 次、AMD EPYC 9V74 80-Core Processor 2 次、AMD EPYC 7763 64-Core Processor 2 次、Intel(R) Xeon(R) Platinum 8370C CPU @ 2.80GHz 1 次。** `Ready` 在 57.7 到 103.5 秒之間

### 哪一個檢查抓到什麼

| 弄壞的方法 | style | tests | service | boot |
| --- | --- | --- | --- | --- |
| [開機編號讀成 `/etc/machine-id`](https://github.com/poyilee1030/learn-openbmc/actions/runs/51707131127) | ✅ | ✅ | ✅ | ❌ |
| [拿掉「同一次開機不加」的規則](https://github.com/poyilee1030/learn-openbmc/actions/runs/51708159025) | ✅ | ✅ | ❌ | ❌ |
| [兩個都改回來，但 `run-tests.sh` 有一句 shellcheck 不同意](https://github.com/poyilee1030/learn-openbmc/actions/runs/51709166233) | ❌ | ✅ | ✅ | ✅ |
| [那一句也補好](https://github.com/poyilee1030/learn-openbmc/actions/runs/51709884561) | ✅ | ✅ | ✅ | ✅ |

讀錯檔案的那一次，計數器第一次啟動時會多加一次，因為 flash 上記的是舊的那支存的編號。在 BMC 上[試過](https://github.com/poyilee1030/learn-openbmc/actions/runs/51706002413)：換上去直接重開機，Count 是 1 → 2，看起來是對的；再重開機一次，還是 2。所以開機檢查在重開機之前，先只重新啟動一次服務。

### 花多久

| job | 10 次裡最快到最慢 |
| --- | --- |
| `style`：排版、shellcheck | 7 秒到 15 秒 |
| `tests (1/4)`：每一支測試的四分之一 | 3 分 16 秒到 4 分 03 秒 |
| `tests (2/4)`：每一支測試的四分之一 | 4 分 21 秒到 18 分 08 秒 |
| `tests (3/4)`：每一支測試的四分之一 | 4 分 23 秒到 4 分 55 秒 |
| `tests (4/4)`：每一支測試的四分之一 | 1 分 44 秒到 2 分 10 秒 |
| `service`：開機計數器：編譯、單元測試、ASan | 1 分 25 秒到 3 分 57 秒 |
| `boot`：交叉編譯、開機、換上、重開機 | 4 分 04 秒到 6 分 42 秒 |
| 整組，從觸發到全部結束，包括排隊等機器 | 6 分 46 秒到 19 分 55 秒 |

`tests (2/4)` 最慢的那次 18 分鐘，其中 14 分鐘是 `apt` 在下載套件，測試本身和平常一樣。離時限只差兩分鐘，所以記在 ROADMAP 的後續清單。

### 有沒有不穩定的測試

改之前的測試，[每一支在兩種機器上各跑十次](https://github.com/poyilee1030/learn-openbmc/actions/runs/51701545395)（`test_accept_step05.py` 三次、`test_accept_step02.py` 六次），「忙」是同時開 8 支只搶 CPU 的程式：

| 機器 | 跑了幾次 | 紅了幾次 | 比較慢多少 |
| --- | --- | --- | --- |
| 空閒 | 31 支，299 次 | 0 | — |
| 忙 | 31 支，299 次 | `test_accept_step07.py` 2 次 | 平均 2.1 倍 |

紅的那兩次都是同一條，`test_power_is_really_cut`。它要確認 QEMU 是被強制結束的，做法是馬上看 process 還在不在；機器忙的時候，被 `kill -KILL` 的 process 還會留一下，就當成沒有砍到。改成看它是怎麼結束的。改完之後，在一樣忙的三台機器上[再跑三十次](https://github.com/poyilee1030/learn-openbmc/actions/runs/51709651577)，都是綠的；要是還和之前一樣，這種運氣大約是千分之一。

上面這張表是改之前的測試，所以也包括 `test_accept_step03.py` 已經知道不穩定的那一條（Step 8 時在 GitHub 上紅過一次）。它兩輪二十次都是綠的，**可見連跑十次不一定看得到。** 原因是腳本「兩秒沒有變就算停下來」，問一次超過一秒多就會提早結束。現在有一條測試故意讓假的 BMC 每次拖 1.6 秒：改之前三次都紅，改之後三次都綠。

**照標準連跑十次，到第三輪才全綠。** 前兩輪各紅一次，都修好再從頭跑：

| 輪 | commit | 紅的 | 原因 | 怎麼改 |
| --- | --- | --- | --- | --- |
| 一 | `7e79606` | [1 次](https://github.com/poyilee1030/learn-openbmc/actions/runs/51714330665)，`test_accept_step16.py` | 假的 BMC 在 0.8 秒補存檔案，腳本在 0.6 秒檢查它還沒存，只差 0.2 秒 | 由指令的順序決定，不看時間。`test_bmc_status.py` 和 `test_boot_timeline.py` 也各有一條只差一點點，順便放寬 |
| 二 | `00b141f` | [1 次](https://github.com/poyilee1030/learn-openbmc/actions/runs/51716098764)，`test_accept_step15.py` | `Text file busy`：用 thread 同時跑好幾份，一條在寫假的腳本時，另一條開了新的程式，把打開的檔案一起帶過去 | Step 14、15、16 的測試改用 process |
| 三 | `2179357` | 0 | | |
| 四 | `1e8a1d1` | 0 | code review 又改了檢查用的腳本，所以用最後的版本再跑十次 | |

第二個原因單獨[量過](https://github.com/poyilee1030/learn-openbmc/actions/runs/51718923661)：寫一支腳本、馬上執行，做九萬次，八條 thread 碰上 6276 次，八個 process 是 0 次。

### 官方的 Docker 流程

`scripts/docker-unit-test.sh`，[這一次](https://github.com/poyilee1030/learn-openbmc/actions/runs/51706908805)全過：

| 項目 | 結果 |
| --- | --- |
| 排版：clang-format 23、`meson format` 等 | 過 |
| 單元測試、valgrind、ASan 加 UBSan | 兩支測試程式每一輪都過 |
| scan-build（clang 的靜態分析） | No bugs found |
| 覆蓋率 | 行 91.2%、函式 100%。標準函式庫用到的也算在內 |
| 花的時間 | 第一次 28 分鐘，包括建 Docker image；馬上再跑一次 58 秒 |
| 硬碟 | 多用了約 18 GB |

更早[第一次跑](https://github.com/poyilee1030/learn-openbmc/actions/runs/51701545384)時（約 35 分鐘），測試全過，但排版有四個檔案不合：兩個 meson 的檔案，和兩處中文註解。改的就是 `boot-counter/` 這次的那幾行。

### 前面的步驟

改到的檔案會影響前面的步驟，所以都重跑過：

- [Step 1](https://github.com/poyilee1030/learn-openbmc/actions/runs/51703645856)、[Step 3](https://github.com/poyilee1030/learn-openbmc/actions/runs/51703645806)、[Step 5](https://github.com/poyilee1030/learn-openbmc/actions/runs/51706637772)、[Step 7](https://github.com/poyilee1030/learn-openbmc/actions/runs/51709635804)、[Step 8](https://github.com/poyilee1030/learn-openbmc/actions/runs/51706638141) 都通過。
- [Step 15](https://github.com/poyilee1030/learn-openbmc/actions/runs/51705357186)：兩種 QEMU、Step 1 到 15 的開機驗收，十三台機器都通過。這是在 `962ba3b` 上跑的，之後改的只有開機檢查、測試，還有 `boot-counter/` 的排版和註解，沒有整輪重跑。
- [Step 16](https://github.com/poyilee1030/learn-openbmc/actions/runs/51714327443)：用這一步重編的 image，兩種 QEMU 都通過。
- [Step 11](https://github.com/poyilee1030/learn-openbmc/actions/runs/51709635805) 第一次紅，因為 GitHub 回 503，下載不到 bmcweb 的 recipe，還沒有測到東西。重跑一次就過了。

### 還沒量

- 在自己的筆電上跑。`scripts/run-tests.sh`、`cross-build.sh` 和 `docker-unit-test.sh` 都只在 GitHub 的機器上跑過。
- 改了 recipe、kernel 或 device tree 的 PR。每個 PR 的檢查用的是固定的 image，看不到這些。
- 從 fork 來的 PR。權限只開了讀取，照文件說應該跑得動，沒有試。
- 官方的 Robot Framework 測試（openbmc-test-automation）。

### 踩到的坑

| 原本以為 | 實際上 |
| --- | --- |
| 測試直接執行會過，放進腳本裡也會過 | 腳本用 `&` 放到背景的程式不理 Ctrl+C，底下的每一支也會繼承，測 Ctrl+C 的那幾條就等到逾時。用 `env --default-signal=INT,QUIT` 改回來 |
| 換上新的計數器、重開機，次數多 1，就是對的 | 拿錯開機編號的也會剛好多 1，見上面。要從「它可能怎麼錯」去想檢查 |
| 假的 BMC 照自己記得的寫就好 | `BootCount` 的位置記錯一層，腳本和測試錯得一樣，測試全綠，真的開機才紅 |
| 要編給 BMC 用，就要裝 ARM 的 `libsystemd` | 連結時只要名稱和版本。照電腦上那一份的名單做一個空殼就好，不用改 apt 的套件來源 |
| 空殼只要有函式就好 | `sd_bus_object_vtable_format` 是變數，sdbusplus 登記每個 method 都會用到它的位址 |
| 新的 clang-format 只是多了功能 | 中文註解要不要對齊，18 和 23 說的相反：同一行 70 格，照 byte 數是 81。把註解改短，兩個都同意。猜是 18 用 byte 數，沒有讀它的原始碼 |
| 官方的流程紅了，就是程式有問題 | 有一次是下載 Ubuntu 的 image 時被擋（`429 Too Many Requests`），一條測試都還沒跑。所以 `docker-unit-test.sh` 把這種算成環境的問題，結束碼 2；每個 PR 的檢查也不放它 |
| 加一支新的驗收腳本，不會影響別的步驟 | `step15.yml` 的 `paths` 寫 `scripts/accept-step*.sh`，所以開了十三台機器。GitHub 同時只給二十台，後面的都要排隊 |

## Step 18：準備一個上游 patch

### 環境

| 項目 | 值 |
| --- | --- |
| 日期 | 2026-12-25 |
| 機器 | GitHub Actions `ubuntu-24.04` runner，4 核心、16 GB 記憶體 |
| 上游的 `master` | bmcweb `f4630db0`，2026-12-24 |
| 準備送的 | [`upstream/bmcweb`](../upstream/bmcweb) 的兩個 patch |
| 比對用的 BMC | 官方的 Romulus image（`851a1c4d56`），bmcweb 換成自己編的 |
| QEMU | 官方 CI 最新的那一支、Ubuntu 套件的 8.2.2 |
| 官方的 Docker 流程 | `openbmc-build-scripts` 的 `0fe3d07ff1` |

### 驗收

`scripts/accept-step18.sh`，官方的流程一個 commit 用一台機器：

| 官方的 Docker 流程 | 只看格式和單元測試（`TEST_ONLY=1`） | 完整版，多了 valgrind、clang-tidy、sanitizer、覆蓋率 |
| --- | --- | --- |
| 沒有套 patch 的 `master` | 沒有另外跑 | ✅ [87 分鐘](https://github.com/poyilee1030/learn-openbmc/actions/runs/51732376094) |
| 第一個 commit，搬家 | ✅ [33 分鐘](https://github.com/poyilee1030/learn-openbmc/actions/runs/51736255095) | ✅ [104 分鐘](https://github.com/poyilee1030/learn-openbmc/actions/runs/51736255095) |
| 第二個 commit，修正 | ✅ [44 分鐘](https://github.com/poyilee1030/learn-openbmc/actions/runs/51736255095) | ✅ [109 分鐘](https://github.com/poyilee1030/learn-openbmc/actions/runs/51736255095) |

其他幾項（套得上 `f4630db0`、訊息的格式、沒有別人在改）都符合，`Signed-off-by` 是 0／2。時間包括第一次把函式庫編成 Docker image，約 20 到 30 分鐘。

- **「格式檢查和單元測試全過」怎麼算：** ROADMAP 沒有寫清楚，是這一步定的。兩個 commit 各自跑一次官方的流程，都要過。
- **`Signed-off-by` 不算在內。** 它要本人加，驗收會寫 ⏳，不會說過了。

### 單元測試

`system_test`，開 ASan 和 UBSan（[這一次](https://github.com/poyilee1030/learn-openbmc/actions/runs/51728825372)）：

| | 25 個測試 |
| --- | --- |
| 只有測試，還沒改條件 | 2 個紅：`PropertyNotFound`、`ServiceNotAvailable` |
| 改了之後 | 全綠 |

### 在 BMC 上，改之前和改之後

[兩種 QEMU](https://github.com/poyilee1030/learn-openbmc/actions/runs/51731524624) 各一次，`GET /redfish/v1/Systems/system`，結果相同：

| `Settings` | 改之前 | 改之後 |
| --- | --- | --- |
| 開著 | 200 | 200，一個字都沒有差 |
| 停掉 | **500** | **200**，少了 12 個來自 `Settings` 的欄位，別的沒有變 |
| 再啟動 | 200，和停掉之前一樣 | 同左 |
| 卡住不回答（`SIGSTOP`） | 500 | 500 |

[Redfish Service Validator](https://github.com/DMTF/Redfish-Service-Validator) 只看這一頁：

| `Settings` | 改之前 | 改之後 |
| --- | --- | --- |
| 開著 | 通過 52，失敗 0 | 通過 52，失敗 0 |
| 停掉 | 失敗 1，整頁讀不到 | 通過 42，失敗 0 |

都是 QEMU，沒有在真的板子上試過。

### 編 bmcweb

用 `externalsrc` 只編這一個 recipe，沿用 Step 6 的快取。兩次分開的執行，編出來的 SHA-256 相同：改之前 `9de1ef22dbee`，改之後 `6ad338181caa`。

### 有沒有別人在改

`upstream/gerrit-mirror open`：GitHub 的鏡像最新到 2026-12-24 19:42 UTC，4161 個改動裡有 392 個還開著，18 個碰到 `systems.hpp`，沒有一個碰到這一段。最近合併的 600 個 commit 都在鏡像裡，所以它沒有漏。

### 踩過的坑

- **編 bmcweb 要 22 GB 記憶體。** 官方的流程一次編六個檔案，16 GB 的 runner 沒有加 swap 時，四次裡有三次跑到一半機器就斷了，紀錄只說收到關機訊號或失去連線，不會說是記憶體不夠；剩下那次過了，但花了 134 分鐘。加了 16 到 24 GB swap 之後，五次都跑得完。
- **第一次比對測到的是舊的那一支。** 執行檔放在 `/tmp/bmcweb`，那是 bmcweb 自己的目錄，`mount --bind` 失敗，服務還是照常啟動。比 `/proc/PID/exe` 的 SHA-256 才發現。
- **`git am --abort` 也要有名稱和信箱。** 沒有設定 `user.name` 的機器上，套到一半會收不掉。
- **bmcweb 開著 `-Wlogical-op`，還是抓不到這個 bug。** 用小程式試（GCC 13.3）：單純的變數配兩個巨集才會警告，`ec.value()` 是函式呼叫就不會。clang-tidy 18 的 `misc-redundant-expression` 兩種都沒有說話。
