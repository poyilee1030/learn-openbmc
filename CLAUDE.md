# learn-openbmc

照 [ROADMAP.md](ROADMAP.md) 一步一步學 OpenBMC。一個 step = 一個分支 `step-N` = 一個 PR，標題 `step-N: <一句話>`。

## 做一個 step

1. 先讀 ROADMAP 那一步的內容和驗收標準，再讀 `docs/baseline.md` 的數據和踩過的坑。
2. 先寫會失敗的測試，再實作。
3. 用 `scripts/accept-stepNN.sh` 驗收，和 `docs/baseline.md` 的容差比。
4. 更新 ROADMAP 的打勾、`docs/baseline.md` 和 README 的進度。
5. 教學頁是 `docs/stepNN.html`，目錄是 `docs/index.html`。合併後把節錄釘在合併 commit，之後不回頭改舊的頁。
6. 範圍外的發現寫進 ROADMAP 的「後續清單」，不順手修。

用 merge commit 合併。

## 指令（在 repo 根目錄執行）

```bash
python3 tests/test_boot_bmc.py                       # 單元測試，不需要 QEMU 和 image
python3 tests/test_accept_step01.py                  # 驗收腳本自己的測試
scripts/boot-bmc.sh IMAGE                            # 開一台 BMC
scripts/accept-step01.sh qemu-system-arm IMAGE       # Step 1 驗收，約 15 分鐘
```

## 慣例

- 結束碼：0 = 通過，1 = 沒通過，2 = 用法或環境有問題。
- 文件、註解用繁體中文，commit 標題用英文。
- 腳本要過 `shellcheck`。
- image 和 QEMU 執行檔不進 repo。
- `.github/workflows/build-image.yml` 一改就會開始編好幾個小時的 image，不要順手改。
