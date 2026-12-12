# v2 實驗

目前保留 **RQ6：正確性驗證**，案例與執行工具位於 [rq6_correctness/](rq6_correctness/README.md)。

## 測試內容

| 案例 | Harts | 驗證重點 |
| --- | --- | --- |
| 01～10 | 1 | C 程式計算與 stdout，從 Hello World 到 Sudoku |
| 11～20 | 2～4 | 共享／私有資料、Cache 一致性、寫入失效與所有權轉移 |
| 21～30 | 3～4 | 多階段 shared／unshared 工作負載與 atomic 操作 |

每個案例包含 native 的 `main.c`、RISC-V 的 `main_risc.c`、`config.yaml`，以及 `build/`、`bin/`、`output/`。

單 Hart 案例比較 native 與模擬器的 stdout；多 Hart 案例執行 Cache（無 coherence）、MSI、MESI、MOESI，依案例檢查輸出與 Cache 狀態。

## 執行

在 WSL 的專案根目錄執行：

```bash
python -B -m experiment.rq6_correctness.run experiment/rq6_correctness/01_hello_world
```

或進入實驗資料夾：

```bash
cd experiment/rq6_correctness
python -B run.py 01_hello_world
```

將案例名稱換成其他資料夾即可。工具使用 Python 3、native GCC、RISC-V GCC／objdump 與 Picolibc；可透過 `--cc`、`--riscv-cc`、`--objdump`、`--picolibc` 指定路徑。

重跑會覆寫該案例的編譯產物與輸出。完整案例清單、四種模式的輸出與驗證規則見 [RQ6 說明](rq6_correctness/README.md)。
