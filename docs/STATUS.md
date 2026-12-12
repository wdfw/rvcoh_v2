# RVCOH v2 狀態

最後更新：2026-12-12

## 目前狀態

- 將本地 v2 專案匯入 `chore/import-rvcoh-v2` 分支，保留原版提交歷史。
- 主程式位於 `src/`；入口為 `python -B -m src.main`。
- Launcher 與模擬器均使用 pygame，預設速度為 100.0 cycles/s。
- README、使用方法、指令與架構說明，以及目前介面截圖已更新。
- 上傳範圍遵照 `.gitignore`；包含 experiment 的腳本、測資、設定與既有輸出結果。工具鏈、虛擬環境、編譯產物、reference 與 docs 的 Python 腳本不納入。
- 本機已驗證 Launcher、速度控制、文件截圖與編譯介面；先前 WSL 實測 Hello World 可編譯、執行並返回 Launcher。
- 部分測試仍依賴本機外部測資或被忽略的輔助腳本，完整測試環境尚未整理為獨立 clone 即可使用。

## 下一步

- 審查 v2 匯入分支，再決定是否透過 PR 合併至 main。
- 若需在乾淨環境執行完整測試，另行整理測資與測試輔助腳本的版本控制範圍。
