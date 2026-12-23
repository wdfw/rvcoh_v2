# 本地編譯啟動視窗

在專案根目錄執行：

```sh
python -B -m src.main
```

入口依序為`src/main.py` → `src/ui/main.py` → `launcher`。
也可以直接執行`python -B -m src.ui.main`；兩者開啟相同的UI。

參考原版launcher，提供程式／Config／輸出資料夾選擇、設定表單、編譯log，以及獨立的Compile與Run按鈕；不使用Scenario選單。
主程式只開launcher，已移除`--example`；程式與設定由UI選擇，不寫死情境。

Launcher採用左右分欄：左側為Config YAML、參數分頁與Load Config／Save Config／Defaults，
右側為Program／Output、Compiler、Build log與Compile／Run。Compiler將必要工具鏈與選填runtime檔案分組；
Config提供欄位名稱、單位與格式提示，Instructions依欄寬使用一或兩欄排列。
左右設定區可獨立使用滾輪／捲軸瀏覽，Tab焦點會自動捲到對應欄位；拖曳右側log上方分隔線可調整高度，底部操作按鈕固定。
最小視窗820×620，Compile／Run固定於右下，不會隨設定內容一起捲動。
容量欄位支援`B`、`KiB`、`MiB`、`2^x`：例如`16B`與`2^4`都是16 Byte，
`1KiB`是1024 Byte；解析後仍檢查cache的容量、line size與way限制。
載入YAML／Defaults／最後設定時，所有scalar先讀成字串，直接放進StringVar，
不先建立Config，也不在顯示時轉型或重新格式化。只有Save Config、Compile、Run
或關閉視窗保存設定時，才依Config欄位型別轉換並驗證；無效輸入可先留在表單修正。
例如`16B`不會改顯示為`2^4`，`read_latency: 0x0014`會顯示`0x0014`，使用時才轉成整數20。
Save Config與最後設定也保留目前欄位的寫法；只有YAML未指定的欄位才使用預設格式。
位址欄位同樣保留YAML的寫法（前導零、十六進位字母大小寫或十進位），
例如`base_address: 0x00000000`會顯示為`0x00000000`，不會縮成`0x0`。
啟動時讀取的是`last_settings.yaml`，不是`default_settings.yaml`；若最後設定先前已存成`0`，
就會照實顯示`0`。按Defaults才會重新載入default檔案中的原始寫法。
儲存時位址仍是YAML整數，傳入模擬器時也是整數，不改成字串型別。

## 使用方式

1. 選擇`.c`、Config YAML和output folder。Config可留空，使用表單設定；Browse選檔或輸入路徑後按Enter／離開欄位會載入。載入後可繼續改表單，編譯不會重讀同一路徑而蓋掉修改。
2. 右側Compiler從UI設定檔讀取工具鏈。預設檔已填入這台電腦的WSL Python／GCC／objdump，以及專案內Picolibc include、RV32IM／ILP32 `libc.a`、copyright；所有路徑仍可修改。
3. Copyright為選填，有指定時會將授權檔複製到輸出資料夾。
4. Config分頁可調整Hart數量、imem、dmem、cache、bus和每條指令的latency；也能Load／Save Config。`display`、`max_cycles`、`use_cache`與`protocol`不提供設定欄位，載入與儲存YAML時保留其值；`max_cycles: null`代表無上限。Cache模式請進入模擬器後，透過頂端選單選擇`No cache / Cache (no coherence) / MSI / MESI / MOESI`，開始執行後鎖定，Reset後可重新選擇。
5. Compile透過外部程序執行`compiler/compile.py`。成功後驗證ELF可載入，不複製或輸出`config.yaml`，不自動啟動模擬。Run使用目前表單設定；要另存設定時按Save Config。設定驗證、編譯、逾時或產物載入失敗會彈出`Compile failed`，顯示錯誤摘要；完整輸出保留在log，失敗後恢復Compile／Run按鈕以便重試。
6. Run只載入現有ELF，使用當前Config表單開啟模擬視窗，關閉後回到表單。Program選`.c`時使用`<output>/<名稱>.elf`，找不到會提示先Compile；選`.elf`時直接載入，無須output或工具鏈設定。Run不會重新編譯，修改C程式後請先按Compile。

編譯輸出為`<名稱>.elf`、`.s`、`.map`、`.disasm`；有指定Copyright才複製授權檔。

也可選現成`.elf`直接Run，不寫入編譯產物；若按Compile，則沿用原ELF、僅將config寫入output，不複製ELF。

Python、GCC與標準庫必須使用同一作業環境的路徑。GCC在WSL時，請從WSL啟動UI，勿混填Windows路徑。
Launcher與模擬器都使用pygame，Linux需要可用的圖形桌面。編譯採標準庫，不加入原版`mini_lib.c`／`rvcoh.h`；舊情境若依賴它們，請選既有ELF或改用標準C程式。

## UI設定檔

UI自己的設定放在`src/ui/config/`：

- `default_settings.yaml`：預設的全部路徑與模擬器參數。可手動修改；UI不會將使用者操作寫回這份檔案。
- `last_settings.yaml`：使用者最後設定；初始內容與預設檔完全相同。啟動時讀取此檔，Compile、Run或正常關閉視窗時保存有效設定，包括刻意留空的欄位。
- `real_settings.yaml`：有硬體文件來源的latency參考預設。這份是直接可載入的模擬器Config（不含`paths/config`外層），在**Load Config**或Config檔案欄選取即可使用；不會改工具鏈路徑，也不自動覆蓋default／last檔。
- **Defaults**：只讀取`default_settings.yaml`的`config:`區塊還原Config表單，並同步保存至`last_settings.yaml`。程式、Config YAML、output與所有Compiler路徑保留目前設定，不會被default的`paths:`覆蓋。下一次Compile／Run也不會因為YAML路徑未變而重新蓋掉剛還原的Config。
- 最後設定檔不存在時，直接複製預設檔；舊`build/launcher.json`不再使用。這兩份UI設定包含`paths`／`config`，與案例的模擬器設定YAML格式不同。

修改路徑與latency後關閉、重開UI，確認設定保留；再按Defaults，確認只有Config欄位還原成預設檔，路徑不變；重開後仍應保留這個組合。

### Real settings的來源與限制

CPU參考[SiFive E34手冊21G1.01.00，第3.3節／表6](https://www.starfivetech.com/uploads/e34_core_complex_manual_21G1.pdf#page=29)
的E3 pipeline **結果延遲**：一般整數運算1 cycle、乘法3、除法／餘數3～35，
word load為2、較小load為3。此專案每條指令只能設固定延遲，所以除法取文件範圍的上端35。
借用的是E3指令時間尺度，不是重現E34整機；該E34組態實際使用DTIM、沒有D-cache，
因此其資料路徑、atomic支援與本模擬器不同，不能把這份設定稱為E34的一致性快取模型。

| 欄位 | cycle | 本模擬器的對應 |
| --- | ---: | --- |
| `cache.latency` | 1 | 額外lookup，不與指令延遲重複算 |
| `instruction.latency.LW` | 1 | hit合計1 + 1 = 2 |
| `LB/LBU/LH/LHU` | 2 | hit合計2 + 1 = 3 |
| `MUL/MULH/MULHSU/MULHU` | 3 | 文件的結果延遲 |
| `DIV/DIVU/REM/REMU` | 35 | 固定上端近似，不隨operand改變 |
| `dmem.read_latency` | 47 | 下面的DDR3 read情境推算值 |
| `dmem.write_latency` | 47 | 暫用同值，並非DDR write的實測或推算值 |
| `bus.latency` | 3 | 下列三種AXI請求路徑組態的等權平均 |

Bus參考AMD PG059 v2.1：[AXI Crossbar](https://docs.amd.com/r/en-US/pg059-axi-interconnect/AXI-Crossbar)
在沒有阻擋仲裁的條件下，AW/AR請求前送為2 cycles；
[Register Slice](https://docs.amd.com/r/en-US/axi_interconnect/AXI-Register-Slice?contentId=ztCblzarHbIegp7K45pS~g)
的FULLY_REGISTERED模式每層增加1 cycle。據此推算三種組態：

| 請求路徑 | cycles |
| --- | ---: |
| Crossbar，無register slice | 2 |
| Crossbar，加一層register slice | 3 |
| Crossbar，入口與出口各一層register slice | 4 |

採等權平均`(2 + 3 + 4) / 3 = 3`，假設Bus／CPU同頻。
這是文件推算的組態平均，不是三款晶片的實測平均，也不是聲稱該FPGA IP可在上述1 GHz基準運作。
目前`bus.latency`只加在請求送出端，並非完整coherence往返延遲；此值不含回應路徑、
競爭排隊、跨時脈／位寬轉換或資料burst。同cache line的reservation等待與DMEM延遲仍由模型另外計算。

記憶體參考[Kingston KVR16N11/8 datasheet，第1頁](https://www.kingston.com/dataSheets/KVR16N11_8.pdf)：
DDR3-1600、800 MHz DRAM clock、11-11-11、BL8。
**假設用1 GHz CPU作換算基準**，不是宣稱E34或使用者電腦實際跑在1 GHz：
`tCK = 1.25 ns`；可立即precharge的row-conflict read預算為
`tRP + tRCD + CL = 3 × 11 × 1.25 = 41.25 ns`；再配置完整BL8的`5 ns`，
換算`ceil(46.25 ns / 1 ns) = 47 cycles`。
這是本設定的推算，**不是實測CPU到DRAM的完整延遲，也不是所有情況的最大值**。
沒有包含controller／PHY、refresh、排隊、尚未滿足tRAS的等待。

DMEM只接受`read_latency`與`write_latency`，不再接受舊的`latency`欄位。
讀取／LR使用read，寫入／SC使用write；SC在完成時檢查reservation，失敗仍支付write延遲。
AMO使用read + write，整段維持互斥鎖直到提交；預設為20 + 20 = 40 cycles。
各方向目前仍對不同大小請求收取相同延遲；沒有分開的DDR row狀態、
write recovery或burst時序。Cache大小、line大小、位址與protocol都沿用UI default，
不是上面硬體的規格；載入後請依測資調整Hart數、記憶體容量與stack。
Store、branch、FENCE、ECALL、atomic的execute值保留簡化的1，
不能當作實測總耗時；atomic另由cache／bus／memory路徑產生等待。
本模擬器未重現pipeline overlap、branch misprediction或OS syscall成本。
UI的cycles/s僅控制播放速度，與此處1 GHz的換算基準無關。

## 區塊捲動

每個Hart分頁有三個cell：上方Hart（暫存器／執行狀態）、左下Cache、右下Code（程式碼）。Code從原本Hart cell拆出，可拖曳Cache／Code中間的直向分隔線調整寬度；原本上下分隔線仍可調整高度。

點Code cell後，↑／↓ 每次捲動一行、←／→ 翻一頁，各Hart獨立保存位置；不改變PC或cycle。預設依DWARF高亮並跟隨目前PC，手動捲動後維持該位置，Home回到跟隨模式；切換到另一個可讀來源檔案及Reset也會恢復跟隨。若目前位置沒有行號、來源檔不存在或行號超出檔案，保留最後可讀的程式碼、高亮行與捲動位置。原本檔案／行號那一行顯示目前失敗的位置及原因，例如`vfprintf.c:175 (source unavailable)`；無行號對應則顯示目前PC與原因。不保留底部空行，也不標示last source。回到可讀位置後正常更新。各Hart每次UI step都更新記錄，隱藏分頁也適用；Reset清除記錄。Home在來源不可讀時仍定位到最後可讀行。文字過長以`...`表示。

選取Code cell後，**Shift+C在C原始碼與Assembly反組譯之間切換**，只切換該Hart；Shift+S不再切換。切換後恢復跟隨位置；Assembly直接唯讀取得IMEM指令並解碼，只顯示位址及組語，不顯示機器碼欄，高亮目前PC，不依賴C原始檔或外部objdump。↑／↓ 每次一條指令、←／→ 固定頁首翻頁，手動捲動後停止跟隨，Home恢復。只瀏覽目前PC所在的ELF可執行區段；無效編碼顯示`.word ... (unsupported)`，PC不在可執行區段時顯示原因。這是目前PC的指令檢視，不是歷史trace／call stack；Reset回Code模式。

DMEM、Code、Cache、Terminal、BUS統一使用 **↑／↓ 捲動一列，←／→ 上一頁／下一頁**，只影響目前選取的區塊。頁面大小依該區塊目前可見列數決定，DMEM則使用全部欄位的word數。點Hart／Cache分頁時預設操作Cache；若點的是Hart暫存器區，則不捲動Cache。模式選單開啟時，上下鍵仍用來選模式。

每頁起點固定為「頁碼 × 頁容量」（內部頁碼從0開始）。上下捲動保存頁內偏移，頂端跨頁時同步更新頁碼；左右切換到相鄰頁的固定起點，清除頁內偏移。例如每頁10列，頂端在第4列時按右鍵到第11列，再按左鍵回第1列。最後一頁不足時保留空白，不向前挪動補滿。

DMEM上下鍵每次移動一個word；調整視窗時保留第一筆位址，依新頁容量重算頁碼及頁內偏移。`[`／`]`已移除，Home仍跳回資料頁。BUS可捲動全部進行中請求、等待資訊與reserved lines。原有Cache PgUp／PgDn，以及Terminal PgUp／PgDn／Home／End仍保留。

Cache的 ←／→ 翻的是資料列，不是橫向word；資料固定從每條cache line的第一個word顯示。寬度不足以`...`表示，可拉寬區塊查看更多資料。

Cache預設自動跟隨事件：有對應的有效line時定位到該way，miss尚未有副本時定位到目標set；沒有目前請求時，可定位到本cycle狀態／資料改變的line。目標已在畫面內就不移動，否則切到包含目標的固定頁首；無事件則保留位置。手動 ↑／↓、←／→ 或PgUp／PgDn後停止追蹤，選中Cache按Home恢復，Reset也恢復。各Hart獨立，標題以`[Home]follow:on/off`顯示狀態；不更動valid-only篩選或模擬狀態。

UI固定使用`SystemConfig.keeping_event=0`，不在表單、Save Config或使用者設定中提供此欄位；開啟主視窗會清掉既有`system.events`。這只停存已完成的原始event列表，目前交易仍供面板觀察。一般System預設`None`全保存；設為N僅保留最新N筆`system.events`，舊項目直接刪除。

`system.transactions`是固定長度的列表，以`hart_id`索引，每個Hart只保留最新完成的transaction：完成時直接寫入`transactions[hart_id]`覆蓋舊項目，不append；尚無完成交易時是None，Reset恢復全部None。`active_transactions`仍保存正在執行的交易。已移除merge及自動合併，每個transaction保留這條指令的全部原始events。因此transaction列表不再隨指令數增長，但單條指令持續WAIT時，其events仍可能增長；stdout歷史亦未加上限。

## Terminal與執行狀態

主視窗右側分頁群包含BUS、DMEM、Terminal。Terminal顯示guest stdout，每行前綴為`[Hart x / Cycle n]`；cycle是換行／exit發布該行的模擬時間，未換行尾段則顯示最近一次write的cycle。這是程式輸出，不包含編譯log或模擬器錯誤。

預設顯示最新輸出；游標在Terminal內容區時可用滾輪捲動，選中Terminal後用 ↑／↓ 查看前後一列，Home／End跳到最早／最新。手動捲動後，新輸出不會推移正在查看的位置；End恢復追蹤最新輸出。過長文字依原UI慣例以`...`截斷。Terminal可拖曳、分割或放大；顯示不消耗`Console.drain_lines()`，也不改模擬時序。

Reset清空輸出。頂部狀態顯示`Paused`／`Running`／`Finished`，執行速度預設為`100.0 cycles/s`。

## 手動驗證

- 跑會ECALL write的程式並切換右側Terminal，確認Hart ID、cycle與stdout；Reset後應清空。
- 分別點Cache、BUS、DMEM、Terminal、Code，再按 ↑／↓ 及 ←／→；確認每次移動一列／一頁，只影響所選區塊、邊界不超出、cycle不變。縮小BUS高度後可翻到最後一個request／reserved line。
- 縮小Cache高度並執行matmul，確認事件目標超出畫面時會自動跳頁；手動翻頁後繼續執行，畫面不得被拉回。點Cache按Home恢復追蹤，另一Hart與DMEM位置不得受影響；Reset後預設追蹤重新開啟。
- 執行coherence_ping_pong，確認BUS的WAIT起點不隨重試往後移；Reset與protocol切換後仍正常。設定表單不應出現keeping_event。
- 在頁內先向下捲動數列，再右翻頁、左翻頁，確認回到原頁固定起點；逐列捲動越過頁界後，DMEM頁碼跟著更新。最後一頁不足時不回移，Terminal查看舊輸出時新增stdout不改變捲動位置。
- 使用帶DWARF的matmul：點右下Code，按 ↑／↓，確認只有程式碼移動；按Home回目前PC，切到另一Hart確認位置獨立。拖曳下方直向分隔線，確認Cache／Code寬度改變而上方Hart不受影響。
- 執行呼叫printf的程式：進入缺少原始檔的標準庫時，Code保留最後可讀行，檔案／行號列顯示無法解析的標準庫檔名、行號及原因；可繼續捲動或按Home。返回可讀的C程式後應更新，Reset不得留下上次位置。
- 在同一Code cell按Shift+C，確認顯示實際PC的組語並高亮，再按Shift+C回原始碼；手動捲動後PC前進不推移畫面，Home恢復跟隨。未選取Code、只按小寫c或按Shift+S不應切換，其他Hart不受影響。
- 1～4核截圖工具：`python -B -m tests.capture_terminal`，輸出至`reference/ui_terminal_checks/`。

- 選外部C與同目錄config.yaml（例如`../rvcoh-main/programs/scenarios/c_std/main.c`）、指定輸出位置；確認工具鏈自動帶入，調整Config後按Compile，output應有ELF，原始config保留在案例目錄。測資未複製至v2。
- 編譯完成後按Run，確認不再次編譯、可逐步／連續執行，C行號可定位；關閉模擬視窗後表單恢復。選現成ELF並清空工具鏈欄位，Run仍可啟動。
- 切換Hart／BUS／DMEM／Terminal分頁、拖曳分割及縮放視窗，確認標籤背景不蓋住2px框線，分頁列上下切線連續且對齊。
- 填錯GCC路徑、不合法設定或編譯有語法錯誤的C，確認彈出Compile failed，包含錯誤摘要且完整log仍在；關閉訊息後可重試、不自動啟動模擬。成功編譯不應彈出錯誤視窗。
- 文件截圖工具：`python -B -m tools.capture_docs`；截圖放在`docs/images/`。
