# meta-learn-board

自己的 machine `learn-board`，在 QEMU 的 `ast2600-evb` 上跑。

- 一塊板子才有的東西放這裡：machine 的設定、device tree、開機時的順序
- 換一塊板子也用得到的放在旁邊的 [`meta-learn`](../meta-learn)：開機計數器、溫度驅動、Redfish 的欄位、感測器的設定

最簡單的編法是 repo 根目錄的 `scripts/build-image.sh -B 目錄`。照 OpenBMC 的老方法也可以，repo 要放在 openbmc 裡面，名稱是 `meta-learn-openbmc`：

```bash
git clone https://github.com/openbmc/openbmc && cd openbmc
git clone https://github.com/poyilee1030/learn-openbmc meta-learn-openbmc
git checkout "$(cat meta-learn-openbmc/image/openbmc.commit)"
. setup learn-board
```

接著：

1. **Ubuntu 24.04 要先放行 bitbake。** 不然會停在 `User namespaces are not usable by BitBake`。下面只放行這一份 openbmc，其他程式照樣擋住，但還是會改到這台電腦的安全設定，別人管理的電腦要先問過。另開一個終端機，在 openbmc 的目錄執行：

   ```bash
   sed "s|@OPENBMC@|$PWD|" meta-learn-openbmc/image/bitbake.apparmor | sudo tee /etc/apparmor.d/openbmc-bitbake
   sudo apparmor_parser -r /etc/apparmor.d/openbmc-bitbake
   ```

2. **準備自己的私鑰，** 寫在 `conf/local.conf` 的 `SIGNING_KEY`。那個檔案的最後有指令和說明。
3. 執行 `bitbake obmc-phosphor-image`。第一次要好幾個小時，OpenBMC 的文件建議準備 200 GB 的硬碟，腳本會邊編邊清，只要 50 GB 左右。編好的在 `tmp/deploy/images/learn-board/obmc-phosphor-image-learn-board.static.mtd`。

要裝哪些套件、怎麼還原安全設定，見 [Step 6 的教學頁](../docs/step06.html)的 6.2。
