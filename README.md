# learn-openbmc

在 QEMU 裡開一台 BMC，一步一步學 OpenBMC。不需要買硬體。

- [ROADMAP.md](ROADMAP.md)：18 個 step 的內容和驗收標準
- [docs/index.html](docs/index.html)：教學頁。GitHub 只會顯示原始碼，clone 下來用瀏覽器開
- [docs/baseline.md](docs/baseline.md)：每一步量到的數據和踩過的坑
- [docs/redfish-dbus.md](docs/redfish-dbus.md)：Redfish 欄位對 D-Bus property 的追蹤表

## 進度

| Step | 狀態 |
| --- | --- |
| 1 開一台 BMC，建立基線 | 完成。數據來自 GitHub Actions，自己的電腦要另外量 |
| 2 現代 C++ 的門檻判斷函式庫 | 完成。在 GitHub Actions 的 Ubuntu 24.04 上驗收，還沒在別的電腦上跑過 |
| 3 用 Redfish 和 IPMI 問同一件事 | 完成。在 GitHub Actions 的兩種 QEMU 上驗收，還沒在別的電腦上跑過。只測過主機關著和開機失敗，沒有主機真的開著的情況 |
| 4 從 Redfish 追到 D-Bus | 完成。在 GitHub Actions 的兩種 QEMU 上驗收，還沒在別的電腦上跑過。追蹤表的行號是 bmcweb `7a92009` 的 |
| 5 第一個 D-Bus 服務 | 完成。在 GitHub Actions 的 Ubuntu 24.04 上驗收，只在電腦的 session bus 上跑過，放進 BMC 和斷電在 Step 7 |
| 6 自己編出 image | 完成。在 GitHub Actions 上編譯，用兩種 QEMU 和官方的 image 對照，還沒在別的電腦上編過 |
| 7 把服務放進 image | 完成。在 GitHub Actions 上編譯，用兩種 QEMU 開機驗收，斷電是把 QEMU 砍掉。沒有真的板子，也沒有更新過韌體 |
| 8 一顆感測器，從硬體走到 Redfish | 完成。在 GitHub Actions 上編譯，用兩種 QEMU 驗收，還沒在別的電腦上跑過。感測器是 QEMU 模擬的，沒有真的晶片 |
| 9 溫度門檻與事件 | 完成。在 GitHub Actions 上編譯，用兩種 QEMU 驗收，還沒在別的電腦上跑過。只測過太熱，沒有測太冷。警告只在 D-Bus 和 Redfish 的狀態上，沒有存成事件紀錄 |
| 10 FRU 資料 | 完成。在 GitHub Actions 上編譯，用兩種 QEMU 驗收，還沒在別的電腦上跑過。EEPROM 是 QEMU 模擬的，只有一顆。Redfish 上還看不到廠牌和序號 |
| 11 在 bmcweb 加一個欄位 | 完成。在 GitHub Actions 上編譯，用兩種 QEMU 驗收，還沒在別的電腦上跑過。只是自己的 image 裡有，上游不收自訂的欄位。沒有用官方的 Redfish 檢查工具驗過 |
| 12 開機流程時間軸 | 完成。用 Step 11 的 image，在 GitHub Actions 的兩種 QEMU 上驗收，還沒在別的電腦上跑過。比例是 QEMU 的，真的板子會不同。只找出慢在哪裡，沒有改快 |
| 13 改 device tree | 完成。在 GitHub Actions 上編譯，用兩種 QEMU 驗收，還沒在別的電腦上跑過。改的是別人的評估板，自己的板子在 Step 15 |
| 14 I2C 溫度感測器驅動 | 完成。在 GitHub Actions 上編譯，用兩種 QEMU 驗收，還沒在別的電腦上跑過。晶片是 QEMU 模擬的，沒有在真的 LM75 上試過 |
| 15 移植一個新 machine | 完成。在 GitHub Actions 上編譯，用兩種 QEMU 驗收，還沒在別的電腦上跑過。板子是假想的，U-Boot 還是用評估板的，主機的電源沒有接 |
| 16 追一個 crash | 完成。在 GitHub Actions 上編譯，用兩種 QEMU 驗收，還沒在別的電腦上跑過。bug 是自己放的，另外看了一個 OpenBMC 裡真的 crash |
| 17 自動化測試 | 完成。每個 PR 在 GitHub Actions 上跑，還沒在別的電腦上跑過。開機檢查用固定的一份 image，只換掉開機計數器，所以看不到 recipe、kernel 和 device tree 的改動。GitHub 的設定沒有改，紅了還是可以合併 |
| 18 準備一個上游 patch | 準備好了，沒有送出。修正 bmcweb 停掉 `Settings` 就回 500 的 bug，兩個 commit，在 QEMU 的 Romulus 上比過改之前和改之後，沒有在真的板子上試過。`Signed-off-by` 要自己加 |

## 開一台 BMC

在 Ubuntu 24.04：

```bash
sudo apt install qemu-system-arm sshpass
git clone https://github.com/poyilee1030/learn-openbmc && cd learn-openbmc
mkdir -p ~/openbmc-lab
wget -P ~/openbmc-lab "https://jenkins.openbmc.org/job/latest-master/label=docker-builder,target=romulus/lastSuccessfulBuild/artifact/openbmc/build/tmp/deploy/images/romulus/obmc-phosphor-image-romulus.static.mtd"
scripts/boot-bmc.sh ~/openbmc-lab/obmc-phosphor-image-romulus.static.mtd
```

想進去看看，就讓它到 Ready 之後開一個 shell，離開 shell 時 BMC 會跟著關機：

```bash
scripts/boot-bmc.sh ~/openbmc-lab/obmc-phosphor-image-romulus.static.mtd -- bash
```

## 問 BMC 電源狀態

BMC 開著的時候（例如上面那個 shell 裡），用 Redfish 和 IPMI 各問一次，比對說法：

```bash
sudo apt install ipmitool
tools/bmc-status -v        # 結束碼 0 是一致，1 是不一致，2 是問不到
```

完整驗收會自己開一台 BMC，約三到五分鐘，所以要先離開那個 shell：

```bash
scripts/accept-step03.sh qemu-system-arm ~/openbmc-lab/obmc-phosphor-image-romulus.static.mtd
```

## 追一筆 Redfish 資料從哪裡來

BMC 開著的時候，比對七個欄位在 Redfish 和 D-Bus 上的值，或看 bmcweb 為了一頁問了誰：

```bash
tools/redfish-trace -v                              # 結束碼 0 是相符，1 是不同，2 是問不到
tools/redfish-trace /redfish/v1/Systems/system
```

完整驗收會自己開一台 BMC，再把七個 daemon 各停一次，約四分鐘：

```bash
scripts/accept-step04.sh qemu-system-arm ~/openbmc-lab/obmc-phosphor-image-romulus.static.mtd
```

## 試試門檻判斷函式庫

不需要 BMC。在 repo 的根目錄執行：

```bash
sudo apt install g++ meson libgtest-dev
meson setup build threshold && meson compile -C build
printf '%s\n' 79 81 79 77 | build/threshold-replay 80 2   # 門檻 80 度，低於 78 度才解除
scripts/accept-step02.sh                                  # 完整驗收，約半分鐘
```

## 跑開機計數器

自己寫的第一支 D-Bus 服務，不需要 BMC。在 repo 的根目錄執行，第一次會從 GitHub 下載 sdbusplus：

```bash
sudo apt install git g++ meson pkg-config libsystemd-dev libgtest-dev \
    nlohmann-json3-dev python3-yaml python3-mako python3-inflection \
    python3-jsonschema dbus strace
meson setup build-counter boot-counter && meson compile -C build-counter
dbus-run-session -- bash          # 一條臨時的 D-Bus，和桌面的分開，用 exit 離開
```

在那個 shell 裡：

```bash
export DBUS_STARTER_BUS_TYPE=session
build-counter/boot-counter /tmp/count & sleep 1
N=io.github.poyilee1030.BootCounter
busctl --user introspect $N /io/github/poyilee1030/boot_counter $N
busctl --user call $N /io/github/poyilee1030/boot_counter $N Reset
```

完整驗收約一分鐘，在外面的 shell 執行：

```bash
scripts/accept-step05.sh
```

## 自己編 image

不想在自己的電腦上編，就到 [Actions 的 Step 6 build](https://github.com/poyilee1030/learn-openbmc/actions/workflows/step06-build.yml) 按 Run workflow，編好後下載 `romulus-own`。

要在自己的電腦上編的話，Ubuntu 24.04 預設會擋住 bitbake，要先改一項安全設定，[教學頁](docs/step06.html)的 6.2 有四種做法。第一次要好幾個小時：

```bash
sudo apt install git gcc g++ make file wget gawk diffstat bzip2 cpio chrpath zstd lz4 squashfs-tools
scripts/build-image.sh ~/openbmc-lab/build
scripts/boot-bmc.sh ~/openbmc-lab/build/romulus.static.mtd
```

拆開兩個 image，比每一個檔案，不用開機：

```bash
tools/image-diff ~/openbmc-lab/obmc-phosphor-image-romulus.static.mtd ~/openbmc-lab/build/romulus.static.mtd
```

## 把開機計數器放進 BMC

`-L` 會加上這個 repo 的 [`meta-learn`](meta-learn)。不想自己編，就從 [Actions 的 Step 7 build](https://github.com/poyilee1030/learn-openbmc/actions/workflows/step07-build.yml) 下載 `romulus-learn`：

```bash
scripts/build-image.sh -L ~/openbmc-lab/build
cp ~/openbmc-lab/build/romulus-learn.static.mtd ~/openbmc-lab/flash.mtd
scripts/boot-bmc.sh -k ~/openbmc-lab/flash.mtd -- bash     # -k：寫進 flash 的會留著
```

在那個 shell 裡問它開過幾次機。離開再開一次，數字就會加一：

```bash
sshpass -p 0penBmc ssh -p 2222 -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null root@127.0.0.1 \
    busctl get-property io.github.poyilee1030.BootCounter /io/github/poyilee1030/boot_counter io.github.poyilee1030.BootCounter Count
```

## 改感測器的溫度，看它走到 Redfish

要換一塊有感測器的板子 `evb-ast2600`。不想自己編，就從 [Actions 的 Step 8 build](https://github.com/poyilee1030/learn-openbmc/actions/workflows/step08-build.yml) 下載 `evb-learn`，解壓縮到 `~/openbmc-lab/build`：

```bash
scripts/build-image.sh -E ~/openbmc-lab/build
scripts/boot-bmc.sh -M ast2600-evb ~/openbmc-lab/build/evb-learn.static.mtd -- tools/sensor-path 42 25 61.5
```

它會在 QEMU 裡把溫度改成 42、25、61.5 度，每次都等 sysfs、D-Bus、Redfish 看到新的值，並印出各等了幾秒。

編的時候會在 `~/openbmc-lab/build/signing` 產生一把簽 image 用的私鑰，不要給別人，也不要 commit。

## 加熱到警告，看 D-Bus 和 Redfish 怎麼說

門檻是 80 度警告、90 度嚴重。image 用上一節的指令編，或從 [Actions 的 Step 9 build](https://github.com/poyilee1030/learn-openbmc/actions/workflows/step09-build.yml) 下載 `evb-learn`。Step 8 的那一份沒有門檻，不能用：

```bash
sudo apt install g++ meson libgtest-dev
meson setup build threshold && meson compile -C build threshold-replay     # 已經有 build 就只要後半
scripts/boot-bmc.sh -M ast2600-evb ~/openbmc-lab/build/evb-learn.static.mtd -- tools/alarm-trace 79.5 80 78 77.5 95 87.5 70
```

它會印出每個警告在改溫度之後幾秒開始或解除、Step 2 的函式庫怎麼判斷，和 Redfish 的 `Health`。三個都一致時結束碼是 0。

## 換掉板子的身分，看 BMC 認不認得

從 Step 10 的 image 起，BMC 先讀板子 EEPROM 裡的名稱，對了才公布那顆溫度感測器。image 用上面的指令編，或從 [Actions 的 Step 10 build](https://github.com/poyilee1030/learn-openbmc/actions/workflows/step10-build.yml) 下載 `evb-learn`：

```bash
tools/fru -o ~/openbmc-lab/other.bin BOARD_PRODUCT_NAME='Other Board'     # 產生一份別的身分
tools/fru ~/openbmc-lab/other.bin                                         # 檢查，並列出每個欄位
scripts/boot-bmc.sh -M ast2600-evb -e ~/openbmc-lab/other.bin ~/openbmc-lab/build/evb-learn.static.mtd -- tools/sensor-path 42
```

最後一行等半分鐘後會說問不到感測器。拿掉 `-e` 和它後面的檔案，寫進 EEPROM 的就是這塊板子自己的身分，溫度就讀得到。

## 在 Redfish 上看開過幾次機

從 Step 11 起，`-L` 和 `-E` 編出來的 image，`Managers/bmc` 會多一個 `BootCount`。不想自己編，就從 [Actions 的 Step 11 build](https://github.com/poyilee1030/learn-openbmc/actions/workflows/step11-build.yml) 下載 `romulus-learn`：

```bash
scripts/build-image.sh -L ~/openbmc-lab/build
scripts/boot-bmc.sh ~/openbmc-lab/build/romulus-learn.static.mtd -- \
    curl -sk -u root:0penBmc https://127.0.0.1:2443/redfish/v1/Managers/bmc
```

次數在 `Oem` 底下的 `poyilee1030_github_io`。給 bmcweb 的 patch 有自己的單元測試，在電腦上就能跑，不用編 image，第一次約十分鐘：

```bash
sudo apt install git curl g++ meson cmake pkg-config libssl-dev libpam0g-dev libsystemd-dev zlib1g-dev \
    python3-yaml python3-mako python3-inflection python3-jsonschema
scripts/test-bmcweb.sh ~/openbmc-lab/bmcweb
```

## 看開機的時間花在哪裡

每一段是哪一支程式、花多久，從通電算到 `Ready`。image 用上面 `-E` 編的，或從 Step 11 build 下載 `evb-learn`：

```bash
scripts/boot-bmc.sh -M ast2600-evb ~/openbmc-lab/build/evb-learn.static.mtd -- tools/boot-timeline
```

想知道哪一支服務最慢、是誰擋住 `Ready`，就開一個 shell，在裡面執行 `systemd-analyze`。它在你的電腦上跑，隔著 SSH 問 BMC：

```bash
scripts/boot-bmc.sh -M ast2600-evb ~/openbmc-lab/build/evb-learn.static.mtd -- bash
tools/bmc-analyze blame | head              # 每個服務花多久，由慢到快
tools/bmc-analyze critical-chain            # 最後好的那一個在等誰
tools/bmc-analyze plot > ~/openbmc-lab/boot.svg
```

Romulus 沒有 SPL，`tools/boot-timeline` 後面要加 `--no-spl`。

## 把感測器從 device tree 拿掉

kernel 不會自己找 I2C 上的晶片，要有人告訴它。`-D no-lm75` 編出來的 image 沒有寫那顆溫度感測器，`-D tmp105` 的只換了型號。每次都要重編 kernel，不想自己編，就從 [Actions 的 Step 13 build](https://github.com/poyilee1030/learn-openbmc/actions/workflows/step13-build.yml) 下載 `evb-dts`，三個 image 都在裡面：

```bash
scripts/build-image.sh -D no-lm75 ~/openbmc-lab/build
scripts/boot-bmc.sh -M ast2600-evb ~/openbmc-lab/build/evb-no-lm75.static.mtd -- tools/sensor-path 42.3
```

溫度還是讀得到：dbus-sensors 發現 kernel 沒有這個裝置，就照 JSON 寫的型號自己加了一個。加上 `-e none`，讓它不認得這塊板子，裝置才真的不見。

## 用自己寫的驅動讀溫度

`learn-lm75/` 是自己寫的 hwmon 驅動，做成 module 放進 image。`-D learn-lm75` 編出來的 image，device tree 指定用它，不用 kernel 內建的 `lm75`。不想自己編，就從 [Actions 的 Step 14 build](https://github.com/poyilee1030/learn-openbmc/actions/workflows/step14-build.yml) 下載 `evb-driver`：

```bash
python3 tests/test_learn_lm75.py       # 溫度換算，在電腦上測，不用開 BMC
scripts/build-image.sh -D learn-lm75 ~/openbmc-lab/build
scripts/boot-bmc.sh -M ast2600-evb ~/openbmc-lab/build/evb-learn-lm75.static.mtd -- tools/sensor-path 42.3
```

讀到的和內建的驅動一樣：QEMU 說 42.296，其他三層都是 42 度，因為這顆晶片 0.5 度一格。

## 開自己的板子

`learn-board` 是自己的 machine，在 [`meta-learn-board`](meta-learn-board)：有自己的設定和 device tree，前面做的計數器、感測器、FRU 和驅動都在裡面。不想自己編，就從 [Actions 的 Step 15 build](https://github.com/poyilee1030/learn-openbmc/actions/workflows/step15-build.yml) 下載 `learn-board`：

```bash
scripts/build-image.sh -B ~/openbmc-lab/build
scripts/boot-bmc.sh -M ast2600-evb ~/openbmc-lab/build/learn-board.static.mtd -- tools/sensor-path 42.3
scripts/accept-step15.sh -s 15 qemu-system-arm ~/openbmc-lab/build   # 是不是自己的板子，約三分鐘
```

不用腳本、照 OpenBMC 的老方法編，寫在 [`meta-learn-board/README.md`](meta-learn-board/README.md)。真的板子還要做哪些事，見[移植筆記](docs/porting.md)。

## 找出當掉的是哪一行

BMC 上的程式當掉時，會留下 core dump。`-g` 在編 image 時另外留一份除錯資訊，`crash-trace` 從開著的 BMC 拿回最後一次當掉的，核對是同一次編的，再請 gdb 指出檔案和行號。`-D crash` 是故意有 bug 的那一個，拿來練習。不想自己編，就從 [Actions 的 Step 16 build](https://github.com/poyilee1030/learn-openbmc/actions/workflows/step16-build.yml) 下載 `learn-board`：

```bash
sudo apt install qemu-system-arm sshpass gdb-multiarch zstd
scripts/build-image.sh -g -B ~/openbmc-lab/build
scripts/build-image.sh -g -B -D crash ~/openbmc-lab/build
scripts/accept-step16.sh qemu-system-arm ~/openbmc-lab/build     # 讓它真的當掉，看指到的對不對，約七分鐘
```

BMC 開著的時候，任何一支程式當掉都可以看：

```bash
tools/crash-trace -d ~/openbmc-lab/build/learn-board.debug.tar.zst        # 加 -i 會開一個設定好的 gdb
```

## 在自己的電腦上先跑一次 PR 的檢查

每個 PR 都會跑同一組檢查：排版、每一支測試、編開機計數器、開一台 BMC（[`verify-roadmap.yml`](.github/workflows/verify-roadmap.yml)）。推上去之前可以先自己跑。測試：

```bash
sudo apt install git g++ meson pkg-config libgtest-dev python3-yaml gdb gdb-multiarch \
    zstd sshpass squashfs-tools
scripts/run-tests.sh                              # 每一支；給檔名就只跑那幾支，-n 10 是連跑十次
```

開機計數器放進 BMC 之後好不好，不用重編 image。先只編那一支，再開一台 BMC，換上它，重開機。image 是上一節的 `learn-board`：

```bash
sudo apt install g++-arm-linux-gnueabihf libsystemd-dev nlohmann-json3-dev python3-mako python3-inflection \
    python3-jsonschema qemu-system-arm ipmitool curl
scripts/cross-build.sh
BMC_MACHINE=ast2600-evb scripts/verify-boot.sh qemu-system-arm \
    ~/openbmc-lab/build/learn-board.static.mtd build-bmc/boot-counter
```

用 OpenBMC 官方 CI 的 Docker 流程測開機計數器。第一次要編很多函式庫，硬碟要有 20 GB：

```bash
sudo apt install python3-sh        # Docker 也要先裝好，而且自己的帳號能用
scripts/docker-unit-test.sh ~/openbmc-lab/docker-ci
```

## 準備送給上游的 patch

[`upstream/bmcweb`](upstream/bmcweb) 有兩個 patch，修正 bmcweb 停掉 `Settings` 時整頁回 500 的 bug。**還沒有簽名，也沒有送出去。**看它們今天還能不能送：

```bash
scripts/accept-step18.sh -q ~/openbmc-lab/step18      # 約半分鐘
```

拿掉 `-q` 會再跑官方的 Docker 流程，兩個 commit 要好幾個小時，4 核心的機器就用到 22 GB 記憶體。記憶體加 swap 不夠的話，整台電腦可能會停住，改到 [Actions 的 Step 18](https://github.com/poyilee1030/learn-openbmc/actions/workflows/step18.yml) 按 **Run workflow**。

自己編改之前和改之後的 bmcweb，在同一台 BMC 上比。要先照「自己編 image」編過 Romulus：

```bash
U=~/openbmc-lab/upstream/bmcweb
git clone https://github.com/openbmc/bmcweb $U
scripts/build-bmcweb.sh ~/openbmc-lab/build $U ~/openbmc-lab/bmcweb-before
git -C $U -c user.name="Your Name" -c user.email=you@example.com am "$PWD"/upstream/bmcweb/*.patch
scripts/build-bmcweb.sh ~/openbmc-lab/build $U ~/openbmc-lab/bmcweb-after
scripts/compare-bmcweb.sh qemu-system-arm ~/openbmc-lab/build/romulus.static.mtd \
    ~/openbmc-lab/bmcweb-before ~/openbmc-lab/bmcweb-after
```

不用帳號，看 OpenBMC 的 Gerrit 上誰正在改同一個檔案、reviewer 說過什麼：

```bash
upstream/gerrit-mirror open bmcweb redfish-core/lib/systems.hpp getStopBootOnFault
upstream/gerrit-mirror comments bmcweb 80098
```

要送出去的話，簽名和推上去的步驟在 [docs/step18.html](docs/step18.html) 的 18.7。
