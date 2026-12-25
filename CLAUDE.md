# learn-openbmc

照 [ROADMAP.md](ROADMAP.md) 一步一步學 OpenBMC。一個 step = 一個分支 `step-N` = 一個 PR，標題 `step-N: <一句話>`。

## 做一個 step

1. 先讀 ROADMAP 那一步的內容和驗收標準，再讀 `docs/baseline.md` 的數據和踩過的坑。
2. 先寫會失敗的測試，再實作。
3. 用 `scripts/accept-stepNN.sh` 驗收，和 `docs/baseline.md` 的容差比。
4. 更新 ROADMAP 的打勾、`docs/baseline.md` 和 README 的進度。
5. 教學頁是 `docs/stepNN.html`，目錄是 `docs/index.html`。合併後把節錄釘在合併 commit，之後不回頭改舊的頁，只有導覽連結和全書共用的 CSS 例外。
6. 範圍外的發現寫進 ROADMAP 的「後續清單」，不順手修。

用 merge commit 合併。

## 指令（在 repo 根目錄執行）

```bash
python3 tests/test_boot_bmc.py                       # 單元測試，不需要 QEMU 和 image
python3 tests/test_accept_step01.py                  # 驗收腳本自己的測試
scripts/boot-bmc.sh IMAGE                            # 開一台 BMC
scripts/accept-step01.sh qemu-system-arm IMAGE       # Step 1 驗收，約 15 分鐘
meson setup build threshold && meson test -C build   # Step 2 的函式庫，編譯並測試
scripts/accept-step02.sh                             # Step 2 驗收，約半分鐘
python3 tests/test_accept_step02.py                  # 它自己的測試，約兩分鐘
python3 tests/test_bmc_status.py                     # Step 3 的工具，用錄下來的 JSON，不用開 BMC
python3 tests/test_accept_step03.py                  # Step 3 驗收腳本自己的測試，約一分鐘
tools/bmc-status -v                                  # 問開著的 BMC，要先裝 ipmitool
scripts/accept-step03.sh qemu-system-arm IMAGE       # Step 3 驗收，約三到五分鐘
python3 tests/test_redfish_trace.py                  # Step 4 的工具，用錄下來的對話，約半分鐘
python3 tests/test_accept_step04.py                  # Step 4 驗收腳本自己的測試，約半分鐘
tools/redfish-trace -v                               # 比對追蹤表。給一個 /redfish 路徑，就列出那一頁問了誰
scripts/accept-step04.sh qemu-system-arm IMAGE       # Step 4 驗收，約四分鐘
meson setup build-counter boot-counter && meson test -C build-counter boot-counter   # Step 5 的服務
scripts/accept-step05.sh                             # Step 5 驗收，約一分鐘。給一個目錄就留著編譯結果，下次約十秒
python3 tests/test_accept_step05.py                  # 它自己的測試，約十分鐘
python3 tests/test_build_image.py                    # Step 6 的編譯腳本，用假的 bitbake，約半分鐘
python3 tests/test_image_diff.py                     # 比對 image 的工具，要先裝 squashfs-tools
python3 tests/test_accept_step06.py                  # Step 6 驗收腳本自己的測試，約十秒
scripts/build-image.sh DIR                           # 編 Romulus，第一次好幾個小時。-H 編 Hello World 版
tools/image-diff IMAGE_A IMAGE_B                     # 拆開兩個 image 比每一個檔案
scripts/accept-step06.sh qemu-system-arm OFFICIAL OWN HELLO   # Step 6 驗收，約二十分鐘
python3 tests/test_meta_learn.py                     # Step 7 的 layer，不用 bitbake。要有完整的 git 歷史
python3 tests/test_flash_replay.py                   # 還原斷電時的 flash 的工具
python3 tests/test_accept_step07.py                  # Step 7 驗收腳本自己的測試，約一分鐘
scripts/build-image.sh -L DIR                        # 編有 meta-learn 的 Romulus
scripts/boot-bmc.sh -k IMAGE                         # 直接用 IMAGE 開機，寫進 flash 的會留著
scripts/accept-step07.sh qemu-system-arm PLAIN LEARN # Step 7 驗收，約一小時。-c 5 只試五個斷電位置，約半小時
scripts/build-image.sh -E DIR                        # 編有 meta-learn 的 evb-ast2600，第一次會產生簽章用的私鑰
scripts/boot-bmc.sh -M ast2600-evb IMAGE -- bash     # 開 evb-ast2600，那個 shell 裡有 BMC_QMP
tools/sensor-path 42 25 61.5                         # 在那個 shell 裡改溫度，看每一層。不給溫度就只讀
python3 tests/test_sensor_path.py                    # Step 8 的工具，約一分鐘
python3 tests/test_accept_step08.py                  # Step 8 驗收腳本自己的測試，約十秒
scripts/accept-step08.sh qemu-system-arm IMAGE       # Step 8 驗收，約五分鐘
python3 tests/test_threshold_replay.py               # threshold-replay 給好幾個門檻的用法，約十秒
tools/alarm-trace 79.5 80 78 77.5 95 70              # 在 BMC_QMP 的 shell 裡餵一段溫度，和函式庫逐筆比。要先編好 build/
python3 tests/test_alarm_trace.py                    # Step 9 的工具，約半分鐘
python3 tests/test_accept_step09.py                  # Step 9 驗收腳本自己的測試，約半分鐘
scripts/accept-step09.sh qemu-system-arm IMAGE       # Step 9 驗收，約五分鐘
tools/fru -o FILE BOARD_PRODUCT_NAME='Other'         # 產生 FRU，沒給的欄位用這塊板子的。只給 FILE 就是檢查
scripts/boot-bmc.sh -M ast2600-evb -e FILE IMAGE -- bash   # 開機後把 FILE 寫進 EEPROM。-e none 是留空，不給是這塊板子的
python3 tests/test_fru.py                            # Step 10 的工具，約十秒
python3 tests/test_accept_step10.py                  # Step 10 驗收腳本自己的測試，約一分鐘
scripts/accept-step10.sh qemu-system-arm IMAGE       # Step 10 驗收，約七分鐘
scripts/test-bmcweb.sh DIR                           # Step 11 給 bmcweb 的 patch，在電腦上編它的單元測試，第一次約十分鐘
python3 tests/test_accept_step11.py                  # Step 11 驗收腳本自己的測試，約半分鐘
scripts/accept-step11.sh qemu-system-arm IMAGE       # Step 11 驗收，約七分鐘，包含 Step 4 的。evb-ast2600 加 -M ast2600-evb
tools/boot-timeline                                  # 在 boot-bmc.sh 的 shell 裡看每一段開機花多久。Romulus 加 --no-spl。給檔案就看存下來的 console
tools/bmc-analyze blame                              # 對 BMC 執行 systemd-analyze，後面的參數原封不動交給它。一次十幾秒到一分鐘
python3 tests/test_boot_timeline.py                  # Step 12 的兩支工具，用錄下來的 console，約十秒
python3 tests/test_accept_step12.py                  # Step 12 驗收腳本自己的測試，約半分鐘
scripts/accept-step12.sh qemu-system-arm IMAGE       # Step 12 驗收，約十五分鐘，IMAGE 是 evb-learn
scripts/build-image.sh -D no-lm75 DIR                # 先套 image/evb-no-lm75.patch 再編 evb-ast2600，每次都要重編 kernel。另一個是 tmp105
tools/sensor-path --sysfs 42.3                       # 只看到 kernel 為止。晶片設成 12 bit 的話加 --step 0.0625
python3 tests/test_accept_step13.py                  # Step 13 驗收腳本自己的測試，約半分鐘
scripts/accept-step13.sh qemu-system-arm LEARN NO_LM75 TMP105   # Step 13 驗收，約十分鐘，三個 image 是 -E、-D no-lm75、-D tmp105 編的
python3 tests/test_learn_lm75.py                     # Step 14 的驅動：溫度換算和各個檔案裡的名稱，不用 kernel，約一秒
make -C learn-lm75                                   # 用這台電腦的 kernel 編，只看編不編得過。要有 linux-headers
scripts/build-image.sh -D learn-lm75 DIR             # 用自己的驅動的 evb-ast2600
python3 tests/test_accept_step14.py                  # Step 14 驗收腳本自己的測試，約十秒
scripts/accept-step14.sh qemu-system-arm LEARN LEARN_LM75   # Step 14 驗收，約十分鐘，兩個 image 是 -E、-D learn-lm75 編的
scripts/build-image.sh -B DIR                        # 自己的 machine learn-board。接著加 -D lm75、no-lm75、tmp105 是 Step 13、14 要對照的
python3 tests/test_learn_board.py                    # Step 15 的 layer：名稱、範本、device tree，不用 bitbake，不到一秒
python3 tests/test_accept_step15.py                  # Step 15 驗收腳本自己的測試，約十秒
scripts/accept-step15.sh -s 15 qemu-system-arm DIR   # 只看 learn-board 自己的，約三分鐘。不給 -s 會把前面每一步的驗收都跑一次，要一個半到兩個小時
scripts/build-image.sh -g -B DIR                     # -g 多留一份 DIR/learn-board.debug.tar.zst。接著加 -D crash 是有 bug 的那一個
tools/crash-trace -d DEBUG.tar.zst                   # 開著的 BMC 最後一次當掉在哪一行。也可以給 dump 或 core，-i 開 gdb
python3 tests/test_crash_trace.py                    # Step 16 的工具，用這台電腦的 g++ 和 gdb，約半分鐘
python3 tests/test_accept_step16.py                  # Step 16 驗收腳本自己的測試，約半分鐘
scripts/accept-step16.sh qemu-system-arm DIR         # Step 16 驗收，約七分鐘
scripts/run-tests.sh                                 # 跑 tests/ 的每一支，不含 test_accept_step05.py，約十五分鐘。-n 10 連跑十次，看有沒有不穩定的
scripts/cross-build.sh                               # 不用 bitbake，編給 AST2600 用的開機計數器，放在 build-bmc/boot-counter，約半分鐘
BMC_MACHINE=ast2600-evb scripts/verify-boot.sh qemu-system-arm IMAGE build-bmc/boot-counter   # 換上它、重開機、檢查整台，約四分鐘。不給最後一個就檢查 image 裡的
scripts/docker-unit-test.sh DIR                      # OpenBMC 官方 CI 的單元測試和排版檢查，第一次約四十分鐘。再給一個 git repo 就測它
scripts/accept-step17.sh PR COMMIT                   # Step 17 驗收：去問 GitHub，故意弄壞的 PR 有沒有紅、同一個 commit 連跑十次有沒有全綠
upstream/gerrit-mirror open bmcweb FILE REGEX        # 不用帳號，看上游還開著的改動有沒有碰到同一段。comments bmcweb N 看留言
scripts/build-bmcweb.sh DIR REPO OUT                 # 用 bitbake 只編 Romulus 的 bmcweb，原始碼用 REPO 的，約十分鐘
scripts/compare-bmcweb.sh qemu-system-arm IMAGE BEFORE AFTER   # 同一台 BMC 輪流換上兩支 bmcweb，停掉 Settings 比 Redfish，約五分鐘
python3 tests/test_accept_step18.py                  # Step 18 驗收腳本自己的測試，約十秒
scripts/accept-step18.sh -q DIR                      # Step 18 驗收：準備好的 patch 今天還能不能送，約一分鐘。不給 -q 會跑官方的 Docker 流程
BMC_MACHINE=ast2600-evb scripts/accept-step03.sh qemu-system-arm IMAGE   # 沒有 -M 的驗收（Step 1、3、4）換一塊板子
```

## 慣例

- 結束碼：0 = 通過，1 = 沒通過，2 = 用法或環境有問題。
- 文件、註解用繁體中文，commit 標題用英文。
- 腳本要過 `shellcheck`，C++ 要過 `clang-format`（設定在 `.clang-format`，用 Ubuntu 24.04 的版本 18）。
- C++ 照 OpenBMC 的寫法：C++23、`warning_level=3`、`werror=true`，名稱用 camelCase。`threshold/classic/` 是故意用 C++98 寫的對照組。
- 測試 C++ 時也開 ASan 和 UBSan 跑一次，並設 `UBSAN_OPTIONS=halt_on_error=1`，不然 UBSan 只印訊息，結束碼還是 0。
- Romulus 在 QEMU 裡開不了主機（少了電壓調節器），`obmcutil poweron` 最後停在 `Off` 或 `Quiesced` 都是正常的，機殼偶爾會卡在 `TransitioningToOff`。不要寫死其中一種。
- `docs/redfish-dbus.md` 的第一張表由 `tools/redfish-trace --table` 產生。改了工具裡的 `FIELDS`，兩邊要一起更新，測試會比對。
- D-Bus 服務用 sdbusplus，介面寫成 YAML 再產生。認得 D-Bus 的程式只留在最外面一層，規則和存檔要能單獨測。method 丟出沒列在 YAML 的例外，整支服務會結束。
- 測 D-Bus 時用 `dbus-run-session` 開一條臨時的，並在裡面設 `DBUS_STARTER_BUS_TYPE=session`，不要碰桌面的。
- `boot-counter/subprojects/*.wrap` 釘的 commit 要和 ROADMAP 對照的那版 openbmc 相同。
- BMC 上沒有 Python、`timeout` 和 `jq`，`head` 也只收 `-n 1`，不收 `-1`。程式跑在電腦上，BMC 上只用 `busctl` 這類本來就有的指令。
- image 和 QEMU 執行檔不進 repo。
- 編 image 用的 openbmc commit 在 `image/openbmc.commit`，和官方 Romulus image 的是同一個。要換的話，`step06-build.yml` 的 `OFFICIAL_RUN` 也要換成那個 commit 的官方 image，不然比出來的差異說不出原因。
- `tools/image-diff` 比出新的差異時，先找出原因，再決定要不要寫進 `image/known-differences`。
- 不要替使用者關掉 AppArmor 的限制。`image/bitbake.apparmor` 只放行一份 openbmc 裡的 bitbake 和 devtool。
- 改了 `boot-counter/`，要先 commit、push，再把 `meta-learn` 裡 recipe 的 `SRCREV` 換成那個 commit。忘了換編得過，但 image 裡是舊的程式，`tests/test_meta_learn.py` 會抓。
- 自己的東西放 `meta-learn`，不改 openbmc 的 layer。拿掉這個 layer，image 要和 Step 6 的每個 byte 都相同。
- `meta-learn` 兩個 machine 共用。只給 `evb-ast2600` 的都要加 `:evb-ast2600`。`accept-step07.sh` 會拆開 Romulus 的 image，只准多出名單上的檔案，加了新的要一起改名單。
- `evb-ast2600` 的 image 要用自己的私鑰簽，放在編譯目錄的 `signing/`。不要 commit，也不要放進 artifact。
- 只有 `learn-board` 才有的東西放 `meta-learn-board`，每一行都要加 `:learn-board`。`meta-learn` 裡寫給 `:evb-ast2600` 的它也會套用，因為 `MACHINEOVERRIDES` 裡有那個名稱。
- 改了 `meta-learn-board/`，要先重跑 `step15-build.yml`，再把 `step15.yml` 裡兩處的執行編號換掉，不然驗收到的是舊的 image。
- 新的驗收腳本不要寫死 Romulus。QEMU 的 machine 看 `BMC_MACHINE`，機殼的名稱、韌體歸誰管都用問的，做法見 `accept-step04.sh`。
- 改了 `boot-counter/`，也要重跑 `step16-build.yml`，再換掉 `step16.yml` 裡兩處和 `verify-roadmap.yml` 裡一處的執行編號，`tests/test_workflows.py` 會比。`image/learn-board-crash.patch` 套不上去的話要重做，`tests/test_accept_step05.py` 會抓。
- 事件迴圈的 callback 不抓 `this`，除非它約的 timer 和物件一起消失。用 `weak_ptr`，見 `boot-counter/src/counter.cpp`。這種 bug 不一定會當掉，要開 ASan 測。
- 在 `sdbusplus::Timer` 的 callback 裡再 `start()` 它，新約的會不見：callback 回去之後它會停掉只有一次的 timer。要用 `start(wait, true)` 再自己 `stop()`，見 `boot-counter/src/event_loop.hpp`。
- BMC 上的 core 約半分鐘內會被收進 `/var/lib/phosphor-debug-collector/dumps/`，`coredumpctl` 說 `missing` 是正常的。看 core 一定要用同一次編的除錯資訊，`tools/crash-trace` 會比 build ID。
- 同一個 use-after-free，每次停的地方可能不同。驗收看 backtrace 裡有沒有寫錯的那一行，不看停在哪一行。
- 服務自己當掉又好了，`--failed` 看不出來。看 `systemctl show -p NRestarts 服務`。
- 自己對 `linux-aspeed` 下 `devtool modify` 時要加 `-O`。`:learn-board` 的 patch 不加的話會放在別的分支，拿到的原始碼裡沒有自己的 device tree。
- `upstream/` 是要送給別人的東西，照上游的規定，不照這裡的。patch 的作者是 `Your Name`，不要替使用者加 `Signed-off-by`，也不要推到 Gerrit。
- bmcweb 的 patch 要改，就在 bmcweb 的 clone 裡改 commit，再用 `git format-patch -q --zero-commit` 匯出，不要直接改 `.patch`。
- 換掉 BMC 上的執行檔之後，比 `/proc/PID/exe` 的 SHA-256。`/tmp/bmcweb` 是 bmcweb 自己的目錄，不要用這個名稱。
- 沒有電源控制的板子，要自己補 `phosphor-wait-power-off@.service`，不然主機開機失敗時，`phosphor-host-state-manager` 會當掉。
- BMC 到不了 `Ready` 時，先看 `systemctl list-jobs` 裡狀態是 `running` 的。等不到東西的服務不會出現在 `--failed`，也不會有 log。
- 比溫度時用往下捨去到那一格的值，不要用「差不到一度」。`evb-learn` 是 0.5 度一格。一格多大看晶片設成幾 bit，不能只看型號：kernel 6.18.68 的 lm75 驅動認得 12 bit 的型號，卻沒有把設定寫進晶片，要再寫一次 hwmon 的 `update_interval`（220 是 12 bit）才會變成 0.0625 度。
- 測「kernel 沒有這個 I2C 裝置」時要加 `-e none`，不然 dbus-sensors 會照 JSON 自己加回來。看 `/sys/bus/i2c/devices/8-004d` 裡有沒有 `of_node`，就知道是不是 device tree 加的。沒有的話，dbus-sensors 每次啟動都會拿掉重加，手動寫進晶片的設定也跟著不見。
- 改 kernel 的 patch 放在 `image/evb-名稱.patch`，`-D 名稱` 會用。它們是練習用的，不放進 `meta-learn`，不然 `evb-learn` 會跟著變，前幾步的驗收就不對了。
- 改了 `learn-lm75/`，和 `boot-counter/` 一樣要先 commit、push，再換 recipe 的 `SRCREV`，`tests/test_learn_lm75.py` 會抓。kernel 的程式照 kernel 的寫法，用 `checkpatch.pl` 檢查，不用 `clang-format`。
- 自己的 I2C 驅動，型號不能和內建的同名：`compatible` 逗號後面的字也會拿去配對，`xxx,lm75` 會被內建的 `lm75` 拿走，沒有錯誤訊息。
- `evb-ast2600` 的 kernel 可以載入 module，是 `meta-learn` 打開的，Romulus 的還是不行。OpenBMC 的 systemd 沒有 `kmod`，靠 `80-learn-modprobe.rules` 自動載入 I2C 的驅動，別種裝置的不會。
- BMC 上的服務，30 秒內第三次啟動會被 systemd 拒絕。測試裡連續重新啟動時，先 `systemctl reset-failed`。
- JSON 的門檻一定要寫 `Hysteresis`，同一個 `Severity` 加 `Direction` 只能有一個。重複的話，讀溫度的服務會當掉，所有溫度感測器都不見。
- entity-manager 放上 D-Bus 的清單，裡面的數字一律是小數，`Severity` 也是 `0.0`。
- 在 BMC 上用 `busctl monitor` 時，斷線前要自己把它關掉，不然會一直留著。
- QEMU 的 `ast2600-evb`，BMC 的時鐘比外面慢，它走 1 秒，外面是 1.2 秒。在 BMC 上量的秒數（journal、`systemctl`、`/proc/uptime`）要乘 1.2 才能和外面的比。Romulus 沒有這個問題。
- 量時間時看中位數。最慢的那一次，BMC 到 `Ready` 後的頭一分鐘不算：有兩支 systemd 的服務會自己結束，那幾秒整台都很慢。
- 板子的名稱寫在兩個地方：`tools/fru` 的 `IDENTITY` 和 `qemu-ast2600-evb.json` 的 `Probe`，要一起改，`tests/test_meta_learn.py` 會比。`Probe` 的內容是 regular expression，前後要有 `^` 和 `$`。
- FRU 的欄位不能只有一個字：長度 1 的 ASCII 和「沒有欄位了」是同一個 byte。
- 要知道「感測器沒有出現」，先等 D-Bus 上是新的 FRU，再多等 30 秒。BMC 還沒看完時，看起來也像沒有。
- 腳本裡接中文符號不要用 `paste -sd'、'`，它一次只拿一個 byte。
- `.github/workflows/build-image.yml` 一改就會開始編好幾個小時的 image，不要順手改。`step06-build.yml` 到 `step11-build.yml`，還有 `step13-build.yml` 到 `step16-build.yml`、`step18-build.yml`，在 `main` 以外的分支上也是，在 `main` 上只能手動觸發。
- 改 bmcweb 的 patch：在 `scripts/test-bmcweb.sh` 的目錄裡改，再跑一次測試，它不會蓋掉你改的。過了就 `git commit --amend`，用 `git format-patch -1` 換掉 `meta-learn` 裡的那一份。要留著 `Upstream-Status:` 那一行。
- Redfish 自訂的欄位放在 `Oem.poyilee1030_github_io`，不碰 `Oem.OpenBmc`。名稱、`@odata.type`、JSON schema 和 CSDL 要一起改，`tests/test_meta_learn.py` 會比。
- bmcweb 的 callback 一律把 `asyncResp` 複製進去（`std::bind_front` 或 `[asyncResp]`），不能寫 `[&asyncResp]`：編得過，沒有警告，D-Bus 回答時才當掉。
- 每個 PR 都跑的檢查在 `.github/workflows/verify-roadmap.yml`，不能加 `paths`、`if` 或 `continue-on-error`。新的測試放 `tests/test_*.py` 就會自動算進去，要用到新的工具時，記得加進那裡的 `Install tools`。
- `stepNN.yml` 的 `paths` 只列那一步真的用到的檔案，不要寫 `tests/**` 或 `scripts/accept-step*.sh`，不然不相干的改動也會叫起開機驗收，把二十台機器的額度用完。
- 腳本用 `&` 放到背景的程式不理 Ctrl+C，底下的每一支也會繼承。要用 `env --default-signal=INT,QUIT` 改回來。
- 測試裡不要假設「問一次很快」。要等的時間留給慢的機器好幾倍，或讓假的程式決定什麼時候做完。
- 測試要同時跑好幾份、每一份都寫假的腳本再執行時，用 `ProcessPoolExecutor`，不要用 thread。用 thread 偶爾會 `Text file busy`（量過，約 7%；用 process 是 0）。
