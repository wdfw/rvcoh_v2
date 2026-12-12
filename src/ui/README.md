# 本地編譯啟動視窗

在專案根目錄執行：

```sh
python -B -m src.main
```

入口依序為 `src/main.py` → `src/ui/main.py` → `launcher`。
也可以直接執行 `python -B -m src.ui.main`；兩者開啟相同的 UI。

參考原版 launcher，提供程式／Config／輸出資料夾選擇、設定表單、編譯 log，以及獨立的 Compile 與 Run 按鈕；不使用 Scenario 選單。
主程式只開 launcher，已移除 `--example`；程式與設定由 UI 選擇，不寫死情境。

Launcher 採用淺色分區排版：上方固定程式／設定／輸出路徑，中間為 Compiler／Config，
下方為 Build log 與操作列。Compiler 將必要工具鏈與選填 runtime 檔案分組；
Config 提供欄位名稱、單位與格式提示，Instructions 使用三欄排列。
設定區可使用滾輪／捲軸瀏覽，Tab 焦點會自動捲到對應欄位；拖曳 log 上方分隔線可調整高度。
最小視窗 820×620，Compile／Run 固定於右下，不會隨設定內容一起捲動。
容量欄位支援 `B`、`KiB`、`MiB`、`2^x`：例如 `16B` 與 `2^4` 都是 16 Byte，
`1KiB` 是 1024 Byte；解析後仍檢查 cache 的容量、line size 與 way 限制。
載入 YAML／Defaults／最後設定時，所有 scalar 先讀成字串，直接放進 StringVar，
不先建立 Config，也不在顯示時轉型或重新格式化。只有 Save YAML、Compile、Run
或關閉視窗保存設定時，才依 Config 欄位型別轉換並驗證；無效輸入可先留在表單修正。
例如 `16B` 不會改顯示為 `2^4`，`read_latency: 0x0014` 會顯示 `0x0014`，使用時才轉成整數 20。
Save YAML 與最後設定也保留目前欄位的寫法；只有 YAML 未指定的欄位才使用預設格式。
位址欄位同樣保留 YAML 的寫法（前導零、十六進位字母大小寫或十進位），
例如 `base_address: 0x00000000` 會顯示為 `0x00000000`，不會縮成 `0x0`。
啟動時讀取的是 `last_settings.yaml`，不是 `default_settings.yaml`；若最後設定先前已存成 `0`，
就會照實顯示 `0`。按 Defaults 才會重新載入 default 檔案中的原始寫法。
儲存時位址仍是 YAML 整數，傳入模擬器時也是整數，不改成字串型別。

## 使用方式

1. 選擇 `.c`、Config YAML 和 output folder。Config 可留空，使用表單設定；Browse 選檔或輸入路徑後按 Enter／離開欄位會載入。載入後可繼續改表單，編譯不會重讀同一路徑而蓋掉修改。
2. Compiler 分頁從 UI 設定檔讀取工具鏈。預設檔已填入這台電腦的 WSL Python／GCC／objdump，以及專案內 Picolibc include、RV32IM／ILP32 `libc.a`、copyright；所有路徑仍可修改。
3. Linker、Startup 與 Copyright 選填。前兩者留空會在 output 產生 `link.ld`、`crt0.S`；未指定 linker 時，位址取自 Config 的 IMEM／DMEM `base_address`。
4. Config 分頁可調整 Hart 數量、imem、dmem、cache、bus 和每條指令的 latency；也能 Load／Save YAML。`display`、`max_cycles`、`use_cache` 與 `protocol` 不提供設定欄位，載入與儲存 YAML 時保留其值；`max_cycles: null` 代表無上限。Cache 模式請進入模擬器後，透過頂端選單選擇 `No cache / Cache (no coherence) / MSI / MESI / MOESI`，開始執行後鎖定，Reset 後可重新選擇。
5. Compile 透過外部程序執行 `compiler/compile.py`。成功後驗證 ELF 可載入，不複製或輸出 `config.yaml`，不自動啟動模擬。Run 使用目前表單設定；要另存設定時按 Save YAML。設定驗證、編譯、逾時或產物載入失敗會彈出 `Compile failed`，顯示錯誤摘要；完整輸出保留在 log，失敗後恢復 Compile／Run 按鈕以便重試。
6. Run 只載入現有 ELF，使用當前 Config 表單開啟模擬視窗，關閉後回到表單。Program 選 `.c` 時使用 `<output>/<名稱>.elf`，找不到會提示先 Compile；選 `.elf` 時直接載入，無須 output 或工具鏈設定。Run 不會重新編譯，修改 C 程式後請先按 Compile。

編譯輸出為 `<名稱>.elf`、`.s`、`.map`、`.disasm`，加上需要自動產生的 runtime 檔案；有指定 Copyright 才複製授權檔。自訂 linker／startup 仍使用原路徑，不複製。

也可選現成 `.elf` 直接 Run，不寫入編譯產物；若按 Compile，則沿用原 ELF、僅將 config 寫入 output，不複製 ELF。

Python、GCC 與標準庫必須使用同一作業環境的路徑。GCC 在 WSL 時，請從 WSL 啟動 UI，勿混填 Windows 路徑。
Launcher 與模擬器都使用 pygame，Linux 需要可用的圖形桌面。編譯採標準庫，不加入原版 `mini_lib.c`／`rvcoh.h`；舊情境若依賴它們，請選既有 ELF 或改用標準 C 程式。

## UI 設定檔

UI 自己的設定放在 `src/ui/config/`：

- `default_settings.yaml`：預設的全部路徑與模擬器參數。可手動修改；UI 不會將使用者操作寫回這份檔案。
- `last_settings.yaml`：使用者最後設定；初始內容與預設檔完全相同。啟動時讀取此檔，Compile、Run 或正常關閉視窗時保存有效設定，包括刻意留空的欄位。
- `real_settings.yaml`：有硬體文件來源的 latency 參考預設。這份是直接可載入的模擬器 Config（不含 `paths/config` 外層），在 **Load YAML** 或 Config 檔案欄選取即可使用；不會改工具鏈路徑，也不自動覆蓋 default／last 檔。
- **Defaults**：只讀取 `default_settings.yaml` 的 `config:` 區塊還原 Config 表單，並同步保存至 `last_settings.yaml`。程式、Config YAML、output 與所有 Compiler 路徑保留目前設定，不會被 default 的 `paths:` 覆蓋。下一次 Compile／Run 也不會因為 YAML 路徑未變而重新蓋掉剛還原的 Config。
- 最後設定檔不存在時，直接複製預設檔；舊 `build/launcher.json` 不再使用。這兩份 UI 設定包含 `paths`／`config`，與案例的模擬器設定 YAML 格式不同。

修改路徑與 latency 後關閉、重開 UI，確認設定保留；再按 Defaults，確認只有 Config 欄位還原成預設檔，路徑不變；重開後仍應保留這個組合。

### Real settings 的來源與限制

CPU 參考 [SiFive E34 手冊 21G1.01.00，第 3.3 節／表 6](https://www.starfivetech.com/uploads/e34_core_complex_manual_21G1.pdf#page=29)
的 E3 pipeline **結果延遲**：一般整數運算 1 cycle、乘法 3、除法／餘數 3～35，
word load 為 2、較小 load 為 3。此專案每條指令只能設固定延遲，所以除法取文件範圍的上端 35。
借用的是 E3 指令時間尺度，不是重現 E34 整機；該 E34 組態實際使用 DTIM、沒有 D-cache，
因此其資料路徑、atomic 支援與本模擬器不同，不能把這份設定稱為 E34 的一致性快取模型。

| 欄位 | cycle | 本模擬器的對應 |
| --- | ---: | --- |
| `cache.latency` | 1 | 額外 lookup，不與指令延遲重複算 |
| `instruction.latency.LW` | 1 | hit 合計 1 + 1 = 2 |
| `LB/LBU/LH/LHU` | 2 | hit 合計 2 + 1 = 3 |
| `MUL/MULH/MULHSU/MULHU` | 3 | 文件的結果延遲 |
| `DIV/DIVU/REM/REMU` | 35 | 固定上端近似，不隨 operand 改變 |
| `dmem.read_latency` | 47 | 下面的 DDR3 read 情境推算值 |
| `dmem.write_latency` | 47 | 暫用同值，並非 DDR write 的實測或推算值 |
| `bus.latency` | 3 | 下列三種 AXI 請求路徑組態的等權平均 |

Bus 參考 AMD PG059 v2.1：[AXI Crossbar](https://docs.amd.com/r/en-US/pg059-axi-interconnect/AXI-Crossbar)
在沒有阻擋仲裁的條件下，AW/AR 請求前送為 2 cycles；
[Register Slice](https://docs.amd.com/r/en-US/axi_interconnect/AXI-Register-Slice?contentId=ztCblzarHbIegp7K45pS~g)
的 FULLY_REGISTERED 模式每層增加 1 cycle。據此推算三種組態：

| 請求路徑 | cycles |
| --- | ---: |
| Crossbar，無 register slice | 2 |
| Crossbar，加一層 register slice | 3 |
| Crossbar，入口與出口各一層 register slice | 4 |

採等權平均 `(2 + 3 + 4) / 3 = 3`，假設 Bus／CPU 同頻。
這是文件推算的組態平均，不是三款晶片的實測平均，也不是聲稱該 FPGA IP 可在上述 1 GHz 基準運作。
目前 `bus.latency` 只加在請求送出端，並非完整 coherence 往返延遲；此值不含回應路徑、
競爭排隊、跨時脈／位寬轉換或資料 burst。同 cache line 的 reservation 等待與 DMEM 延遲仍由模型另外計算。

記憶體參考 [Kingston KVR16N11/8 datasheet，第 1 頁](https://www.kingston.com/dataSheets/KVR16N11_8.pdf)：
DDR3-1600、800 MHz DRAM clock、11-11-11、BL8。
**假設用 1 GHz CPU 作換算基準**，不是宣稱 E34 或使用者電腦實際跑在 1 GHz：
`tCK = 1.25 ns`；可立即 precharge 的 row-conflict read 預算為
`tRP + tRCD + CL = 3 × 11 × 1.25 = 41.25 ns`；再配置完整 BL8 的 `5 ns`，
換算 `ceil(46.25 ns / 1 ns) = 47 cycles`。
這是本設定的推算，**不是實測 CPU 到 DRAM 的完整延遲，也不是所有情況的最大值**。
沒有包含 controller／PHY、refresh、排隊、尚未滿足 tRAS 的等待。

DMEM 只接受 `read_latency` 與 `write_latency`，不再接受舊的 `latency` 欄位。
讀取／LR 使用 read，寫入／SC 使用 write；SC 在完成時檢查 reservation，失敗仍支付 write 延遲。
AMO 使用 read + write，整段維持互斥鎖直到提交；預設為 20 + 20 = 40 cycles。
各方向目前仍對不同大小請求收取相同延遲；沒有分開的 DDR row 狀態、
write recovery 或 burst 時序。Cache 大小、line 大小、位址與 protocol 都沿用 UI default，
不是上面硬體的規格；載入後請依測資調整 Hart 數、記憶體容量與 stack。
Store、branch、FENCE、ECALL、atomic 的 execute 值保留簡化的 1，
不能當作實測總耗時；atomic 另由 cache／bus／memory 路徑產生等待。
本模擬器未重現 pipeline overlap、branch misprediction 或 OS syscall 成本。
UI 的 cycles/s 僅控制播放速度，與此處 1 GHz 的換算基準無關。

## 區塊捲動

每個 Hart 分頁有三個 cell：上方 Hart（暫存器／執行狀態）、左下 Cache、右下 Code（程式碼）。Code 從原本 Hart cell 拆出，可拖曳 Cache／Code 中間的直向分隔線調整寬度；原本上下分隔線仍可調整高度。

點 Code cell 後，↑／↓ 每次捲動一行、←／→ 翻一頁，各 Hart 獨立保存位置；不改變 PC 或 cycle。預設依 DWARF 高亮並跟隨目前 PC，手動捲動後維持該位置，Home 回到跟隨模式；切換到另一個可讀來源檔案及 Reset 也會恢復跟隨。若目前位置沒有行號、來源檔不存在或行號超出檔案，保留最後可讀的程式碼、高亮行與捲動位置。原本檔案／行號那一行顯示目前失敗的位置及原因，例如 `vfprintf.c:175 (source unavailable)`；無行號對應則顯示目前 PC 與原因。不保留底部空行，也不標示 last source。回到可讀位置後正常更新。各 Hart 每次 UI step 都更新記錄，隱藏分頁也適用；Reset 清除記錄。Home 在來源不可讀時仍定位到最後可讀行。文字過長以 `...` 表示。

選取 Code cell 後，**Shift+C 在 C 原始碼與 Assembly 反組譯之間切換**，只切換該 Hart；Shift+S 不再切換。切換後恢復跟隨位置；Assembly 直接唯讀取得 IMEM 指令並解碼，只顯示位址及組語，不顯示機器碼欄，高亮目前 PC，不依賴 C 原始檔或外部 objdump。↑／↓ 每次一條指令、←／→ 固定頁首翻頁，手動捲動後停止跟隨，Home 恢復。只瀏覽目前 PC 所在的 ELF 可執行區段；無效編碼顯示 `.word ... (unsupported)`，PC 不在可執行區段時顯示原因。這是目前 PC 的指令檢視，不是歷史 trace／call stack；Reset 回 Code 模式。

DMEM、Code、Cache、Terminal、BUS 統一使用 **↑／↓ 捲動一列，←／→ 上一頁／下一頁**，只影響目前選取的區塊。頁面大小依該區塊目前可見列數決定，DMEM 則使用全部欄位的 word 數。點 Hart／Cache 分頁時預設操作 Cache；若點的是 Hart 暫存器區，則不捲動 Cache。模式選單開啟時，上下鍵仍用來選模式。

每頁起點固定為「頁碼 × 頁容量」（內部頁碼從 0 開始）。上下捲動保存頁內偏移，頂端跨頁時同步更新頁碼；左右切換到相鄰頁的固定起點，清除頁內偏移。例如每頁 10 列，頂端在第 4 列時按右鍵到第 11 列，再按左鍵回第 1 列。最後一頁不足時保留空白，不向前挪動補滿。

DMEM 上下鍵每次移動一個 word；調整視窗時保留第一筆位址，依新頁容量重算頁碼及頁內偏移。`[`／`]` 已移除，Home 仍跳回資料頁。BUS 可捲動全部進行中請求、等待資訊與 reserved lines。原有 Cache PgUp／PgDn，以及 Terminal PgUp／PgDn／Home／End 仍保留。

Cache 的 ←／→ 翻的是資料列，不是橫向 word；資料固定從每條 cache line 的第一個 word 顯示。寬度不足以 `...` 表示，可拉寬區塊查看更多資料。

Cache 預設自動跟隨事件：有對應的有效 line 時定位到該 way，miss 尚未有副本時定位到目標 set；沒有目前請求時，可定位到本 cycle 狀態／資料改變的 line。目標已在畫面內就不移動，否則切到包含目標的固定頁首；無事件則保留位置。手動 ↑／↓、←／→ 或 PgUp／PgDn 後停止追蹤，選中 Cache 按 Home 恢復，Reset 也恢復。各 Hart 獨立，標題以 `[Home]follow:on/off` 顯示狀態；不更動 valid-only 篩選或模擬狀態。

UI 固定使用 `SystemConfig.keeping_event=0`，不在表單、Save YAML 或使用者設定中提供此欄位；開啟主視窗會清掉既有 `system.events`。這只停存已完成的原始 event 列表，目前交易仍供面板觀察。一般 System 預設 `None` 全保存；設為 N 僅保留最新 N 筆 `system.events`，舊項目直接刪除。

`system.transactions` 是固定長度的列表，以 `hart_id` 索引，每個 Hart 只保留最新完成的 transaction：完成時直接寫入 `transactions[hart_id]` 覆蓋舊項目，不 append；尚無完成交易時是 None，Reset 恢復全部 None。`active_transactions` 仍保存正在執行的交易。已移除 merge 及自動合併，每個 transaction 保留這條指令的全部原始 events。因此 transaction 列表不再隨指令數增長，但單條指令持續 WAIT 時，其 events 仍可能增長；stdout 歷史亦未加上限。

## Terminal 與執行狀態

主視窗右側分頁群包含 BUS、DMEM、Terminal。Terminal 顯示 guest stdout，每行前綴為 `[Hart x / Cycle n]`；cycle 是換行／exit 發布該行的模擬時間，未換行尾段則顯示最近一次 write 的 cycle。這是程式輸出，不包含編譯 log 或模擬器錯誤。

預設顯示最新輸出；游標在 Terminal 內容區時可用滾輪捲動，選中 Terminal 後用 ↑／↓ 查看前後一列，Home／End 跳到最早／最新。手動捲動後，新輸出不會推移正在查看的位置；End 恢復追蹤最新輸出。過長文字依原 UI 慣例以 `...` 截斷。Terminal 可拖曳、分割或放大；顯示不消耗 `Console.drain_lines()`，也不改模擬時序。

Reset 清空輸出。頂部狀態顯示 `Paused`／`Running`／`Finished`，執行速度預設為 `100.0 cycles/s`。

## 手動驗證

- 跑會 ECALL write 的程式並切換右側 Terminal，確認 Hart ID、cycle 與 stdout；Reset 後應清空。
- 分別點 Cache、BUS、DMEM、Terminal、Code，再按 ↑／↓ 及 ←／→；確認每次移動一列／一頁，只影響所選區塊、邊界不超出、cycle 不變。縮小 BUS 高度後可翻到最後一個 request／reserved line。
- 縮小 Cache 高度並執行 matmul，確認事件目標超出畫面時會自動跳頁；手動翻頁後繼續執行，畫面不得被拉回。點 Cache 按 Home 恢復追蹤，另一 Hart 與 DMEM 位置不得受影響；Reset 後預設追蹤重新開啟。
- 執行 coherence_ping_pong，確認 BUS 的 WAIT 起點不隨重試往後移；Reset 與 protocol 切換後仍正常。設定表單不應出現 keeping_event。
- 在頁內先向下捲動數列，再右翻頁、左翻頁，確認回到原頁固定起點；逐列捲動越過頁界後，DMEM 頁碼跟著更新。最後一頁不足時不回移，Terminal 查看舊輸出時新增 stdout 不改變捲動位置。
- 使用帶 DWARF 的 matmul：點右下 Code，按 ↑／↓，確認只有程式碼移動；按 Home 回目前 PC，切到另一 Hart 確認位置獨立。拖曳下方直向分隔線，確認 Cache／Code 寬度改變而上方 Hart 不受影響。
- 執行呼叫 printf 的程式：進入缺少原始檔的標準庫時，Code 保留最後可讀行，檔案／行號列顯示無法解析的標準庫檔名、行號及原因；可繼續捲動或按 Home。返回可讀的 C 程式後應更新，Reset 不得留下上次位置。
- 在同一 Code cell 按 Shift+C，確認顯示實際 PC 的組語並高亮，再按 Shift+C 回原始碼；手動捲動後 PC 前進不推移畫面，Home 恢復跟隨。未選取 Code、只按小寫 c 或按 Shift+S 不應切換，其他 Hart 不受影響。
- 1～4 核截圖工具：`python -B -m tests.capture_terminal`，輸出至 `reference/ui_terminal_checks/`。

- 選外部 C 與同目錄 config.yaml（例如 `../rvcoh-main/programs/scenarios/c_std/main.c`）、指定輸出位置；確認工具鏈自動帶入，調整 Config 後按 Compile，output 應有 ELF，原始 config 保留在案例目錄。測資未複製至 v2。
- 編譯完成後按 Run，確認不再次編譯、可逐步／連續執行，C 行號可定位；關閉模擬視窗後表單恢復。選現成 ELF 並清空工具鏈欄位，Run 仍可啟動。
- 切換 Hart／BUS／DMEM／Terminal 分頁、拖曳分割及縮放視窗，確認標籤背景不蓋住 2px 框線，分頁列上下切線連續且對齊。
- Linker／Startup 留空，確認 output 有生成檔；改為自訂檔案後確認不覆寫原檔。
- 填錯 GCC 路徑、不合法設定或編譯有語法錯誤的 C，確認彈出 Compile failed，包含錯誤摘要且完整 log 仍在；關閉訊息後可重試、不自動啟動模擬。成功編譯不應彈出錯誤視窗。
- Windows 截圖檢查工具：`python -B -m tests.capture_launcher`；截圖放在 `reference/ui_launcher_checks/`。
