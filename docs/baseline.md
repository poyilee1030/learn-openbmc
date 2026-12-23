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
- `Ready` 每次都比 `multi-user` 多 11 到 16 秒，前者晚，後者也晚。所以散開的是 BMC 開機的後半段，不是量的方法。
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

讀 `Thresholds.cpp` 和 `sensor.hpp` 得到的，還沒在 BMC 上實測：

| 情況 | 這個函式庫 | dbus-sensors |
| --- | --- | --- |
| 沒寫 `Hysteresis` | 0 | 感測器量程的 1% |
| 同一個警告設了兩個門檻 | 拒絕 | 兩個都收 |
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
