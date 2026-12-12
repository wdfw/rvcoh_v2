# RVCOH v2 使用方法

本文件對應目前 `src/` 的 Launcher 與模擬器。操作路徑為：選擇 C／ELF → 設定參數 → Compile（C 才需要）→ Run → 觀察執行。

架構與原版差異另見 [架構與參數差異](architecture-differences.md)。

各指令的語法、分類與執行行為見 [支援指令](instructions.md)。

## 1. 啟動

首次使用先依 [README 安裝步驟](../README.md#安裝) 安裝 Python 套件與編譯工具。

在 WSL 的專案根目錄執行：

```bash
cd "/mnt/d/RISC Emulator/rvoch-v2"
python -B -m src.main
```

需要 Python 3.10 以上、圖形桌面，以及根目錄 `requirements.txt` 所列套件。直接執行 `python -m pip install -r requirements.txt` 安裝 Python 套件；Launcher 與模擬器都使用 pygame。

編譯 C 另外需要 RISC-V GCC、objdump 與 Picolibc；直接開啟既有 ELF 可略過編譯工具鏈。UI 的 Python、GCC 與標準庫使用同一作業環境。

主入口會開啟 Launcher。

## 2. 選擇程式與輸出位置

Launcher 上方有三個欄位：

![Launcher 的 Program／Config／Output 與 Compiler](images/launcher-compiler.png)

本教學使用 `example/hello_world/main.c`，截圖中的路徑採 WSL 格式。

| 欄位 | 用途 |
| --- | --- |
| Program · `.c / .elf` | 要編譯的 C 檔，或已編好的 RISC-V ELF |
| Config · optional YAML | 選填；載入模擬器參數，之後可在表單修改 |
| Output folder | 編譯產物的儲存資料夾 |

在 Launcher 填入此範例的三個路徑：

```text
Program:       example/hello_world/main.c
Config:        example/hello_world/config.yaml
Output folder: example/hello_world/build
```

相對路徑以啟動時的工作目錄為準，也可用 Browse 選擇絕對路徑。此案例使用 **1 Hart**，已在案例的 `config.yaml` 設定。

Browse 會開啟 pygame 選檔面板：雙擊資料夾進入，單擊檔案後按 **Select**；上方路徑欄可直接輸入位置並按 **Go**。選擇 Output 時，可在 Folder 欄填入新資料夾名稱。

![pygame 選檔面板](images/launcher-browse.png)

欄位支援 `Ctrl+A` 全選、`Ctrl+C/X/V` 複製／剪下／貼上，以及 `Tab`／`Shift+Tab` 切換焦點。中間表單可用滾輪、捲軸或 `Page Up/Down` 瀏覽；拖曳 Build log 上方分隔線可調整高度。

範例的 `main.c` 內容如下：

```c
#include <stdio.h>

int main(void)
{
    printf("Hello world\n");
    return 0;
}
```

多 Hart 程式可使用 `int main(int hartid, int num_cores)`，分別接收目前 Hart ID 與 Hart 總數。

## 3. Compiler 設定

| 欄位 | 要填的內容 |
| --- | --- |
| Python executable | 執行編譯腳本的 Python，例如 `/usr/bin/python` |
| RISC-V GCC | 例如 `/usr/bin/riscv64-unknown-elf-gcc`；需能產生 RV32IMA／ILP32 程式 |
| RISC-V objdump | 對應工具鏈的反組譯工具 |
| C headers | Picolibc 的 include 目錄 |
| RV32IM / ILP32 libc.a | 對應 ABI 的標準 C 靜態函式庫檔案 |
| Linker script | 選填；空白時依 IMEM／DMEM base 產生 `link.ld` |
| Startup assembly | 選填；空白時產生 `crt0.S` |
| Copyright file | 選填；有填才將授權檔複製到輸出資料夾 |

預設路徑存於 `src/ui/config/default_settings.yaml`，依安裝位置調整。自訂 linker／startup 須指定存在的檔案；留空則使用生成版本。

![向下捲動 Compiler，設定選填 Runtime 檔案](images/launcher-runtime.png)

Linker 與 Startup 留空會自動產生。Copyright 可以留空；畫面右側捲軸可用來查看被遮住的欄位。

標準庫負責 `printf` 等 C 函式，生成的 `stdio_port.c` 將 stdout 送到模擬器。平台 I/O 目前提供 stdout 與 exit。

## 4. Config 設定

| 分頁 | 主要項目與意義 |
| --- | --- |
| System | Harts：UI 支援 1～4 個 Hart |
| IMEM | 指令記憶體 base address、容量 |
| DMEM | 資料記憶體 base address、容量、read／write latency、每個 Hart 的 stack 大小 |
| Cache | 容量、line size、associativity、lookup／snoop latency、LRU／RANDOM、seed |
| Bus | request／response latency |
| Instructions | 各指令自身的 Execute 延遲；不包含 Cache／Bus／DMEM 等待 |

![System 分頁：Hello World 使用 1 Hart](images/launcher-system.png)

載入 `example/hello_world/config.yaml` 後，System 的 Harts 為 1。

![Cache 分頁](images/launcher-cache.png)

Cache：容量 `1KiB`、line size `16B`、associativity 2，lookup／snoop 延遲均為 0，替換策略為 LRU。

![Bus 分頁](images/launcher-bus.png)

Bus：此範例的 request 為 1、response 為 0；兩者分開輸入，不把 snoop 或 DMEM 延遲重複填入其中。

![DMEM 分頁](images/launcher-dmem.png)

DMEM：此範例的 base 為 `0x80000000`、容量 `64KiB`、read／write 延遲均為 20，每 Hart stack 為 `1KiB`。

容量可寫 `16B`、`1KiB`、`1MiB` 或 `2^4`。Cache 容量、line size、way 必須符合 2 的冪次等幾何限制，line size 至少 4 Byte，且至少容納一個完整 set：

```text
set 數 = capacity_bytes / (line_size_bytes × associativity)
```

IMEM／DMEM 的 base 必須與 ELF 的連結位址一致。修改 base 後，舊 ELF 不會自動搬到新位址；需要重新編譯或使用相符的 linker。DMEM 也要留足靜態資料、標準庫資料與各 Hart 的 stack 空間。

目前延遲欄位如下，單位均為模擬 cycles，接受非負整數：

| 欄位 | 計算的工作 |
| --- | --- |
| `cache.lookup_latency` | 本地 Cache 查詢／存取，hit 與 miss 都支付 |
| `cache.snoop_latency` | Coherence snoop 的查詢與狀態處理；參與 Cache 並行，不乘 Hart 數量 |
| `bus.request_latency` | 請求送達 |
| `bus.response_latency` | 資料或完成確認回傳，包括寫入與 Upgrade 的確認 |
| `dmem.read_latency` | 讀取／LR |
| `dmem.write_latency` | 寫入／SC；AMO 的 DMEM 部分是 read + write |

`instruction.latency` 可逐指令設定 Execute 延遲。SC 失敗也會支付 write 延遲。資源衝突等待另計，BusUpgr 不搬資料、不額外讀取 DMEM。

Cache 模式在模擬器開始執行前選擇，可切換 No cache、Cache（無 coherence）、MSI、MESI 或 MOESI。

### 設定檔、Defaults 與儲存

- `default_settings.yaml`：預設設定，不因一般操作而被覆寫。
- `last_settings.yaml`：啟動時載入的最後設定；首次不存在時由 default 建立。
- Defaults：只還原 default 的 **`config:` 以下內容**，不改 Program、Config 路徑、Output 或工具鏈路徑。
- Load YAML／Save YAML：讀寫模擬器設定；一般案例 YAML 不需要 `paths:`／`config:` 外層。
- YAML 數值先以字串顯示，使用或儲存時才轉型驗證；`0x00000000`、`16B` 不會在載入時擅自改寫。

`real_settings.yaml` 可直接用 Load YAML 載入：lookup／snoop 為 1／1，request／response 為 3／2，DMEM read／write 為 47／47。數值推導與設定依據記錄在 YAML 註解中。載入後依案例調整 Harts 等設定。

## 5. Compile 與 Run

1. 確認程式、工具鏈、Output 與 Config。
2. 按 **Compile**，等待 Build log 顯示完成。失敗會跳訊息視窗，詳細原因留在 log。
3. 按 **Run** 開模擬器；Compile 不會自動執行。

本範例編譯後會產生 `example/hello_world/build/main.elf`，Run 會載入這個 ELF。進入模擬器後按 `Enter` 執行，右側切換 **Terminal**：

![Hello World 執行完成：Terminal 顯示 stdout](images/hello-terminal.png)

頂端顯示 **Finished**，Terminal 顯示：

```text
[Hart 0 / Cycle 992] Hello world
```

這張截圖使用案例提供的設定，於 cycle 992 輸出、cycle 1039 結束。調整延遲或 Cache 設定後，cycle 數也會改變。可在頂端速度欄提高 cycles/s，加快播放。

Program 是 C 時，Run 讀取 `<output>/<來源檔名>.elf`，不會重新編譯。修改 C 後必須再次 Compile；找不到 ELF 時先編譯。

Program 是現成 ELF 時，Run 可直接開啟，不需要工具鏈或 Output。此時表單仍決定模擬設定，請自行選擇相符的 YAML。對現成 ELF 按 Compile 只驗證 ELF，不重編或複製檔案。

以 `main.c` 為例，C 編譯成功後常見產物為：

| 產物 | 用途 |
| --- | --- |
| `main.elf` | 模擬器載入的 RISC-V 裸機程式 |
| `main.s` | C 編譯得到的組語 |
| `main.map` | 連結後的區段與符號配置 |
| `main.disasm` | ELF 的反組譯文字 |
| `link.ld`／`crt0.S` | 未提供自訂檔時產生的連結配置與啟動碼 |
| `stdio_port.c` | 每次編譯重新產生的 stdout 轉接碼 |
| `PICOLIBC_COPYRIGHT` | 有提供授權檔時附帶的檔案 |

自訂 linker／startup 只讀取原路徑，不複製到 Output。Launcher 的 Compile 不複製或輸出 `config.yaml`，Run 使用目前表單設定；要另存設定時按 Save YAML。

## 6. 模擬器畫面與操作

以下畫面使用同一個 Hello World 範例，在 cycle 27、即將執行 `printf` 的位置暫停。可按 `Space` 逐 cycle 前進，觀察程式碼高亮與記憶體狀態。

![Hello World：Hart、Cache、C 原始碼與 DMEM](images/hello-code.png)

左上是 Hart 暫存器與執行狀態；左下是 private L1 Cache；右下的 Code 高亮 `main.c` 第 5 行；右側以 BUS／DMEM／Terminal 分頁切換，圖中選取 DMEM。

點分頁標題是選 page，點內容區是選 cell。鍵盤捲動與數值切換依焦點作用；可拖曳分隔線調整區塊大小。

| 操作 | 效果 |
| --- | --- |
| 頂端模式選單／`P` | 開始前選 No cache、Cache（無 coherence）、MSI、MESI、MOESI；開始後鎖定，Reset 後可重選 |
| `Space` | 前進一個 cycle；長按可持續前進 |
| `Enter` | 連續執行／暫停 |
| `R` | Reset，恢復程式初始狀態與輸出 |
| 速度欄／`+`、`-` | 直接輸入或增減每秒 cycle 上限 |
| `Tab` | 切換 Hart |
| `↑`／`↓` | 捲動目前選取的 Cache／Code／BUS／DMEM／Terminal |
| `←`／`→` | 切換目前區塊的前後頁 |
| Cache／Code 的 `Home` | 回到自動跟隨事件／PC；手動捲動後會停止跟隨 |
| Code 的 `Shift+C` | C 原始碼與 Assembly 切換 |
| DMEM 的 `Home` | 回到資料起始頁 |
| Terminal 的 `Home`／`End` | 最早／最新輸出；End 恢復追蹤最新輸出 |
| `H` | 只切選取 Hart 的 reg value，或 DMEM 的 data；位址、Cache 與 Code 不變 |
| `V`／`T` | Cache 有效 line 篩選／tag 與 line address 顯示切換 |
| `Esc` | 離開模擬視窗，回 Launcher；編輯欄位或選單可能先攔截此鍵 |

播放速度預設 `100.0 cycles/s`，上限可設 `0.1～1000.0`，保留一位小數。增減在大於等於 1 時主要以 1 為單位，低於 1 時以 0.1 為單位；從 1 減少會到 0.9。

頁首固定，不會因先捲動幾列而改變前後頁邊界。各區塊依可見空間決定頁容量；末頁不足不回移補滿。Cache 的左右鍵是翻資料列，不是橫向移動 word。

![Hello World 的 Assembly 與 DMEM：位址、指令與記憶體內容](images/hello-assembly-dmem.png)

Assembly 直接由 IMEM 解碼，顯示位址與指令。Code 若進入沒有原始檔的 libc，會保留上一個可讀位置，並在檔案／行號列說明解析失敗；可用 Shift+C 查看目前 PC 的指令。

DMEM 顯示主記憶體儲存值；dirty 資料在寫回前保留於 Cache。Cache 的 set／way／tag 用於定位 line；MISS 尚未取得資料時標示目標 set。

Terminal 顯示 stdout，前綴 `[Hart x / Cycle n]` 記錄 Hart 與模擬時間。輸出行在換行／exit 時發布，未換行尾段也可顯示；Reset 清除輸出。

事件顯示使用 component 與 `EventOperation`；request／response 延遲分別計算。WAIT 表示資源等待。

## 7. 常見問題

| 狀況 | 檢查方式 |
| --- | --- |
| 沒有圖形畫面 | 確認 WSL 的圖形環境 |
| Compile 找不到工具或 libc | 檢查 Compiler 路徑，尤其 Windows 與 WSL 是否混用 |
| ELF／stack 超出記憶體 | 檢查 base、容量與每 Hart stack；使用相符 linker，必要時重編 |
| `Source file unavailable` | 檢查原始檔位置，或切 Assembly |
| 改完 C，Run 結果沒變 | Run 不重編，先按 Compile |
| 改用無 coherence 後卡住／結果不同 | Shared data 不再自動保持一致；尤其以共享旗標輪流執行的程式可能一直讀到本地舊值 |
