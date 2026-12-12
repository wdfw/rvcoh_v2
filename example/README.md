# UI 範例

每個資料夾是一個案例，`main.c` 是原始碼，`config.yaml` 是案例設定，`build/` 是 UI 的輸出位置。

| 案例 | Harts | 內容 |
| --- | --- | --- |
| `hello_world` | 1 | 標準 C 的 Hello World |
| `matmul` | 1 | 3 × 3 矩陣乘法，觀察 Cache 資料存取 |
| `shared_data` | 2 | 兩個 Hart 輪流更新共享資料，各執行 8 輪 |

## 使用方式

在專案根目錄執行 `python -B -m src.main`，於 Launcher 設定：

- Program：`example/<案例>/main.c`
- Config：`example/<案例>/config.yaml`
- Output folder：`example/<案例>/build`

案例設定已填入上表的 Harts 數，其餘參數沿用 UI 預設設定；載入後可在 Config 分頁調整。

按 **Compile** 後，`build/` 會包含 ELF、組語、反組譯與生成的 runtime 檔案。案例的 `config.yaml` 留在原處；Run 使用目前表單設定，需要另存時按 Save YAML。再按 **Run** 開啟模擬器，選擇 Cache 模式並執行。Shared data 可選 MSI、MESI 或 MOESI 觀察一致性行為。

`build/` 的產物不納入版本控制。

## 預期 stdout

### hello_world

```text
Hello world
```

### matmul

```text
30 24 18
84 69 54
138 114 90
```

### shared_data

由 Hart 0 輸出：

```text
count=16 total=24 checksum=136 turn=0
```
