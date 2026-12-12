# RVCOH v2：RISC-V 多核心 Cache Coherence 模擬器

RVCOH v2 是用於學習與觀察多核心記憶體行為的 RISC-V 模擬器。C 程式經 GCC 編譯為 RV32IMA ELF，由多個 Hart 執行；每個 Hart 可配置 private L1 data cache，透過 snooping bus 與共用 DMEM 互動。

專案將指令執行、Cache 存取、coherence 與記憶體等待呈現在同一個逐 cycle 畫面，讓使用者能調整參數、切換協定，觀察 shared data 的可見性與狀態變化。

Launcher 與模擬器介面統一使用 pygame。

- [安裝](#安裝)
- [使用方法與 UI 操作](docs/usage.md)
- [支援指令：種類、意義與行為](docs/instructions.md)
- [與原版的架構／參數差異](docs/architecture-differences.md)

## 主要功能

- **多 Hart 執行**：RV32 整數、乘除法與 atomic 操作；UI 可設定 1～4 個 Hart。
- **五種記憶體模式**：No cache、Cache（無 coherence）、MSI、MESI、MOESI。
- **可設定的 L1 Cache**：容量、line size、associativity，以及 LRU／RANDOM 替換策略。
- **分階段延遲**：指令 Execute、Cache lookup／snoop、Bus request／response、DMEM read／write 分別設定。
- **C 編譯整合**：Launcher 呼叫獨立編譯工具，連結 Picolibc；可生成 linker、startup 與 stdout 轉接程式。
- **執行觀測**：暫存器、Cache、BUS、DMEM、C 原始碼／Assembly 與 stdout Terminal。
- **互動控制**：單步、連續執行、暫停、Reset，以及可調整的 cycles/s 上限。

![RVCOH v2：Hello World 執行完成與 Terminal 輸出](docs/images/hello-terminal.png)

畫面示範 `example/hello_world/main.c`：左側顯示 Hart、Cache 與程式碼，右側 Terminal 顯示 `Hello world`。完整設定與操作步驟見使用文件。

## 架構概念

程式經 **C → 組語 → ELF** 建置，再由 Loader 載入 IMEM／DMEM。System 推進全域 cycle，各 Hart 依序執行自己的指令，並在存取元件時等待其事件完成。

資料存取依模式走不同路徑：

| 模式 | 資料路徑與行為 |
| --- | --- |
| No cache | Hart → Bus → DMEM，仍計算存取延遲 |
| Cache | Hart → private Cache → Bus → DMEM，不維護其他 Hart 的副本一致性 |
| MSI／MESI／MOESI | Hart → Coherent Cache → Snoop Bus → DMEM，必要時由其他 Cache 提供資料或失效副本 |

Bus 允許不同請求重疊處理，衝突的 coherence line 透過 reservation 等待。UI 以唯讀方式觀察元件狀態，各元件延遲可獨立調整。

## 執行環境

| 項目 | 用途 |
| --- | --- |
| Python 3.10+ | 模擬核心、Launcher 與編譯腳本 |
| 圖形桌面 | pygame Launcher 與模擬器；WSL 需可用的圖形環境 |
| `requirements.txt` | pyelftools、PyYAML、pygame-ce |
| RISC-V GCC／objdump | 編譯 C 與輸出反組譯；只載入現成 ELF 時不需要 |
| Picolibc headers／RV32IM ILP32 `libc.a` | 標準 C 函式庫；編譯時由外部指定 |

工具鏈路徑可在 Launcher 調整。Python、GCC 與標準庫使用同一作業環境。

## 安裝

以下使用本機已安裝的 Python 3，編譯工具安裝指令以 Ubuntu 為例。

### 1. 安裝 Python 套件

在專案根目錄，直接將套件安裝到目前使用的 Python 環境：

```bash
python -m pip install -r requirements.txt
```

這會安裝模擬器需要的 pyelftools、PyYAML 與 pygame-ce。

檢查套件：

```bash
python -c "import elftools, yaml, pygame; print('Python dependencies OK')"
```

### 2. 安裝 RISC-V 編譯工具與 Picolibc

要從 C 編譯範例時，安裝：

```bash
sudo apt update
sudo apt install -y gcc-riscv64-unknown-elf binutils-riscv64-unknown-elf picolibc-riscv64-unknown-elf
riscv64-unknown-elf-gcc --version
riscv64-unknown-elf-objdump --version
```

Ubuntu 的 Picolibc 套件提供標頭與 RV32IM／ILP32 標準庫，安裝路徑可查 [Ubuntu 套件檔案清單](https://packages.ubuntu.com/jammy/all/picolibc-riscv64-unknown-elf/filelist)。只執行既有 ELF 時可略過這一步。

### 3. 啟動並填入工具路徑

在專案根目錄執行：

```bash
python -B -m src.main
```

依上述 Ubuntu 安裝方式，在 Launcher 的 **Compiler** 填入：

| 欄位 | 值 |
| --- | --- |
| Python executable | `python -c "import sys; print(sys.executable)"` 顯示的路徑 |
| RISC-V GCC | `/usr/bin/riscv64-unknown-elf-gcc` |
| RISC-V objdump | `/usr/bin/riscv64-unknown-elf-objdump` |
| C headers | `/usr/lib/picolibc/riscv64-unknown-elf/include` |
| RV32IM / ILP32 libc.a | `/usr/lib/picolibc/riscv64-unknown-elf/lib/rv32im/ilp32/libc.a` |
| Linker script | 留空，自動產生 |
| Startup assembly | 留空，自動產生 |
| Copyright file | 選填：`/usr/share/doc/picolibc-riscv64-unknown-elf/copyright` |

本 README 截圖使用專案內 `.toolchains/picolibc/` 的本機安裝；用 `apt` 安裝時，填上表的 `/usr/` 路徑即可。Launcher 會保存最後設定。

完成後依下方 Hello World 範例按 **Compile → Run**，在 Terminal 確認 `Hello world` 輸出。

## 快速開始

在專案根目錄、已安裝套件的 Python 環境中執行：

```bash
python -B -m src.main
```

1. Program 選 `example/hello_world/main.c`，Config 選 `example/hello_world/config.yaml`。
2. Output 指定 `example/hello_world/build`，確認工具鏈後按 **Compile**。
3. 按 **Run** 開模擬視窗；在開始前選擇 Cache／coherence 模式。
4. 用 `Space` 單步、`Enter` 執行／暫停、`R` 重設，觀察各面板。

Compile 產生 RISC-V 裸機 ELF，Run 將既有 ELF 載入模擬器。

透過 Launcher 設定工具路徑與參數，再按 **Compile → Run**。完整操作、產物與按鍵詳見 [使用方法](docs/usage.md)。

[example/](example/README.md) 提供 Hello World、矩陣乘法與雙 Hart shared data。每個案例包含 `main.c`、`config.yaml` 與 `build/`；在 Launcher 載入該案例的程式與設定，將 Output folder 設為其 `build/`。

## Launcher 怎麼設定

啟動後先在上方選程式，再到 **Compiler** 確認工具鏈、到 **Config** 確認模擬參數。第一次使用建議依下面順序設定；之後啟動會帶入上次保存的設定，不必每次重填。

![Launcher：程式、輸出資料夾與 Compiler 工具鏈](docs/images/launcher-compiler.png)

圖中上方是 Program／Config／Output，中間是 Compiler，底部是 Build log 與 Compile／Run。畫面以 `example/hello_world/main.c` 示範填寫方式。

### 1. Program、Config 與 Output

| 欄位 | 編譯並執行 C | 直接執行既有 ELF |
| --- | --- | --- |
| Program | 必填，選 `.c` | 必填，選 `.elf` |
| Config | 選填，選與程式相符的 YAML；留空則使用目前表單 | 選填，但表單的記憶體配置必須與 ELF 相符 |
| Output folder | 必填，指定編譯產物資料夾 | 按 Run 時可留空 |

Hello World 範例填入：

```text
Program:       example/hello_world/main.c
Config:        example/hello_world/config.yaml
Output folder: example/hello_world/build
```

可按 Browse 選檔或資料夾。載入 Config 後可繼續調整表單，Compile／Run 使用目前表單值。Config 留空時保留目前參數；按 Defaults 還原預設。

### 2. Compiler：編譯 C 才需要

| 欄位 | 必填？ | 說明／本機範例 |
| --- | --- | --- |
| Python executable | 是 | 執行編譯腳本，例如 `/usr/bin/python` |
| RISC-V GCC | 是 | 例如 `/usr/bin/riscv64-unknown-elf-gcc` |
| RISC-V objdump | 是 | 例如 `/usr/bin/riscv64-unknown-elf-objdump`，產生反組譯 |
| C headers | 是 | Picolibc 的 include **目錄** |
| RV32IM / ILP32 libc.a | 是 | 對應 ABI 的 `libc.a` 檔案 |
| Linker script | 否 | 空白時依 Config 的 IMEM／DMEM base 產生 `link.ld` |
| Startup assembly | 否 | 空白時產生 `crt0.S`，負責呼叫 main 與 exit |
| Copyright file | 否 | 有填才複製授權檔 |

目前本機 Picolibc 路徑範例：

```text
C headers:
/mnt/d/RISC Emulator/rvoch-v2/.toolchains/picolibc/usr/lib/picolibc/riscv64-unknown-elf/include

libc.a:
/mnt/d/RISC Emulator/rvoch-v2/.toolchains/picolibc/usr/lib/picolibc/riscv64-unknown-elf/lib/rv32im/ilp32/libc.a
```

依安裝位置填入路徑。GCC 在 WSL 時，從 WSL 啟動 Launcher 並使用 WSL 路徑。直接開啟 `.elf` 時可略過 Compiler 欄位。

![Compiler 向下捲動：選填的 linker、startup 與 copyright](docs/images/launcher-runtime.png)

Compiler 內容可向下捲動。上圖將 Linker script 與 Startup assembly 留空，表示交由編譯器產生；Copyright file 可填也可留空。

### 3. Config：執行前要確認什麼

| 分頁 | 需要確認的設定 |
| --- | --- |
| System | Hello World 設為 1 Hart |
| IMEM | Base address 與程式連結位址一致，容量足夠放指令 |
| DMEM | Base address、資料容量、每 Hart stack；read／write latency |
| Cache | 容量、line size、associativity；lookup／snoop latency；replacement 與 seed |
| Bus | request／response latency |
| Instructions | 每條指令的 Execute latency；一般入門可先沿用預設 |

![Config 的 System 分頁：Hello World 使用 1 Hart](docs/images/launcher-system.png)

載入範例的 `config.yaml` 後，Harts 已設為 1。

![Config 的 Cache 分頁：容量、line、way 與 lookup／snoop 延遲](docs/images/launcher-cache.png)

Cache 圖中 `1KiB / 16B / 2-way` 對應 32 個 sets。Lookup 與 Snoop 分別設定本地存取與一致性查詢的延遲，此範例均為 0。

![Config 的 Bus 分頁：request 與 response 延遲](docs/images/launcher-bus.png)

Bus 的 Request latency 是請求送達時間，Response latency 是資料或完成確認的回傳時間。此範例分別設為 1 與 0。

![Config 的 DMEM 分頁：base、容量、read／write 延遲與 stack](docs/images/launcher-dmem.png)

DMEM 的 base address、容量與 stack 應配合程式布局。此範例的 base 為 `0x80000000`、容量為 `64KiB`、每 Hart stack 為 `1KiB`；Read／Write latency 均為 20。

容量可填 `16B`、`1KiB`、`2^4` 等格式；延遲單位是模擬 cycles。新程式可先沿用預設 IMEM `0x00000000`／DMEM `0x80000000`，並讓 compiler 生成 linker。已有 ELF 或自訂 linker 時，依其記憶體布局設定 base。

進入模擬器後、開始執行前，用頂端模式選單選擇 No cache、Cache、MSI、MESI 或 MOESI。

Load YAML 載入參數，Save YAML 另存目前設定。Defaults 只重設 `config:`，不改程式與工具鏈路徑。啟動時讀 `last_settings.yaml`；若要硬體參考延遲，可載入 `src/ui/config/real_settings.yaml`，但仍需自行確認 Hart 數與記憶體需求。

### 4. 按 Compile，再按 Run

- **Compile**：編譯 C，成功後在 Output 產生 ELF、組語、map 與 disasm，但不啟動模擬器。錯誤會跳出訊息，詳細內容可看 Build log。
- **Run**：使用目前 Config 開啟現有 ELF。Program 若是 `main.c`，會讀取 Output 下的 `main.elf`；找不到時先 Compile。修改 C 後也必須重新 Compile。
- 關閉模擬視窗後回到 Launcher，可繼續改設定。修改記憶體 base 等連結配置時，需重新編譯相符的 ELF；調整延遲通常只需再次 Run。

Hello World 編譯後會在 `example/hello_world/build/` 產生 `main.elf` 等編譯產物；案例的 `config.yaml` 留在原處。按 Run，再按 `Enter` 執行，右側切換 **Terminal** 即可看到 `Hello world`；頂端顯示 **Finished** 代表程式結束。完整操作與截圖見 [使用方法](docs/usage.md)。

## 專案結構

```text
src/
  main.py       UI 啟動入口
  cpu/          Hart、指令解碼／執行與 stdout
  cache/        Cache、替換策略與 coherence 協定
  bus/          一般 Bus 與 snooping bus
  memory/       IMEM、DMEM 與 ELF 載入
  core/         事件與共用資料模型
  config/       參數型別、解析與驗證
  system.py     元件連接與全域 cycle 推進
  compiler/     C 編譯及 runtime 檔案產生
  ui/           Launcher、模擬視窗與 UI 設定
tests/          開發驗證、整合測試與測試設定
docs/           使用文件、概念比較與截圖
example/        UI 範例，每個案例含 main.c、config.yaml 與 build/ 輸出目錄
testcase/       可供 UI 載入的案例原始碼與設定
```

`output/` 存放編譯產物，`.toolchains/` 存放本機工具鏈，`experiment/` 與 `reference/` 存放實驗與參考資料；這些目錄由 `.gitignore` 排除。

本機實驗目錄保留 RQ6 正確性驗證，包含 30 組單 Hart 與多 Hart 案例，與 UI 主程式分開維護。部分整合測試仍使用外部 ELF 測資，可由 `RVCOH_TEST_PROGRAMS` 指定位置，應用程式本身不依賴該測試路徑。

## 設定管理

模擬參數採 YAML。UI 的預設與最後設定存於 `src/ui/config/`；Defaults 只還原 `config:`，保留程式、輸出及工具鏈路徑。`real_settings.yaml` 提供延遲參考值，推導方式記錄在檔案註解中。

## 原版與延伸閱讀

本專案延伸自 [RVCOH](https://github.com/jackson8994/rvcoh)。本 README 的專案介紹與入門結構參考原版 GitHub `main` 的 [README（dd3b3b8）](https://github.com/jackson8994/rvcoh/blob/dd3b3b8a3ea501385666d3c3205ffedaeafd7b79/README.md)，功能與指令則依 v2 實作整理，不直接沿用原版的套件名稱或啟動方式。

- 想開始使用：[使用方法](docs/usage.md)
- 想了解設計變化：[架構與參數差異](docs/architecture-differences.md)
