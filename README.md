# RVCOH v2

RVCOH v2是RISC-V多核心視覺化模擬器，支援RV32IMA指令集與Cache一致性模擬。

軟體提供程式編譯、模擬參數設定及圖形化執行介面，用於觀察指令執行、記憶體存取與多Hart之間的資料共享。輸入格式包括C、組合語言與ELF，隨附單Hart及多Hart範例程式。

![RVCOH v2執行畫面](docs/images/hello-code.png)

## 功能

- 支援1～4個Hart，以及單步、連續執行與暫停控制。
- 提供No cache、Cache、MSI、MESI與MOESI五種模擬模式。
- 可設定Hart數量、Cache配置、記憶體容量與存取延遲。
- 顯示原始碼、指令、暫存器、Cache、Bus與記憶體狀態。
- 提供各Hart獨立的Terminal輸入與輸出紀錄。
- 依模擬設定產生系統架構圖與延遲標示。

## 圖形介面

### Launcher

Launcher提供程式選擇、模擬參數設定、編譯與啟動功能。編譯訊息顯示於Build log，模擬設定以YAML檔案載入與儲存。

![Launcher的程式與設定介面](docs/images/launcher-compiler.png)

### 執行檢視

模擬器顯示各Hart的執行狀態，並提供Code、Assembly、Cache、Bus、IMEM與DMEM檢視。執行階段與各Hart的存取位置以顏色區分。

- Space逐cycle前進，Enter執行／暫停，R重設。
- 切換Code／Assembly，對照原始碼與組合語言。
- Go定位記憶體位址或Cache Set，Follow跟隨目前執行位置。
- 拖曳分隔線調整面板大小，反白複製畫面中的文字。

上方畫面為矩陣乘法範例，顯示原始碼位置、暫存器、Cache與DMEM內容。共享資料範例則用於觀察不同模式下的多Hart存取行為。

### Terminal

Terminal顯示程式的輸入與輸出紀錄。下拉選單列出等待輸入的Hart，選定對象後按Enter送出文字。紀錄以各Hart的代表色顯示。

下列畫面使用`input`範例，各Hart分別讀取數字與姓名。

![Terminal的多Hart輸入選擇與紀錄](docs/images/input-terminal.png)

## 安裝

需要Python3.10以上與圖形桌面。以下以WSL的Ubuntu環境為例，使用WSLg顯示視窗。

```bash
sudo apt update
sudo apt install -y python3-pip
sudo apt install -y python3-tk
sudo apt install -y gcc-riscv64-unknown-elf
sudo apt install -y binutils-riscv64-unknown-elf
sudo apt install -y picolibc-riscv64-unknown-elf
```

在專案根目錄安裝Python套件：

```bash
python3 -m pip install --user -r requirements.txt
```

套件安裝遇到問題時，請見[安裝說明](docs/usage.md#python套件安裝)。

## 開始使用

在專案根目錄啟動：

```bash
python3 -B -m src.main
```

以下以Hello World範例說明啟動流程：

| Launcher欄位 | 選擇位置 |
| --- | --- |
| Program | `example/hello_world/main.c` |
| Config | `example/hello_world/config.yaml` |
| Build folder | `example/hello_world/build` |

1. 按Browse選擇上述檔案與資料夾。
2. 依[工具設定](docs/usage.md#2-編譯與執行)確認Compiler路徑。
3. 按Compile，完成後按Run開啟模擬器。
4. 按Enter執行，切到Terminal查看`Hello world`。

修改程式後先重新Compile，再Run。Program也可選擇小寫`.s`組合語言或既有`.elf`檔。

## 範例程式

| 範例 | 內容 |
| --- | --- |
| [hello_world](example/hello_world/main.c) | 編譯、執行與文字輸出 |
| [matmul](example/matmul/main.c) | 追蹤迴圈、矩陣資料與Cache存取 |
| [shared_data](example/shared_data/main.c) | 觀察多Hart更新共享資料 |
| [input](example/input/main.c) | 向不同Hart輸入數字與姓名 |
| [asm_input](example/asm_input/main.s) | 直接執行組合語言，輸入文字並回顯 |

每個範例都附有Config，載入步驟見[範例說明](example/README.md)。

## 文件

- [使用指南](docs/usage.md)：完整設定、面板操作與鍵盤控制。
- [支援指令](docs/instructions.md)：指令語法、行為與ECALL參數。
