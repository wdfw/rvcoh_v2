# RVCOH v2使用說明

- [選擇程式與Config](#1-選擇程式與config)
- [編譯與執行](#2-編譯與執行)
- [設定系統](#3-設定系統)
- [觀察執行過程](#4-觀察執行過程)
  - [頂端狀態與顏色](#頂端狀態與顏色)
  - [Hart欄位與階段](#hart欄位與階段)
  - [事件與等待資訊](#事件與等待資訊)
  - [Cache欄位與狀態](#cache欄位與狀態)
  - [BUS傳輸與等待](#bus傳輸與等待)
  - [Code與Assembly](#code與assembly)
  - [IMEM與DMEM](#imem與dmem)
  - [定位與Follow](#定位與follow)
- [Terminal與多Hart輸入](#5-terminal與多hart輸入)
- [鍵盤、滑鼠與關閉](#6-鍵盤滑鼠與關閉)

## 啟動

初次使用請先依[README](../README.md#安裝)安裝環境，再於專案根目錄執行：

```bash
python3 -B -m src.main
```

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

Launcher右上角顯示目前工作狀態：

| 狀態 | 意義與操作 |
| --- | --- |
| `READY` | 可選擇程式、設定參數或開始編譯；不表示程式已編譯 |
| `CHOOSING FILE` | 檔案或資料夾選擇視窗已開啟；選擇項目或取消後返回 |
| `COMPILING` | 正在編譯，等待Build log顯示結果 |
| `BUILD READY` | 編譯或ELF驗證成功，可按Run |
| `BUILD FAILED` | 編譯或ELF驗證失敗，查看錯誤視窗及Build log後修正 |

`Config required`表示尚未選擇Config；`Config load failed`表示設定檔載入失敗；`File dialog failed`與`System layout failed`分別表示檔案選擇或架構預覽無法開啟。依視窗中的詳細訊息修正路徑或設定後重試。

> **重點**
>
> Run不會重新編譯。修改來源程式或IMEM／DMEM起始位址後，先Compile再Run。
>
> 模擬模式在開始執行後鎖定。需要更換模式時，按R重設後重新選擇。

![Hello World完成後的Terminal](images/hello-terminal.png)

切到Terminal確認程式輸出。Hello World範例應顯示`Hello world`。

## 3. 設定系統

容量使用B、KiB、MiB或2的次方寫法，例如`16B`、`64KiB`、`1MiB`、`2^10`；延遲以模擬cycle為單位。

### System與IMEM

| 分頁／欄位 | 用途 | 範例 | 限制 |
| --- | --- | --- | --- |
| System／Harts | 同時執行的Hart數量 | `2` | 介面支援1～4 |
| System／Random seed | 重現隨機替換的選擇 | `0` | 0以上整數 |
| IMEM／Base address | 指令記憶體起始位址 | `0x00000000` | 非負、4B對齊；整段記憶體須位於32-bit位址範圍內 |
| IMEM／Memory size | 指令記憶體容量 | `16KiB` | 2的次方、至少4B，且能容納程式指令 |

![System設定](images/launcher-system.png)

Harts設定核心數量；Random seed設定隨機選擇的種子。

### Cache

| 欄位 | 用途 | 範例 | 限制 |
| --- | --- | --- | --- |
| Sets | Set數量 | `32` | 2的次方，至少1 |
| Ways | 每個Set的Way數量 | `2` | 2的次方，至少1 |
| Cache line size | 每條line的資料大小 | `16B` | 2的次方，至少4B |
| Capacity | 顯示Sets×Ways×Cache line size的資料容量 | `32 × 2 × 16B = 1KiB` | 唯讀，自動計算 |
| Lookup latency | 本地Cache查找延遲 | `1` | 0以上整數 |
| Snoop latency | Cache一致性查詢延遲 | `1` | 0以上整數 |
| Replacement | 選擇被替換的Way | `LRU` | LRU或RANDOM |

![Cache幾何與延遲設定](images/launcher-cache.png)

Capacity顯示由Sets、Ways與Cache line size計算出的總容量。

### Bus

| 欄位 | 用途 | 範例 | 限制 |
| --- | --- | --- | --- |
| Request latency | 傳送請求或控制訊息所需的cycle | `1` | 0以上整數 |
| Response latency | 回傳資料或完成確認所需的cycle | `0` | 0以上整數 |

![Bus的Request與Response設定](images/launcher-bus.png)

Request latency與Response latency分別設定送出請求及回傳回應的延遲。

### DMEM與Instructions

| 分頁／欄位 | 用途 | 範例 | 限制 |
| --- | --- | --- | --- |
| DMEM／Base address | 資料記憶體起始位址 | `0x80000000` | 非負，整段須位於32-bit位址範圍內；啟用Cache時起點須對齊line大小 |
| DMEM／Memory size | 資料記憶體容量 | `64KiB` | 正數且為2的次方；起點＋容量須16B對齊；啟用Cache時容量須為line大小的整數倍 |
| DMEM／Read latency | 每次讀取或LR的延遲 | `20` | 0以上整數 |
| DMEM／Write latency | 每次寫入或SC的延遲 | `20` | 0以上整數 |
| DMEM／Stack per Hart | 每個Hart的私有Stack容量 | `1KiB` | 正數且為16B的整數倍；所有Stack與程式資料須能放入DMEM |
| Instructions／指令名稱 | 該指令的Execute延遲 | `ADD = 1`、`MUL = 3` | 0以上整數 |

![DMEM容量、讀寫延遲與Stack設定](images/launcher-dmem.png)

Read latency與Write latency分別設定DMEM讀取和寫入的延遲；AMO延遲為兩者相加。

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

### 頂端狀態與顏色

| 欄位／狀態 | 意義 |
| --- | --- |
| `Cycle` | 目前模擬cycle，使用十進位；不是電腦經過的秒數 |
| `Running` | 持續推進模擬；按Enter暫停 |
| `Paused` | 不自動推進；按Space單步或Enter繼續 |
| `Finished` | 所有Hart已結束，不代表每個exit_code都是0；按R重設後可重新執行 |
| `cycles/s` | 每秒預計推進的模擬cycle，可直接輸入或用+／−調整，範圍為0.1～1000.0；不會修改元件的延遲設定 |
| `[locked]` | 已開始執行，模式不能直接切換；按R重設後解鎖 |
| `Input waiting (Terminal): H0, ...` | 列出的Hart正在等待輸入；切到Terminal回覆。它可與Running或Paused同時出現 |
| 紅色錯誤訊息 | 執行已因錯誤停止；依訊息檢查程式、存取位址或cycle上限，修正後重設或重新載入 |

模式選單決定記憶體存取方式與Cache可出現的狀態：

| 模式 | 行為 | Cache的`st`欄位 |
| --- | --- | --- |
| `No cache` | Hart經Bus直接存取DMEM；Cache面板顯示`L1 D$: none`與`Hart -> Bus -> DMEM` | 無Cache列 |
| `Cache` | 各Hart有私有Cache，但不維持彼此的一致性；多Hart共享資料可能讀到舊副本 | `-`、`V`、`VD` |
| `MSI` | 維持修改、共享與無效狀態 | `M`、`S`、`I` |
| `MESI` | 在MSI之外增加獨占且乾淨的副本 | `M`、`E`、`S`、`I` |
| `MOESI` | 再增加持有髒共享資料的擁有者 | `M`、`O`、`E`、`S`、`I` |

Hart代表色固定為H0黃色、H1藍色、H2綠色、H3紫色，用於分頁、IMEM／DMEM存取位置與Terminal文字。階段文字和Cache狀態另有各自的顏色，不代表Hart編號。

### Hart欄位與階段

| 欄位 | 意義 |
| --- | --- |
| `HART n` | 目前查看的Hart編號 |
| `PC` | 指令位址，使用十六進位 |
| `current:` | 目前正在處理的指令 |
| `next:` | 尚未開始處理的下一條指令；`not a valid instruction`表示該位置無法解碼 |
| `last:` | Hart結束前處理的最後一條指令 |
| `zero`、`ra`、`sp`等 | 32個整數暫存器的ABI名稱，值以32-bit十六進位顯示；黃色文字表示此cycle有變化 |
| `Ready for next instruction` | 目前沒有執行中的指令工作，可繼續前進 |
| `exit_code` | 程式結束碼；0通常表示正常完成，其他值由程式定義 |

暫存器名稱對應：`zero=x0`、`ra=x1`、`sp=x2`、`gp=x3`、`tp=x4`、`t0～t2=x5～x7`、`s0～s1=x8～x9`、`a0～a7=x10～x17`、`s2～s11=x18～x27`、`t3～t6=x28～x31`。`zero`固定為0，`s0`也可用作frame pointer。

| 階段 | 下方縮寫／顏色 | 意義 |
| --- | --- | --- |
| `IDLE` | 階段列未選中／亮青色標題 | 尚未開始或剛完成一條指令 |
| `FETCH` | `FETCH`／藍色 | 從IMEM取得指令 |
| `DECODE` | `DECODE`／紫色 | 解碼操作與運算元 |
| `EXECUTE` | `EXEC`／黃色 | 計算結果並等待該指令設定的Execute延遲 |
| `MEMORY_ACCESS` | `MEM`／綠色 | 進行資料存取或I/O；Cache、Bus、DMEM與輸入等待都可能停留在此階段 |
| `WRITE_BACK` | `WB`／橙色 | 更新暫存器、PC及指令結果；不是將Cache資料寫回DMEM |
| `EXITED` | 階段列未選中／灰色標題 | 該Hart已結束，查看exit_code；其他Hart仍可繼續執行 |

每個Hart依序處理指令；五階段標示不代表同一Hart同時執行五條指令。零延遲的階段可能在同一cycle內完成，單步時不一定逐一停留。

### 事件與等待資訊

Hart與Cache的狀態列使用`元件 / 操作`表示當前工作，而不是重複顯示指令名稱。例如`sw`發生Cache miss時，會先出現`MEMORY / READ`以讀入整條Cache line。

| 元件 | 表示的工作 |
| --- | --- |
| `CPU` | 指令執行與Execute延遲 |
| `CACHE` | Cache查找或對其他Cache進行一致性查詢 |
| `BUS` | 傳輸請求、回應或等待一致性資源 |
| `MEMORY` | 記憶體讀取、寫入或原子操作 |
| `STDIN` | Hart面板的輸入等待；其他事件顯示位置可能標為`CONSOLE` |

| 操作 | 意義 |
| --- | --- |
| `EXECUTE` | 執行指令並等待設定延遲 |
| `READ` | 讀取；可能是單次CPU存取或整條Cache line回填 |
| `WRITE` | 寫入；可能是程式寫入或髒Cache line寫回 |
| `ATOMIC` | 不可分割的讀取、修改與寫入 |
| `LR` | Load-reserved，讀取並建立保留條件 |
| `SC` | Store-conditional，檢查保留條件並嘗試寫入；看到SC不代表寫入一定成功 |
| `BUSRD` | BusRd，取得可讀的Cache line |
| `BUSRDX` | BusRdX，取得資料及獨占寫入權 |
| `BUSUPGR` | BusUpgr，已有資料，只取得獨占寫入權 |
| `WAIT` | 等待資源或輸入，尚不能完成目前工作 |

`CACHE / BUSRD`等組合表示一致性查詢；`BUS / BUSRD`等組合表示Bus傳輸。BUS面板的`via`使用原交易名稱`BusRd`、`BusRdX`或`BusUpgr`。

| 時間／位址欄位 | 意義 |
| --- | --- |
| `address` | 當前事件的位址；CPU執行時為指令位址，記憶體操作時為存取起點 |
| `start` | 此事件開始的模擬cycle |
| `delay` | 此事件設定的延遲cycle數 |
| `remaining` | 此事件尚需等待的cycle；不是整條指令或整筆交易的剩餘時間 |
| `STDIN / WAIT input in Terminal` | 程式已要求輸入，但尚無可讀資料 |
| `Wait event start=... delay=1` | 目前這一次輸入等待檢查；未收到輸入時會持續產生下一次等待，不表示1cycle後一定收到輸入 |

### Cache欄位與狀態

標題`H0 L1 D$ 1024 Byte / 16 Byte / 2-way`依序表示Hart、私有L1資料Cache、資料容量、Cache line大小與每Set的Way數量。容量不含Tag及狀態資訊。

| 欄位 | 格式與意義 |
| --- | --- |
| `LRU`／`RANDOM` | 替換策略：優先替換最近最少使用的Way，或隨機選擇Way |
| `n valid` | 整個Cache目前有效的line數，不是Set數 |
| `filter:all`／`filter:valid` | 顯示全部列／有效列；剛變成無效的列在變化當cycle仍會保留，方便觀察 |
| `follow: Hn`／`follow: off` | 自動跟隨指定Hart的Cache事件／手動停留在目前位置 |
| `target` | 當前目標Cache line的起始位址，十六進位 |
| `add` | 用來拆分Tag／Set／Offset的存取位址，十六進位；沒有目標時以固定寬度的`-`顯示 |
| `Tag` | 位址的高位識別值，十六進位；用來比對所選Set內的各Way |
| `Set`／`set` | Set索引，十進位，範圍為0到Sets−1 |
| `Offset` | line內的byte位置，十進位，範圍為0到line大小−1 |
| `way` | 此Set內的儲存位置編號，十進位，範圍為0到Ways−1 |
| `tag`／`line` | 儲存的Tag／該line對應的記憶體起始位址，皆為十六進位；按T切換 |
| `st` | 該列的有效、髒資料或一致性狀態，見下表 |
| `Updated` | 該列Tag、有效性、髒資料狀態、一致性狀態或資料最後改變的cycle，十進位；尚無更新紀錄時顯示`-` |
| `data` | 每組8位十六進位數字代表4B，以little-endian解讀；不是每組只有1B |
| 列尾符號名稱 | 該line涵蓋的ELF符號，例如變數名稱；空間足夠時顯示 |
| `--------` | 無效列未顯示Tag或資料，不代表內容為0；剛失效的當cycle可能仍顯示舊值供比較 |
| `...` | 尚有資料或文字超出可見範圍，可加寬面板查看 |
| `above`／`below`與`changed` | 可見範圍上方／下方還有多少列，以及其中多少列在此cycle改變 |

Way不是位址中的bit欄位。位址先選Set，再比對其所有有效Way的Tag；命中時選出相符Way，miss時使用空Way或依替換策略選擇位置。對齊4B的word存取，其Offset最低2bits為0，但Cache line大於4B時仍可能有Offset 4、8、12等值。

#### 存取狀態

| 狀態 | 意義 | 畫面標示 |
| --- | --- | --- |
| `IDLE` | 沒有一般Cache讀寫正在處理；不代表Cache是空的，也不代表Hart已停止 | 狀態文字為亮青色；無目標時不標Set |
| `HIT` | 已找到資料，且具備所需的存取權限 | 狀態文字與目標Set背景為綠色 |
| `MISS` | 尚未取得所需line，可能正在等待替換、髒資料寫回或回填 | 狀態文字與目標Set背景為紅色 |
| `UPGRADE` | 資料已存在，但需要取得寫入權限 | 狀態文字為橙色，目標Set使用灰色背景 |

目前背景標示的是整個目標Set，不是每個Way都命中。實際命中的Way要查看有效狀態與相符Tag。黃色外框另表示該列在此cycle發生變化，可能與背景色同時出現。

讀取命中但內容、Tag與狀態都沒變時，`Updated`不會更新；它不是「最後存取時間」。原子操作或其他Hart造成的變化，也不一定伴隨本Hart的HIT／MISS標示。

#### `st`的全部狀態

| 顯示 | 名稱／顏色 | 適用模式 | 意義 |
| --- | --- | --- | --- |
| `I` | Invalid／灰色 | MSI、MESI、MOESI | 此line無效，不能用來滿足讀寫 |
| `S` | Shared／綠色 | MSI、MESI、MOESI | 共享可讀副本，寫入前需取得權限；不保證此刻一定有其他副本 |
| `E` | Exclusive／紫色 | MESI、MOESI | 唯一有效且乾淨的副本，內容與DMEM一致；本地寫入可轉為M |
| `M` | Modified／紅色 | MSI、MESI、MOESI | 唯一有效且已修改的副本，DMEM可能尚未更新 |
| `O` | Owned／橙色 | MOESI | 負責髒共享資料的擁有者；其他Hart可有S副本，DMEM可能仍是舊值 |
| `-` | Invalid／灰色 | Cache，無一致性 | 此line無效 |
| `V` | Valid／綠色 | Cache，無一致性 | 有效且未標為dirty；不保證與其他Hart的私有Cache一致 |
| `VD` | Valid + Dirty／紅色 | Cache，無一致性 | 有效且已修改，需要寫回DMEM |
| `I!`／`-!` | 剛失效 | 對應上述模式 | `!`表示此cycle有變化且目前無效，不是額外的一致性狀態 |

MSI／MESI的S副本與DMEM一致；MOESI若有O擁有者，S副本可共享O提供的新資料，而DMEM仍保留舊值。不要只看S就判定記憶體已同步。

常見變化：新line讀入時，MSI為S；MESI／MOESI在沒有其他副本時可為E，有共享副本時為S。寫入後為M；其他Hart取得獨占寫入權時，本地副本會變成I。其他Hart讀取M資料時，MSI／MESI會寫回並轉S，MOESI可轉O並繼續保留髒資料。重設後所有line無效。

| Cache操作 | 功能 |
| --- | --- |
| V | 切換全部列／有效列 |
| T | 切換Tag／Line address顯示 |
| Home | 恢復跟隨目前Cache存取位置 |
| Set與Go | 將指定Set移到面板頂端 |

### BUS傳輸與等待

BUS列出進行中的傳輸、記憶體工作及資源等待；上下鍵逐列捲動，左右鍵翻頁。

| 欄位／狀態 | 意義 |
| --- | --- |
| `Concurrent / MSI`、`MESI`或`MOESI` | 使用該一致性協定；可有多筆進行中的交易，資源衝突仍須等待 |
| `Concurrent / No coherence` | 沒有Cache一致性處理，對應No cache或Cache模式 |
| `Idle (no Bus / DMEM request)` | 目前沒有此面板列出的Bus／DMEM工作，不表示所有Hart已停止 |
| `Hn`與`元件 / 操作` | 交易所屬Hart及目前階段，操作名稱見「事件與等待資訊」 |
| `address` | 目前事件處理的位址；寫回舊line時可能不同於原請求位址 |
| `via BusRd / BusRdX / BusUpgr @ ...` | 這筆工作最近的Bus交易種類及位址 |
| `request read / write / ... @ ...` | 尚無已記錄的Bus傳輸時，顯示Cache原始請求 |
| `No timed Bus transfer` | 沒有可顯示的計時Bus傳輸，不表示沒有記憶體操作 |
| `start`、`delay`、`remaining` | 當前事件開始時間、延遲與剩餘cycle，不是整筆交易的總時間 |
| `WAIT coherence line` | 所需Cache line正被其他一致性交易占用 |
| `WAIT DMEM range lock` | 所需DMEM範圍目前無法取得，須等待既有存取或鎖定解除 |
| `waiting since ... (n cycles)` | 這段連續資源等待開始的cycle及已等待時間 |
| `Retry each cycle; finish unknown` | 每cycle重試，解除等待的時間尚未確定；與固定delay的傳輸不同 |
| `now H0:I H1:S ...` | 該位址目前在各Hart Cache中的一致性狀態；I表示沒有有效副本，其他字母同Cache的st表 |
| `Reserved lines: n`與位址列表 | 一致性交易目前占用的line數與起始位址；不是LR／SC的保留條件，也不等於交易數 |

`BusRd`取得可讀資料，`BusRdX`取得資料並使其他副本失效，`BusUpgr`使其他副本失效以取得寫入權，本身不搬移整條line資料。等待、查詢、傳輸與DMEM操作是不同階段，依當前顯示逐步觀察。

### Code與Assembly

點選Code面板後，按Shift+C切換原始碼與Assembly。上下鍵捲動、左右鍵翻頁，Home恢復跟隨所選Hart的程式位置。

![Code切換為Assembly](images/hello-assembly-dmem.png)

點選Code面板後按Shift+C，將原始碼切換為Assembly；再次按下可切回。

| 欄位／提示 | 意義與操作 |
| --- | --- |
| `Code`／`Assembly` | 原始碼／反組譯視圖，按Shift+C切換 |
| `follow: Hn`／`follow: off` | 跟隨該Hart的程式位置／停留在手動捲動的位置 |
| `檔名:行號` | 原始碼位置；左側數字為十進位行號，不是指令位址 |
| `>`與反白列 | 目前顯示的原始碼位置；Assembly中則是該Hart的PC位置 |
| `PC`與Assembly左側位址 | 十六進位指令位址，每條RV32指令占4B |
| `no dwarf` | ELF沒有原始碼行號資訊；改看Assembly，或用帶除錯資訊的ELF重新載入 |
| `no source mapping` | ELF有行號資訊，但目前PC沒有對應的原始碼位置 |
| `source unavailable` | 有對應檔名與行號，但找不到或無法讀取原始碼檔案 |
| `line out of range` | 對應行號超出目前檔案範圍；確認來源檔與編譯的ELF一致 |
| `outside executable ELF segment` | PC不在已載入ELF的可執行區段中 |
| `(unreadable)` | 無法讀取該位置的指令資料 |
| `.word 0x... (unsupported)` | 可讀取32-bit資料，但不是目前支援的指令編碼 |

進入沒有可讀原始碼的函式或函式庫時，Code會保留該Hart最後可讀的位置，並顯示目前的提示訊息。此時留下的`>`不代表PC仍停在舊行；查看PC或切到Assembly確認目前指令。這些來源顯示提示本身不會停止模擬。

### IMEM與DMEM

IMEM列出指令位址與Assembly，目前PC所在列以Hart代表色標示。多個Hart位於同一列時，背景水平分割為多種顏色。

![IMEM的Assembly、Follow與Address定位](images/imem.png)

依Hart代表色找到各核心目前PC所在的指令列，對照多Hart的執行位置。

DMEM列出資料位址、內容與符號名稱。讀寫中的位置使用Hart代表色，寫入使資料改變時加上黃框。DMEM顯示記憶體內容；尚未寫回的資料請看Cache。

| 面板／欄位 | 意義 |
| --- | --- |
| IMEM／`H0`～`H3` | 各Hart的代表色；同一列有多個PC時，背景水平分割顯示各Hart顏色 |
| IMEM／`Block 起點 - 終點` | ELF可執行區段的位址範圍，使用十六進位，終點包含在範圍內 |
| IMEM／指令列 | 十六進位位址、Assembly與可用的`<符號名稱>`；不是列出全部配置的IMEM空間 |
| IMEM／`No executable ELF blocks` | 沒有可顯示的ELF可執行區段 |
| DMEM／`Address` | 此列4B word的起始位址，十六進位，相鄰列相差4 |
| DMEM／`DMEM` | 此word目前儲存的值，8位十六進位、little-endian解讀；全0是實際內容，不是無效標記 |
| DMEM／`Name` | 此位址對應的ELF符號；沒有符號時留空，不影響存取 |
| `Page a/b` | 目前頁碼／總頁數，十進位；調整面板大小後每頁列數及總頁數可能改變 |
| `follow: Hn`／`follow: off` | 跟隨所選Hart的PC或DMEM存取位置／保持手動瀏覽位置 |

Assembly的`(unreadable)`與`(unsupported)`在IMEM中意義相同，見上方說明。

#### DMEM的顏色與存取範圍

| 顯示 | 意義 |
| --- | --- |
| Hart色背景 | 此word與正在進行的DMEM讀取、寫入、AMO、LR或SC範圍重疊；顏色本身不區分讀或寫 |
| 同列多色 | 多個Hart的進行中存取涵蓋同一word |
| 黃色外框 | 此cycle的寫入使該word至少一個byte改變；寫入相同內容不會標為變更 |
| 沒有背景色 | 目前沒有進行中的DMEM存取涵蓋此列；不表示從未存取過 |

DMEM標示的是實際傳輸範圍，不是只標CPU指令的那個word。Cache line為16B時，一次回填或寫回涵蓋4列；32B時涵蓋8列。即使是`sw`，write miss也可能先讀入整條line，再修改Cache中的4B，因此會看到`MEMORY / READ`與4列反白。

單純Cache hit不一定存取DMEM，因此DMEM不一定反白或移動Follow。其他Hart的髒資料寫回時，背景色依寫回資料的Hart標示，可能不同於發起讀取的Hart。零cycle的存取可在畫面更新前完成，因此不保證能看到持續的存取底色。

### 定位與Follow

| 面板 | Go欄位 | Home恢復跟隨的位置 |
| --- | --- | --- |
| Cache | Set編號，僅限十進位 | 目前Cache存取的Set |
| IMEM | 十六進位Address | 所選Hart的PC |
| DMEM | 十六進位Address | 所選Hart最近的DMEM存取位置 |
| Code／Assembly | — | 所選Hart的程式位置 |

1. 在IMEM／DMEM的Address欄輸入十六進位位址，例如`80000460`；或在Cache的Set欄輸入十進位編號，例如`7`，不使用`0x`前綴。
2. 按Go，目標會移到面板最上方。
3. 若格式錯誤或目標不存在，搜尋框上方的操作提示列會暫時改為錯誤訊息；修改輸入後恢復操作提示。

> **操作提示**
>
> 手動捲動或Go會停止Follow。點選該面板後按Home，即可恢復跟隨。
>
> Cache、Code、IMEM與DMEM以`follow: H0`等標籤顯示目前跟隨的Hart。

Go是定位，不是文字搜尋。IMEM將輸入位址對齊到所屬的4B指令列，DMEM將位址定位到包含它的4B word。Cache定位Set時會切回`filter:all`，讓該Set的所有Way都能顯示。

| 搜尋框上方訊息 | 處理方式 |
| --- | --- |
| `Invalid hex address` | IMEM／DMEM請輸入十六進位位址，可加`0x`前綴；不要輸入正負號或其他文字 |
| `Invalid decimal set` | Cache只接受十進位Set編號，不接受`0x`、`0b`等前綴 |
| `Set must be 0..n` | Set超出範圍，改輸入0到顯示上限之間的編號 |
| `Address not in executable IMEM` | 位址不在ELF可執行區段；改用指令所在位址 |
| `Address outside DMEM` | 位址超出DMEM配置範圍；檢查起始位址與容量 |

錯誤時保持原本位置；修正輸入後再次按Go。Home恢復自動跟隨，將目標帶回可見範圍，不保證固定在第一列。

## 5. Terminal與多Hart輸入

使用`example/input/main.c`與同目錄的Config，Compile後Run，再切到Terminal。

![多Hart輸入選擇與回顯](images/usage-input-terminal.png)

先選擇正在等待輸入的Hart，再於下方輸入文字並按Enter，將內容送給該Hart。

1. 下拉選單列出正在等待輸入的Hart，選擇要回覆的對象。
2. 輸入數字，例如`42`，按Enter。
3. 程式詢問姓名時，再輸入`Alice`並送出。
4. 切換其他Hart，輸入各自的資料。

每個Hart的輸入獨立。送出的文字會以`>`標示新增至紀錄；後續輸入輸出接在下一行。文字顏色對應Hart，紀錄包含Hart編號與cycle。

### Terminal欄位與狀態

| 欄位／顯示 | 意義與操作 |
| --- | --- |
| `[Hart n / Cycle c] 文字` | 程式輸出；n是來源Hart，c是該行最近收到輸出的模擬cycle |
| `[Hart n / Cycle c] > 文字` | 使用者送出的輸入回顯；c是送出時的模擬cycle，不代表程式已處理完畢 |
| `No messages yet` | 尚無輸入輸出紀錄，不表示程式已停止 |
| `No Hart waiting` | 沒有Hart正在等待輸入，輸入欄與Enter呈灰色且不可送出 |
| `Hn` | 目前選擇的輸入對象；只有一個Hart等待時自動選定，多個時使用下拉選單切換，不採隨機分配 |
| `Click to type...` | 輸入欄尚未取得焦點，點選後輸入 |
| 輸入欄黃色外框與游標 | 正在編輯；鍵盤輸入送到此欄，不觸發模擬器快捷鍵 |
| `Enter`按鈕 | 將目前文字加上換行送給所選Hart，清空輸入欄並新增回顯紀錄 |

送出空白輸入欄也會傳送一個換行，不代表EOF；介面不提供EOF按鈕。每次最多輸入4096個字元。切換仍在等待的Hart時，各自尚未送出的草稿會保留；送出後，程式仍須繼續執行才能讀取資料。

輸出提示不一定帶換行，因此同一Hart的連續輸出可能接在同一行；送出輸入後，回顯獨立成行，之後的輸出從新行開始。顏色表示Hart，不表示成功或失敗。

Terminal預設跟隨最新紀錄；手動捲動後停止跟隨，按End恢復，Home移到最早紀錄。按R重設會清除輸入輸出紀錄及未送出的草稿。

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
| 1～4 | 切換Hart，對應H0～H3 |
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
