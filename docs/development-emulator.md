# Emulator開發手冊

本手冊給修改RVCOH v2核心的agent使用，描述目前程式碼的執行模型、修改入口與驗證方式。UI部分見[UI開發手冊](development-ui.md)，使用者操作與指令規格分別見[使用指南](usage.md)及[支援指令](instructions.md)。

本文的「目前行為」是現有實作；「改良方向」與「新增範例」不是已支援功能。修改前仍須讀取相關原始碼與測試，不可將架構圖當作執行引擎。舊模組README可能保留過去的欄位名稱，發生差異時先對照實作。

## 1. 目前模型與邊界

| 項目 | 目前行為 |
| --- | --- |
| ISA | RV32IMA，共58條操作；固定4-byte指令、little-endian，沒有RVC、浮點、特權模式或OS |
| Hart | 每個Hart順序完成一條指令後才開始下一條；不同Hart可同時等待不同事件 |
| 階段 | FETCH、DECODE、EXECUTE、MEMORY_ACCESS、WRITE_BACK；這是階段標示，不是五條指令重疊的pipeline |
| 時間 | 一個全域整數`System.cycle`；元件以generator產生`Event`，不使用主機sleep模擬延遲 |
| IMEM | 共用；fetch使用立即`peek()`，目前沒有I-cache或可設定的fetch延遲 |
| DMEM | 共用、byte-addressed；普通存取可重疊，AMO／SC使用範圍互斥 |
| Cache | 每Hart獨立L1 D-cache，write-back、write-allocate；LRU或RANDOM替換 |
| 模式 | No cache、非一致性Cache、MSI、MESI、MOESI |
| Bus | 每筆請求各自支付request／response延遲；沒有全域頻寬上限或單一仲裁佇列 |
| I/O | ECALL read／write／exit；不是MMIO輪詢裝置，也不是完整Linux syscall層 |
| 核心數 | 核心Config允許1～256個Hart，圖形介面限制1～4個 |
| 隨機性 | `system.seed`集中設定；RANDOM替換每Hart使用`seed + hart_id`，排程順序不靠random |

> **重要：**UI的cycles/s只控制播放速度。降低畫面更新率、調整動畫或主機執行效率，不應改變模擬的完成cycle。

## 2. 原始碼地圖

| 檔案 | 職責與修改時機 |
| --- | --- |
| [system.py](../src/system.py) | 建立元件、排程、全域cycle、Reset、執行上限與事件保留 |
| [event.py](../src/core/event.py) | `Event`、事件分類、指令transaction；目前類名拼作`Transication` |
| [memory_port.py](../src/core/memory_port.py) | Cache／Bus／Memory共用的generator存取介面 |
| [execution_result.py](../src/core/execution_result.py) | Execute產生的待提交結果，包含記憶體與ECALL參數 |
| [hart.py](../src/cpu/hart.py) | 五階段串接、對齊檢查、MemoryPort呼叫、write-back |
| [decoder.py](../src/cpu/decoder.py)、[execute.py](../src/cpu/execute.py)、[alu.py](../src/cpu/alu.py) | 編碼解碼、操作語意、32-bit算術 |
| [memory.py](../src/memory/memory.py) | 資料儲存、延遲、byte鎖、LR／SC reservation、變更追蹤 |
| [bus.py](../src/bus/bus.py) | 一般request→DMEM→response路徑 |
| [snoop_bus.py](../src/bus/snoop_bus.py) | snoop、coherence line reservation、dirty供應者、原子操作同步 |
| [cache.py](../src/cache/cache.py) | lookup、位址拆解、victim、fill、write-back、觀察通知 |
| [coherent_cache.py](../src/cache/coherent_cache.py) | 一致性存取、取得line使用權、重新檢查狀態 |
| [coherent_protocol.py](../src/cache/coherent_protocol.py) | MSI／MESI／MOESI的狀態與交易規則 |
| [replacement_policy.py](../src/cache/replacement_policy.py) | LRU／RANDOM選擇及重設 |
| [console.py](../src/io/console.py) | 每Hart輸入佇列、等待狀態、輸出與Terminal紀錄 |
| [loader.py](../src/memory/loader.py)、[source_lines.py](../src/memory/source_lines.py) | ELF載入、區段／stack驗證、DWARF來源對應 |
| [config.py](../src/config/config.py) | Config組合、YAML解析及驗證；各元件欄位在同目錄模組 |
| [compile.py](../src/compiler/compile.py)、[runtime_generator.py](../src/compiler/runtime_generator.py) | C／小寫`.s`建置，產生linker與C runtime |

正常依賴方向為UI→System→Hart／Cache／Bus／Memory。核心不可匯入pygame、面板或表單；必要的可觀察資訊透過資料、typed event與既有變更通知提供。

## 3. 從ELF到第一條指令

`System(config, ELFLoader(...))`依序驗證設定、建立IMEM／DMEM、載入ELF、建立Bus與Console，最後建立各Hart與可選的private Cache。建構本身不執行guest指令。

ELF必須是ELF32、little-endian、RISC-V的ET_EXEC；目前不接受RVC旗標、動態連結、interpreter或TLS。Loader以PT_LOAD的執行旗標分類：可執行區段進IMEM，其餘進DMEM；BSS尾端補零。不能只看section名稱猜記憶體位置。

各Hart使用相同entry point，初始`a0=hart_id`、`a1=num_cores`；`sp=DMEM.end_address-hart_id*stack_size`。Loader檢查所有stack保留空間及資料區重疊。若錯誤為`ELF segment outside IMEM`，應先比對ELF實際連結位址與Config，不要放寬Loader邊界來掩蓋不一致。

C編譯路徑產生啟動與stdio支援；小寫`.s`路徑不自動接上C startup／libc，程式應提供自己的入口與exit ECALL。既有ELF可直接載入。修改記憶體base時要同步重編連結，不能只改UI表單。

## 4. 指令結果與提交邊界

```text
fetch / decode
      ↓
execute_instruction → ExecutionResult（暫存待提交效果）
      ↓
CPU EXECUTE event → 等待完成
      ↓
memory_access → Cache / Bus / Memory / Console events
      ↓
write_back → rd、PC、輸出、exit
```

`execute_instruction()`計算值、分支目標、有效位址與ECALL參數，不直接更改架構暫存器或儲存內容。`Hart.execute()`先計算結果，再yield指令延遲。這表示結果的計算時間與可見的提交時間不同。

- 一般算術在CPU event完成後write-back；fetch、decode、write-back目前沒有獨立延遲。
- Load在MemoryPort返回後才寫入rd，PC也在write-back更新。
- Store在下層MemoryPort的寫入階段提交資料；Bus response尚未完成時，DMEM可能已更新，但Hart的PC尚未前進。
- Cache store更新Cache，不代表DMEM同時更新。Hart退出也不會自動flush全部dirty Cache。
- `x0`固定為0，寫入其他暫存器截為32 bits。CPU按存取寬度檢查對齊；byte／halfword存取仍合法，並非所有資料只能4-byte存取。
- `FENCE`仍支付自己的execute latency，但在目前blocking、in-order模型中沒有額外動作，不等同Cache flush。原子指令的aq／rl目前也沒有額外stall模型。

新增功能時先寫清楚「何時取樣、何時修改資料、何時對Hart完成」。三者可能不在同一時點，不要在`execute.py`提前完成應由下層等待的副作用。

## 5. Event與排程的精確規則

### 5.1 Event欄位

| 欄位 | 意義／使用要求 |
| --- | --- |
| `required_cycles` | 本階段延遲，不是整條指令總延遲；Config應驗證為非負整數 |
| `start_cycle` | 由scheduler呼叫`start()`設定，元件不要自行指定 |
| `completed_cycle` | `done(cycle)`第一次判定完成時記錄的實際cycle |
| `component` | CPU、CACHE、BUS、MEMORY、CONSOLE |
| `operation` | EXECUTE、READ、WRITE、ATOMIC、WAIT、LR、SC及coherence交易等enum |
| `address` | CPU EXECUTE時是PC，其餘通常為存取位址或line位址 |
| `size` | MEMORY資料存取的byte範圍；影響DMEM高亮，不要一律填4 |
| `writer_hart_id` | peer dirty write-back的真正資料擁有者；省略時UI使用發起transaction的Hart |
| `message` | 人類診斷文字，不應成為新邏輯的主要分類依據 |

`Event.done(c)`的完成條件為`c >= start_cycle + required_cycles`。它只標記時間，不會自動執行generator剩餘部分；scheduler還要resume，寫入或返回值才發生。若測試直接跳到較晚的cycle呼叫`done()`，記錄的是該次呼叫cycle，不會回填理論截止時間。

### 5.2 Transaction與同cycle順序

`Transication`包住一條`Hart.step()`的generator，保存該指令產生的events。這個拼字目前被程式與測試使用；若改名應另做完整API遷移，不要在文件範例中創造不存在的`Transaction`類別。

`System`有三份不同資料：

- `active_transactions`：正在等待的指令，每個Hart至多一筆；最後一個event是目前等待。
- `transactions[hart_id]`：該Hart最近完成的指令，不是全部歷史。
- `events`：完成事件的全域歷史，依完成順序保留；由`keeping_event`控制。

`_process_current_cycle()`先更新現有transaction，再為空閒且未退出的Hart建立下一條指令。`_update_transactions()`依active list順序判斷完成；resume後若yield新事件，該transaction重新加到尾端。同cycle衝突結果由這個順序決定，不能簡化為永遠依Hart ID排序。

`System.step()`先結算目前cycle，若未全部退出則加1，再結算新cycle。`run(n)`的n是cycle預算，不是指令數；`run(0)`不結算任何指令。若全零延遲的有限程式在cycle0結束，`run()`可回傳0。

零延遲不是「至少1cycle」：CPU、Cache lookup、snoop及Memory仍可產生0-cycle事件；Bus的`_transfer()`則在延遲為0時不產生事件。新增階段時要明確決定0是否仍留下觀察事件，並測試該選擇。

> **目前限制：**同cycle零延遲指令會一直結算到等待未來cycle或退出。若guest形成全零延遲無限迴圈，`step()`可能不返回，`max_cycles`也無法救援。現有模型沒有同cycle工作量上限。

### 5.3 暫停、超時與取消

暫停保留generator、目前event與已取得的資源；恢復時不重做execute。`max_cycles`在step前後檢查；若恰好在上限cycle完成全部Hart，不視為超時。超時本身保留現場，並不等同Reset。

`System.reset()`先close所有active generator，再重設Cache、Memory、Console、Hart與歷史。因此持有鎖、line reservation等資源的generator必須使用`try/finally`釋放。只在正常return前釋放會造成Reset或例外後殘留鎖。

## 6. 目前各路徑如何計時

以下是無競爭、單一對齊存取的模型。令E為指令execute，L為lookup，Q／P為Bus request／response，R／W為DMEM read／write，S為snoop barrier。等待資源的WAIT另加，不能藏進固定延遲。

| 路徑 | Memory stage延遲，不含E | 條件 |
| --- | --- | --- |
| No cache read／LR | Q+R+P | 無range lock等待 |
| No cache write／SC | Q+W+P | SC失敗也支付W，完成時檢查reservation |
| No cache AMO | Q+R+W+P | 互斥涵蓋AMO延遲與提交 |
| Cache read／已有寫入權的write hit | L | coherent store必須已可寫，例如M或MESI／MOESI的E |
| 非一致性Cache miss | L+Q+R+P | 無dirty victim；write miss也先fill |
| coherent Cache miss，資料來自DMEM | L+Q+S+R+P | 無dirty victim／dirty供應者 |
| 寫入權upgrade | L+Q+S+P | BusUpgr，不重新讀DMEM |
| dirty victim額外成本 | Q+W+P | 在fill前先write-back |
| MSI／MESI的dirty peer供應read | L+Q+S+W+P | peer同步寫DMEM，資料直接供應，不再加R |
| MOESI的dirty peer供應read | L+Q+S+P | owner保留dirty責任，不在此讀取路徑寫DMEM |
| dirty peer供應write miss | L+Q+S+P | BusRdX轉移資料並失效peer；依目前protocol規則不額外讀寫DMEM |

AMO／LR／SC經Cache時先付lookup，但不作一般hit／miss fill。非一致性Cache只處理自己的副本；coherent模式由SnoopBus同步所有相關副本、需要時寫回dirty資料，然後到DMEM執行原子操作。不要把「有Cache」當成AMO能只付L。

### 6.1 一條LW的具體時間線

設定E=1、Q=2、R=3、P=1，關閉Cache，從cycle0開始，無其他競爭：

| Cycle範圍 | 事件／效果 |
| --- | --- |
| 0→1 | CPU EXECUTE；PC及目的暫存器未提交 |
| 1→3 | BUS READ request |
| 3→6 | MEMORY READ；在完成後取樣DMEM值 |
| 6→7 | BUS READ response；回傳資料已固定，rd仍未提交 |
| 7 | write-back更新rd與PC；同cycle可開始下一條指令 |

總成本為7，不另加「切階段」cycle。若response=0，最後提交在6。若將此例換成SW，DMEM在6更新，Hart仍在7才完成；不能把DMEM更新延後到write-back來湊出相同總數。

### 6.2 Snoop與資源等待

`SnoopBus._snoop_delay()`採平行broadcast：一般coherence交易取所有peer的`snoop_latency`最大值，包含查無副本的peer，不將每個peer延遲相加。沒有peer則S=0。原子同步會檢查所有Cache，包含發起者。

barrier完成後才檢查／更新peer狀態；必要的dirty write-back完成後才變更其狀態，最後才response。改良時必須保留資料所有權與回覆順序，不能只改公式。

三種容易混淆的狀態彼此不同：

| 狀態 | 用途 | 釋放／失效 |
| --- | --- | --- |
| `SnoopBus.busy_lines` | coherence交易使用權 | transaction結束／取消時釋放 |
| MemoryCell的`locked`／`active_accesses` | AMO／SC與其他timed access互斥 | Memory request的finally |
| LR／SC reservation | LR完成後記錄Hart對byte範圍的保留 | 重疊寫入、下一次LR、SC結束或reset |

普通read與write都用非exclusive access；彼此可重疊，read在完成時取樣。AMO／SC等待既有access完成後取得exclusive lock。LR不是跨到SC的長期互斥鎖。

coherent Cache會一起取得目標及victim的line reservation，避免各取一條後互等；等待後重新lookup，因為等待期間副本可能已失效。這些步驟不能為節省查找而刪除。

## 7. Console與ECALL時序

`a7`選syscall：63為read、64為write、93為exit。read只支援fd0，write只支援fd1。`a1`是guest buffer位址，`a2`是長度；Execute讀取暫存器是保存本次呼叫參數，不是Console暫存器或固定I/O記憶體區。

read路徑：

1. ECALL支付execute latency，Hart進入MEMORY_ACCESS。
2. `Console.read_input()`查看該Hart的input buffer與closed狀態；無資料且未關閉時設定`waiting_for_input`，每次yield一個1-cycle的CONSOLE WAIT並重新判斷。
3. 有資料後取出至多要求的byte數，不必等滿要求長度。
4. Hart逐byte呼叫MemoryPort的`request_write()`寫入guest buffer，保留Cache／Bus時序與跨line行為。
5. `stdin_count`記錄實際byte數，在write-back寫入a0；之後才執行下一條指令。

因此等待輸入不是回到EXECUTE重試，也不是`InputWait`例外。UI提交文字時只排入輸入；若目前1-cycle WAIT尚未完成，scheduler仍待該事件完成才恢復。

write路徑使用MemoryPort的立即`peek()`取得該Hart可見資料，沒有額外timed load；到write-back才`write_output()`並將byte數放入a0。這與read寫回buffer的timed路徑不對稱，是目前平台I/O模型，不是OS成本的精確模擬。

Console的`current_cycle`由System結算cycle時更新，只作紀錄時間。`input_buffers`保存未消耗byte；`waiting_for_input`是狀態；`display_lines`是Terminal歷史；未完成輸出行另有buffer及顯示索引。不要讓Console決定UI應選哪個Hart。backend仍支援close input，但目前UI沒有EOF按鈕。

## 8. 新增或調整時序的標準流程

### 8.1 先定義契約，再選修改層

開始修改前，在任務中列出：

1. 延遲代表服務時間、傳輸時間還是排隊等待？是否與payload大小或狀態有關？
2. 作用於哪些操作與模式？hit、miss、dirty eviction、AMO、LR／SC是否適用？
3. 何時取得資源、取樣、提交、釋放？取消時怎麼清理？
4. 預設值是否保留既有cycle？0-cycle是否留下事件？
5. UI如何辨識階段？Show layout的公式是否需要更新？

| 需求 | 優先修改位置 |
| --- | --- |
| 某條指令執行較久 | `InstructionConfig.latency`；既有E已足夠時不另加事件 |
| lookup／snoop成本 | CacheConfig及對應lookup／barrier，不改CPU E |
| Bus方向延遲 | BusConfig、`Bus._transfer()` |
| 記憶體讀寫服務時間 | DmemConfig、`Memory._access_event()` |
| 資源競爭 | 擁有資源的元件及取得／釋放路徑，不在UI等待 |
| 新階段，例如fetch | Hart階段與實際請求路徑，以及Config、event語意、UI識別 |

### 8.2 Config到顯示的完整修改清單

- 在對應Config新增欄位、預設值、型別／範圍驗證。`require_int()`拒絕bool，不只做`isinstance(value, int)`。
- 檢查`Config.from_mapping()`、YAML序列化、UI schema、`ConfigForm`欄位及預設設定。新增欄位不是只改dataclass就結束。
- 在元件generator產生typed event；避免根據message解析新階段。
- 更新[system_layout.py](../src/ui/system_layout.py)的data flow與架構圖顯示；那些公式是目前無競爭路徑摘要，不是scheduler的來源。
- 補上0、1、較大延遲與非法輸入測試；新增預設值為0時驗證舊程式cycle不變。
- 更新[usage.md](usage.md)的用途／範例／限制，以及本手冊對應的時序段落。

### 8.3 Generator寫法與陷阱

以下為**新增階段的示意**，不是現有類別的方法；`commit()`應替換成該元件真正的提交操作：

```python
def delayed_write(address, size, cycles, commit):
    yield Event(
        required_cycles=cycles,
        component=EventComponent.MEMORY,
        operation=EventOperation.WRITE,
        address=address,
        size=size,
        message="Device write",
    )
    commit()  # Scheduler resumes only after the event completes.
```

若另需resource lock，先`yield from acquire(...)`，取得後立刻進入`try/finally`；把service event與提交放在try內、release放在finally。返回下層結果用`value = yield from request(...)`，不是把generator物件當value，也不是在元件內手動`next()`跑完下層。

不要呼叫`time.sleep()`，不要直接遞增`System.cycle`，不要替每次切換階段暗加1cycle。`peek()`只用於觀察或明確定義的立即路徑，不能代替需要計時的request。

### 8.4 新增fetch latency的具體方法

目前fetch是立即讀取。若任務要求模擬IMEM讀取成本，可按下列順序實作：

1. 在ImemConfig定義非負`fetch_latency`，預設0；名稱只是此方案建議，現在尚無此欄位。
2. 決定新取樣點：通常在fetch等待完成後讀指令，而不是先讀好再等；在設計與測試中固定這個語意。
3. 保留對齊與範圍檢查；讓Hart的FETCH階段yield專用事件，再取得word。若把`Hart.fetch()`改為generator，同步修改`Hart.step()`、直接呼叫fetch的測試與使用者。
4. 不要同時在Hart與InstructionMemory對同一次fetch各加一次延遲。
5. 現有MEMORY READ分類主要供DMEM面板使用；決定是否新增FETCH operation或記憶體種類metadata，並更新Hart狀態、BUS／DMEM篩選，避免把取指畫成資料讀取。
6. 更新System layout的IMEM節點及fetch路徑；加測未完成時PC／current instruction狀態、0cycle連鎖、reset與無效位址。

此修改仍是順序執行，不會因此變成pipeline。若要多條指令重疊，需另設各級暫存、hazard、forwarding、flush與commit規則，不能只給五個階段各加數字。

### 8.5 新增Bus頻寬或排隊模型

目前`_transfer()`與size無關，所有request獨立。新增頻寬時應先定義：共用一個channel還是request／response分離？控制訊息與資料各有多少byte？BusUpgr是否帶payload？dirty peer write-back目前直接進DMEM，是否也要占用新channel？

可使用「排隊WAIT→取得channel→傳輸event→釋放」模型。若每cycle傳B bytes，ceil(payload/B)只是一種可選服務時間公式；必須明確說明它是取代還是加在既有固定latency上，不能雙重計費。

不要持有全域channel鎖等待另一筆才能取得的coherence line而形成死鎖。制定所有路徑一致的資源取得順序，並測試兩Hart互換victim、原子操作與取消。加入公平性、同cycle完成順序與不相干line能否並行的測試。

### 8.6 改良stdin搬運時序

逐byte寫入便於處理未對齊buffer與跨line，但會重複付lookup／request成本。若要批次搬運，先確認目標是主機效能改善還是改變guest時序：兩者不可混用。

批次方案須按Cache line與MemoryPort的單次範圍限制拆段，保存未對齊、部分讀取、reservation失效及coherence效果。若減少事件數造成cycle改變，須明確列為模型變更，測試No cache及所有Cache模式；不能只用printf輸出相同就判定等價。

## 9. 其他擴充入口

### 新增指令

依序處理解碼合法性、`Instruction`欄位、execute語意、`ExecutionResult`、必要的memory stage及write-back，再加預設latency。同步更新disassembly、Instructions表單與[指令表](instructions.md)。測試合法／非法編碼、邊界值、x0、對齊、提交前後與精確cycle。若原子操作增加enum，還要更新MemoryPort及各實作，不只ALU。

### 新增一致性協定

純狀態轉移優先放`coherent_protocol.py`；資源取得、資料傳遞與事件仍由Cache／SnoopBus處理。同步更新Config允許值、System建立路徑、模式選單、狀態顏色、layout與文件。用逐次transaction驗證M／O資料擁有權、peer失效、dirty victim、read sharing及原子旁路；不要只測最終DMEM，dirty資料可能合法地仍在Cache。

### 新增MMIO

目前沒有MMIO routing。若需要，先新增明確的address decoding／device MemoryPort邊界，區分可cache與不可cache區域，定義read side effect、status polling及access latency。Console保持輸入／輸出職責；不要把device地址判斷或Hart UI選擇塞進Console。這是新架構任務，不是替現有ECALL等待換名字。

## 10. 可改良項目與驗收條件

下列是從目前結構可見的改良方向，沒有在本文件更新中實作：

| 項目 | 現況與建議 | 驗收重點 |
| --- | --- | --- |
| 長時間WAIT歷史 | `keeping_event=0`只停存全域完成歷史，單條`Transication.events`仍增長；可考慮有界歷史或聚合重試 | 保留waiting since／目前event、DMEM增量cursor及debug完整trace的明確契約 |
| 零時間無限迴圈 | 同cycle結算無上限；可增加獨立的progress guard／可中斷批次 | 不得偷偷加guest cycle；有限零cycle程式仍在原cycle完成 |
| 大型Memory開銷 | 每byte是MemoryCell並帶狀態；可評估bytearray加稀疏lock／reservation metadata | byte精確reservation、read完成取樣、write同值也失效reservation |
| Scheduler掃描 | 每cycle掃active list；可評估future-event queue或headless跳時 | 同cycle順序、重試喚醒、`run(n)`邊界、UI逐cycle與stdin外部輸入不能改變 |
| Bus／DRAM精度 | 沒有頻寬、bank、row buffer或burst模型 | 明確新狀態機及事件，更新layout公式；不要以參數名稱宣稱硬體精確度 |
| 可觀察性 | UI讀active與最近完成transaction；一次step內被覆蓋的中間零cycle指令未必完整可見 | 若要求完整trace，新增明確觀察介面，不重新啟用無限歷史作UI捷徑 |
| 驗證完整性 | 部分舊測試仍使用過去的介面，例如`BusConfig(latency=...)`及`CacheConfig(latency=...)` | 先區分測試過時與程式回歸，不為過時測試隨意復活已移除欄位 |

## 11. 測試方法與診斷

### 11.1 三層驗證

1. **元件generator測試：**使用[tests/helpers.py](../tests/helpers.py)的`run_task()`驗證結果；需要檢查中途副作用時手動取得event、start、done，再resume。
2. **System精確時序測試：**以[tests/test_system.py](../tests/test_system.py)的`make_system()`產生小ELF，固定初始暫存器與延遲，斷言start／completed cycle、PC、資料與同cycle順序。
3. **整合與UI觀察測試：**使用真實ELF檢查stdio、共享資料及原子程式，再檢查BUS、DMEM、Cache的metadata、高亮與follow。不以畫面正常代替核心測試。

`run_task()`只順序跑單一generator，不能證明多Hart排程、鎖競爭或公平性。測試helper不是正式runtime API；直接建立generator後必須跑完或close，避免留鎖。

| 修改範圍 | 優先查看的測試檔案 |
| --- | --- |
| Event／scheduler | `test_event.py`、`test_transication.py`、`test_system.py`、`test_zero_cycle.py`、`test_event_retention.py` |
| Hart提交與階段 | `test_step.py`、`test_hart_stage.py`、`test_execute.py`、`test_write_back.py`、`test_hart_memory.py` |
| Memory／Bus | `test_memory.py`、`test_dmem_latency.py`、`test_bus.py`、`test_event_metadata.py` |
| Cache／coherence | `test_cache.py`、`test_coherent_cache.py`、`test_snoop_bus.py`、`test_protocols.py`、`test_system_seed.py` |
| 原子與reservation | `test_memory_atomic.py`、`test_memory_lrsc.py`、`test_cache_atomic.py`、`test_cache_lrsc.py`、`test_hart_lrsc.py` |
| I/O | `test_console.py`、`test_stdin.py`、`test_stdio_elf.py`、`test_stdin_elf.py` |
| 設定與建置 | `test_size_parser.py`、`test_scenario_config.py`、`test_compile.py`、`test_runtime_generator.py`、`test_loader.py` |

在具有requirements與pytest的同一Python環境，從專案根目錄執行：

```bash
python3 -B -m pytest tests/test_event.py tests/test_system.py tests/test_zero_cycle.py -q
python3 -B -m pytest tests/test_dmem_latency.py tests/test_snoop_bus.py tests/test_event_metadata.py -q
```

這些是建議驗證命令，不代表所有現有測試目前已通過。部分ELF測試依[program_paths.py](../tests/program_paths.py)使用外部fixtures，預設在相鄰`rvcoh-main/programs`，可由`RVCOH_TEST_PROGRAMS`指定。缺資料時應記錄未執行範圍，不要修改舊專案或把本機路徑寫死進產品。

整理本手冊時確認`test_dmem_latency.py`仍有舊`latency`建構參數；其YAML掃描也包含`reference`／`output`等本機產物，可能遇到已移除的`bus.seed`。此類失敗需要先確認來源與測試範圍，不能刪除使用者產物來讓測試變綠。缺少`elftools`是執行環境問題，與精確cycle斷言失敗應分開回報。

### 11.2 新時序最低測試矩陣

- 延遲0、1、N；0cycle後直接接正延遲，及正延遲後接多個0cycle事件。
- 完成前、恰好完成、完成後的資料／PC／暫存器狀態。
- 兩Hart同cycle與不同cycle完成；相同地址衝突與不同地址並行。
- No cache、非一致性Cache及受影響的一致性模式；hit、miss、dirty victim、peer供應與upgrade。
- 暫停再恢復與連續run具有相同結果／事件時間；上限前、上限當下完成與未完成超時。
- 在每個持鎖階段Reset／close／例外，資源、reservation及等待狀態都清除。
- typed metadata的component、operation、address、size、writer owner正確；UI速度與面板切換不影響核心結果。

## 12. Agent交付檢查

先記錄修改前的重現方式與預期cycle；只修改任務涉及的層。提交說明應列出模型是否改變、預設值相容性、實際執行的測試與未驗證項目。保留使用者既有修改，不把其他測試失敗順手擴成無關重構。

時序變更交付時至少附一條帶start／completion的事件序列，以及一個多Hart或取消案例。若只修改主機效能，應證明guest結果、事件順序與cycle未變；若有意改變模型，應說明哪些路徑的cycle改了及原因。
