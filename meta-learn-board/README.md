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

接著在 `conf/local.conf` 寫上自己的 `SIGNING_KEY`，再執行 `bitbake obmc-phosphor-image`。
