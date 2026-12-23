# RVCOH v2使用說明

- [選擇程式與Config](#1-選擇程式與config)
- [編譯與執行](#2-編譯與執行)
- [設定系統](#3-設定系統)
- [觀察執行過程](#4-觀察執行過程)
- [Terminal與多Hart輸入](#5-terminal與多hart輸入)
- [鍵盤、滑鼠與關閉](#6-鍵盤滑鼠與關閉)

## 啟動

初次使用請先依[README](../README.md#安裝)安裝環境，再於專案根目錄執行：

```bash
python3 -B -m src.main
```

### Python套件安裝

在專案根目錄直接安裝至目前使用者：

```bash
python3 -m pip install --user -r requirements.txt
```

若Ubuntu顯示`externally-managed-environment`，可明確允許使用者層級安裝：

```bash
python3 -m pip install --user --break-system-packages -r requirements.txt
```

此選項略過系統Python的套件管理限制；使用者套件仍可能影響同帳號執行的其他Python程式。參見[pip安裝選項](https://pip.pypa.io/en/stable/cli/pip_install/#cmdoption-break-system-packages)。

## 1. 選擇程式與Config

![Launcher與Compiler設定](images/usage-launcher-compiler.png)

選擇要執行的Program、對應的Config，以及編譯產物存放的Build folder。

Launcher左側設定系統參數，右側選擇程式、Build folder與編譯工具。拖曳分隔線可調整欄寬及各區高度；Browse開啟檔案或資料夾選擇視窗。

| 欄位 | 用途 |
| --- | --- |
| Program | C原始碼`.c`、組合語言`.s`或既有`.elf` |
| Config | 載入程式對應的YAML設定檔，必填 |
| Build folder | 編譯產物的存放位置；直接Run既有ELF時不需要 |

Hello World使用`example/hello_world/main.c`、`example/hello_world/config.yaml`及`example/hello_world/build`。

1. 在Program按Browse，選擇來源程式或ELF。
2. 在Config file按Browse，選擇該程式對應的`config.yaml`。
3. 編譯C或`.s`時，在Build folder選擇產物存放資料夾。
4. 檢查左側表單，依需要修改Hart數量、記憶體與Cache設定。

> **重點**
>
> Config必須選擇YAML檔。載入後，Compile與Run使用目前表單內容；修改表單不會自動覆寫原Config。需要儲存時按Save Config。

## 2. 編譯與執行

Compiler依安裝位置設定工具路徑。以下為WSL的Ubuntu路徑：

| 欄位 | 路徑 |
| --- | --- |
| Python executable | `python3 -c "import sys; print(sys.executable)"`顯示的路徑 |
| RISC-V GCC | `/usr/bin/riscv64-unknown-elf-gcc` |
| RISC-V objdump | `/usr/bin/riscv64-unknown-elf-objdump` |
| C headers | `/usr/lib/picolibc/riscv64-unknown-elf/include` |
| RV32IM / ILP32 libc.a | `/usr/lib/picolibc/riscv64-unknown-elf/lib/rv32im/ilp32/libc.a` |
| Copyright file | `/usr/share/doc/picolibc-riscv64-unknown-elf/copyright`，可留空 |

C程式需要[Picolibc](https://packages.ubuntu.com/noble/picolibc-riscv64-unknown-elf)；`.s`程式使用自己的`_start`，不需要C函式庫。直接Run既有ELF時不需要設定編譯工具。

1. 按Compile，等待Build log顯示編譯完成。
2. 若出現Compile failed，按OK返回Launcher，依Build log中的訊息修正後重新Compile。
3. 按Run載入ELF並開啟模擬器。
4. 在頂端模式選單選擇No cache、Cache、MSI、MESI或MOESI。
5. 按Enter開始執行；再次按Enter暫停。按Space則前進一個cycle。
6. 切到Terminal查看輸出。Hello World完成後，頂端顯示Finished。

| Program類型 | Compile | Run |
| --- | --- | --- |
| `.c`／`.s` | 在Build folder產生同名ELF | 執行Build folder中的同名ELF |
| `.elf` | 驗證ELF是否可載入 | 直接執行所選ELF |

> **重點**
>
> Run不會重新編譯。修改來源程式或IMEM／DMEM起始位址後，先Compile再Run。
>
> 模擬模式在開始執行後鎖定。需要更換模式時，按R重設後重新選擇。

![Hello World完成後的Terminal](images/hello-terminal.png)

切到Terminal確認程式輸出。Hello World範例應顯示`Hello world`。

## 3. 設定系統

### System與IMEM

在Config generator切換System或IMEM分頁，修改以下欄位：

| 分頁／欄位 | 操作 |
| --- | --- |
| System／Harts | 下拉選擇1～4個Hart |
| System／Random seed | 輸入整數，設定隨機替換使用的種子 |
| IMEM／Base address | 輸入指令記憶體起始位址，例如`0x00000000` |
| IMEM／Memory size | 輸入指令記憶體容量，例如`64KiB` |

![System設定](images/launcher-system.png)

在System設定Hart數量與Random seed；使用相同種子可重現隨機替換的選擇。

### Cache

1. 切到Cache分頁，輸入Sets、Ways與Cache line size。
2. 查看Capacity顯示的總容量。
3. 設定Lookup latency與Snoop latency。
4. 在Replacement選擇LRU或RANDOM。

| 欄位 | 輸入內容 |
| --- | --- |
| Sets | Set數量，例如`32` |
| Ways | 每個Set的Way數量，例如`2` |
| Cache line size | 每列資料大小，例如`16B` |
| Lookup latency | Cache查找延遲 |
| Snoop latency | 一致性查詢延遲 |
| Replacement | LRU或RANDOM替換策略 |

> **注意**
>
> Capacity為唯讀，依`Sets × Ways × Cache line size`自動計算。例如`32 × 2 × 16B = 1KiB`。
>
> Sets、Ways與Cache line size使用2的次方；Cache line size至少4B。

![Cache幾何與延遲設定](images/launcher-cache.png)

修改Sets、Ways或Cache line size後，查看Capacity確認總容量；此欄位自動計算，不需手動輸入。

### Bus

切到Bus分頁，分別輸入Request latency與Response latency。前者設定請求送出的延遲，後者設定資料或完成確認回傳的延遲。

![Bus的Request與Response設定](images/launcher-bus.png)

分別設定請求送出與回應返回所需的cycle，觀察傳輸延遲對執行的影響。

### DMEM與Instructions

在DMEM分頁設定以下欄位：

| 欄位 | 操作 |
| --- | --- |
| Base address | 輸入資料記憶體起始位址，例如`0x80000000` |
| Memory size | 輸入資料記憶體容量，例如`64KiB` |
| Read latency／Write latency | 分別設定讀取與寫入延遲 |
| Stack per Hart | 設定每個Hart的Stack大小，例如`4KiB` |

在Instructions分頁找到指令名稱，修改對應的Execute延遲。

![DMEM容量、讀寫延遲與Stack設定](images/launcher-dmem.png)

使用Read latency與Write latency分別調整DMEM讀取、寫入所需的cycle。

> **注意**
>
> 容量可輸入`16B`、`1KiB`、`1MiB`或`2^10`。延遲使用0以上整數，單位為模擬cycle。

### Show layout

1. 在Launcher完成參數設定後，按Show layout。
2. 在新視窗查看系統架構與節點、連線上的cycle標示。
3. 向下捲動查看Cache位址區段；也可使用方向鍵或Page Up／Page Down。
4. 按Esc或關閉該視窗，返回Launcher。

![系統架構與Cache位址區段](images/system-layout.png)

沿連線查看Hart、Cache、Bus與記憶體之間的資料流及cycle；下方可查看Cache位址各區段的位元數。

修改Config後，再次按Show layout更新預覽。

### 設定的載入與儲存

| 操作／檔案 | 行為 |
| --- | --- |
| Load Config | 載入YAML中的模擬參數 |
| Save Config | 儲存目前模擬參數 |
| Defaults | 恢復預設模擬參數 |

> **重點**
>
> Defaults保留Program、Config、Build folder與Compiler路徑，只恢復模擬參數。

Launcher會保留有效設定供下次啟動使用。若要為不同程式保留各自的參數，使用Save Config另存YAML，再以Load Config切換。

## 4. 觀察執行過程

1. 點選左側Hart分頁，或按1～4切換H0～H3。
2. 在上方查看Hart狀態，下方查看該Hart的Cache與Code。
3. 在右側切換BUS、IMEM、DMEM或Terminal。
4. 點選要操作的面板，再使用方向鍵或滑鼠滾輪捲動。面板下方列出可用操作。

![矩陣乘法的Hart、Cache、Code與DMEM](images/usage-hello-code.png)

查看Cache存取資訊，將Address拆出的Tag／Set／Offset與下方命中位置對照；圖中綠底表示Hit。

Hart面板顯示PC、指令、暫存器與目前階段。Fetch、Decode、Execute、Memory access、Write-back使用不同顏色；等待時顯示事件及剩餘cycle。

Cache列出Set、Way、Tag、狀態、Updated與資料。Updated是該列最後改變的cycle；Hit使用綠底，Miss使用紅底。存取資訊下方會拆出Address、Tag、Set與Offset。

| Cache操作 | 功能 |
| --- | --- |
| V | 切換全部列／有效列 |
| T | 切換Tag／Line address顯示 |
| Home | 恢復跟隨目前Cache存取位置 |
| Set與Go | 將指定Set移到面板頂端 |

BUS面板用於查看進行中的傳輸與等待。上下鍵逐列捲動，左右鍵翻頁。

### Code與Assembly

點選Code面板後，按Shift+C切換原始碼與Assembly。上下鍵捲動、左右鍵翻頁，Home恢復跟隨所選Hart的程式位置。

![Code切換為Assembly](images/hello-assembly-dmem.png)

點選Code面板後按Shift+C，將原始碼切換為Assembly；再次按下可切回。

### IMEM與DMEM

IMEM列出指令位址與Assembly，目前PC所在列以Hart代表色標示。多個Hart位於同一列時，背景水平分割為多種顏色。

![IMEM的Assembly、Follow與Address定位](images/imem.png)

依Hart代表色找到各核心目前PC所在的指令列，對照多Hart的執行位置。

DMEM列出資料位址、內容與符號名稱。讀寫中的位置使用Hart代表色，寫入使資料改變時加上黃框。DMEM顯示記憶體內容；尚未寫回的資料請看Cache。

### 定位與Follow

| 面板 | Go欄位 | Home恢復跟隨的位置 |
| --- | --- | --- |
| Cache | Set編號，十進位或`0x`前綴 | 目前Cache存取的Set |
| IMEM | 十六進位Address | 所選Hart的PC |
| DMEM | 十六進位Address | 所選Hart最近的DMEM存取位置 |
| Code／Assembly | — | 所選Hart的程式位置 |

1. 在IMEM／DMEM的Address欄輸入十六進位位址，例如`80000460`；或在Cache的Set欄輸入編號，例如`7`。
2. 按Go，目標會移到面板最上方。
3. 若格式錯誤或目標不存在，查看Go右側訊息並修改輸入。

> **操作提示**
>
> 手動捲動或Go會停止Follow。點選該面板後按Home，即可恢復跟隨。
>
> Code、IMEM與DMEM以`follow: H0`等標籤顯示目前跟隨的Hart。

## 5. Terminal與多Hart輸入

使用`example/input/main.c`與同目錄的Config，Compile後Run，再切到Terminal。

![多Hart輸入選擇與回顯](images/usage-input-terminal.png)

先選擇正在等待輸入的Hart，再於下方輸入文字並按Enter，將內容送給該Hart。

1. 下拉選單列出正在等待輸入的Hart，選擇要回覆的對象。
2. 輸入數字，例如`42`，按Enter。
3. 程式詢問姓名時，再輸入`Alice`並送出。
4. 切換其他Hart，輸入各自的資料。

每個Hart的輸入獨立。送出的文字會以`>`標示新增至紀錄；後續輸入輸出接在下一行。文字顏色對應Hart，紀錄包含Hart編號與cycle。

> **重點**
>
> 輸入前先確認Hart下拉選單的對象。游標位於輸入欄時，Enter送出文字，不切換執行／暫停；Esc離開輸入欄。

若模擬器目前暫停，送出文字後先按Esc離開輸入欄，再按Enter或Space繼續執行。Terminal的End移到最新紀錄，Home移到最早紀錄。

若要使用Assembly，改選`example/asm_input/main.s`與同目錄的Config。它使用`ecall`讀取文字並回顯，副檔名固定為小寫`.s`。

## 6. 鍵盤、滑鼠與關閉

| 操作 | 功能 |
| --- | --- |
| Space／長按Space | 單步／連續前進 |
| Enter | 執行／暫停；輸入欄取得焦點時送出輸入 |
| R | 重設執行與輸出 |
| +／− | 調整速度，也可直接輸入頂端cycles/s |
| Tab、1～4 | 切換Hart；1～4對應H0～H3 |
| ↑／↓、←／→ | 捲動、翻頁；長按連續移動 |
| Home | 恢復目前面板的Follow；Terminal移到最早紀錄 |
| End | Terminal移到最新紀錄 |
| Shift+C | Code／Assembly切換 |
| V | Cache只顯示有效列／顯示全部 |
| T | Cache的Tag／Line address切換 |
| Esc／Q | 返回Launcher；有開啟的輸入或選單時先離開該操作 |
| 主視窗× | 關閉整個程式 |

拖曳分隔線可調整面板；拖曳文字可反白選取。右鍵選單順序為Cut、Copy、Paste，不可用的項目顯示淺灰。輸入欄支援Ctrl+A、Ctrl+X、Ctrl+C、Ctrl+V；一般顯示文字可選取並複製。

> **重點**
>
> Esc／Q返回Launcher；主視窗右上角×關閉整個程式。
>
> 關閉Show layout或檔案選擇視窗，只會關閉該子視窗。

更多程式請見[範例](../example/README.md)，指令列表請見[支援指令](instructions.md)。
