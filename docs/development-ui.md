# UI開發手冊

本手冊給維護RVCOH v2圖形介面的agent使用，涵蓋目前架構、資料流、互動規則、效能與驗證方式。核心事件與時序見[Emulator開發手冊](development-emulator.md)，面向使用者的功能說明見[使用指南](usage.md)。

本文描述目前實作，不是重新設計UI的授權。修改前讀取相關程式碼、測試與使用者要求；舊模組README可能仍有過去名稱，應對照實作。不要因某個畫面需要資訊，就將UI選擇邏輯放進CPU或Console。

## 1. 目前介面組成

UI使用pygame-ce繪製，包含Launcher、執行視窗與獨立的System layout視窗。Tkinter只用於原生檔案選擇對話框，不是主介面的widget系統。

```text
src.main → ui.main → Launcher / LauncherView
                       ├─ ConfigForm ↔ YAML
                       ├─ build worker → compiler subprocess → result queue
                       ├─ file-dialog process
                       ├─ system-layout process
                       └─ Run → System → App → run_window
                                           ├─ Workspace / DockLayout
                                           ├─ Hart / Cache / Code
                                           └─ BUS / IMEM / DMEM / Terminal
```

Launcher與執行視窗共用同一主程式流程。從模擬器按Esc／Q返回Launcher；按視窗叉號關閉整個應用程式。返回時pygame字型需重建，不能繼續使用已quit的font物件。

## 2. 模組地圖

| 檔案 | 職責 |
| --- | --- |
| [main.py](../src/ui/main.py) | 圖形程式入口，處理CLI後啟動Launcher |
| [launcher.py](../src/ui/launcher.py) | 路徑、設定還原、Compile／Run、背景工作與子視窗生命週期 |
| [launcher_view.py](../src/ui/launcher_view.py) | Launcher布局、表單列、捲動、Build log與訊息窗 |
| [launcher_widgets.py](../src/ui/launcher_widgets.py) | Entry、Value、FormUI、文字編輯及換行工具 |
| [launcher_dialog.py](../src/ui/launcher_dialog.py)、[build_process.py](../src/ui/build_process.py) | 可取消的檔案對話框與編譯子行程 |
| [toolchain.py](../src/ui/toolchain.py) | 編譯命令、CompileResult、ELF驗證及source root選擇 |
| [config_form.py](../src/ui/config_form.py)、[yaml_format.py](../src/ui/yaml_format.py) | UI欄位與型別設定轉換、原始literal保留、YAML序列化 |
| [app.py](../src/ui/app.py) | 模擬控制、輸入路由、panel生命週期、step前後的觀察更新 |
| [window.py](../src/ui/window.py) | pygame event loop、視窗關閉／resize／失焦處理 |
| [workspace.py](../src/ui/workspace.py)、[dock_layout.py](../src/ui/dock_layout.py) | 分頁、分割樹、拖曳、焦點與各cell幾何 |
| [storage_controls.py](../src/ui/storage_controls.py)、[scroll_position.py](../src/ui/scroll_position.py) | 面板操作分派與捲動／翻頁規則 |
| [theme.py](../src/ui/theme.py) | 字型、主題色、Hart色、文字及面板繪製共用入口 |
| [speed_control.py](../src/ui/speed_control.py)、[arrow_repeat.py](../src/ui/arrow_repeat.py) | 播放速度／累積時間與方向鍵長按 |
| [mode_selector.py](../src/ui/mode_selector.py) | 固定位置的Cache模式選單與鎖定條件 |
| [goto_control.py](../src/ui/goto_control.py) | Address／Set定位、輸入驗證及錯誤覆蓋列 |
| [text_selection.py](../src/ui/text_selection.py)、[edit_menu.py](../src/ui/edit_menu.py) | 顯示文字反白與共用剪下／複製／貼上 |
| [system_layout.py](../src/ui/system_layout.py)、[system_layout_view.py](../src/ui/system_layout_view.py) | Config拓樸／路徑摘要與圖形呈現 |
| [cache_layout_view.py](../src/ui/cache_layout_view.py)、[system_layout_window.py](../src/ui/system_layout_window.py) | Cache bit／儲存結構圖與獨立視窗 |

各執行面板另見第5節。不要繼續擴大`App`或Launcher成為所有格式化、捲動與解析邏輯的集合；功能已有共用控制器時先沿用。

## 3. Launcher、設定與建置流程

### 3.1 兩種YAML不要混用

| 檔案類型 | 結構與用途 |
| --- | --- |
| 範例／使用者Config | 頂層為`system`、`imem`、`dmem`、`cache`等核心設定 |
| UI settings | 頂層為`paths`與`config`，同時保留工具路徑與表單值 |

Launcher使用`src/ui/config/last_settings.yaml`保存本機狀態；不存在時完整複製`default_settings.yaml`，包含所有paths，不只Config。如果default也不存在，程式才建立fallback預設。不要把`default_paths()`的偵測結果誤認為每次啟動都會覆蓋已保存路徑。

`src/ui/config`只追蹤`default_settings.yaml`與`real_settings.yaml`。`real_settings.yaml`是另存的設定檔，不是Launcher自動fallback鏈的一環。`last_settings.yaml`屬本機資料，不應加回Git或因測試而覆寫使用者內容。

`ConfigForm`保存輸入字串，再用schema轉成核心Config。容量literal如`64KiB`／`2^16`應能往返；不要在每次鍵入時將未完成輸入強制轉型。Cache的Sets是UI輸入，容量由Sets×Ways×Line size推導，YAML仍儲存`capacity_bytes`，不新增第二份可矛盾的sets值。

核心支援的欄位不一定都顯示在表單。UI限制1～4個Hart；`keeping_event`不作為使用者欄位，App強制設為0。新增欄位時必須讀取`ConfigForm`的schema、隱藏欄位及序列化規則，而不是只加一個Entry。

### 3.2 Compile與Run分開

Compile先讀取／驗證設定及paths，保存settings，再啟動worker。worker呼叫`build_program()`，由BuildProcess執行compiler subprocess，結果放入Queue。Launcher的`_poll()`在UI執行緒消費結果、更新log與訊息。

- worker不要直接畫pygame或修改view；UI更新透過結果queue。
- C需要Python、GCC、objdump、include、libc；小寫`.s`不需要include／libc。
- `.elf`可直接驗證／執行，不應要求使用者補齊C工具鏈。
- Compile會用目前Config建立System來驗證ELF配置，沒有執行guest。
- Run只開既有ELF；若Program是source，從Build folder找同stem的ELF，不會暗中重編。
- Compiler、Python、headers及libc需在同一OS／WSL環境使用；不要將Windows路徑直接交給Linux執行檔。

編譯失敗狀態為`BUILD FAILED`，modal顯示摘要，Build log保留完整診斷。取消／關閉時由現有BuildProcess與Launcher清理子行程，不另建無管理的背景工作。檔案選擇及Show layout也有poll／cancel流程，新增子工具應遵守同樣生命週期。

### 3.3 Config說明與布局

欄位說明聚焦用途、範例及存在的限制；使用`field_info(section, key)`取得section-specific文字，避免IMEM與DMEM共享key卻顯示錯誤範例。

`LauncherView.draw_config()`依換行後的hint數量計算列高。新增文字後須在窄視窗與長hint下檢查下一列Entry是否重疊；不要固定增加一大塊空白或用截字隱藏必要限制。Instructions密集欄位有自己的列高處理。

## 4. 執行控制與觀察更新

### 4.1 模擬時間與畫面時間

`App.update()`依SpeedControl算出應執行cycle數，再在當幀時間預算內呼叫`App.step()`。pygame loop限幀；這些都是主機播放控制，不是guest延遲。

`App.step()`的觀察順序很重要：

1. 保存暫存器／Cache前態，記錄現有DMEM access與各Hart來源位置。
2. 在`dmem.track_changes()`範圍內呼叫`System.step()`。
3. 捕捉模擬例外並保留現場，更新DMEM變更、access、Terminal等待對象。
4. 更新所有Cache及SourcePanel的紀錄，包含隱藏分頁。
5. 若錯誤或全部Hart完成，停止連續執行。

不能只對可見panel做第3、4步，否則切換Hart後會失去變更cycle或最後可讀來源。`draw()`可以更新顯示幾何與視窗位置，但不得推進System、消耗Console輸入或完成guest事件。

App將`system.config.system.keeping_event`改為0並清除全域`system.events`。面板觀察active與最近完成transaction，不能依賴全域歷史一定存在。一次step可完成多個0cycle事件；若要新增完整指令trace，必須設計觀察介面，不能從目前畫面資料假設歷史完整。

### 4.2 Reset與模式切換

模式選單只有未開始、cycle0、未執行且無錯誤時可變更。切換會以相同Loader與新Config重建System及storage panels，不是在舊Cache上直接換protocol字串。

Reset同時清除System與UI衍生狀態：方向鍵repeat、文字選取、menu、速度時鐘、Terminal草稿／捲動、panel follow／變更追蹤及錯誤訊息。新增panel或controller時要檢查Reset與模式重建兩條路徑。

## 5. 各面板資料來源與限制

| 面板 | 原始碼 | 目前責任與注意事項 |
| --- | --- | --- |
| Hart | [hart_panel.py](../src/ui/hart_panel.py)、[hart_status.py](../src/ui/hart_status.py) | 暫存器、PC、指令、階段及目前event；remaining是該event剩餘時間，不是整條指令 |
| Cache | [cache_panel.py](../src/ui/cache_panel.py)、[cache_rows.py](../src/ui/cache_rows.py) | Set／Way／Tag或Line／state／Updated／data；lazy可見列與增量變更追蹤 |
| Code | [source_panel.py](../src/ui/source_panel.py) | DWARF位置、source檔案快取、每Hart最後可讀位置 |
| Assembly | [disassembly_panel.py](../src/ui/disassembly_panel.py) | 從IMEM解碼當前ELF可執行區段；不是依賴objdump的執行trace |
| BUS | [bus_panel.py](../src/ui/bus_panel.py) | 進行中request、WAIT、phase及reserved lines；標題只顯示BUS |
| IMEM | [imem_panel.py](../src/ui/imem_panel.py) | ELF可執行blocks與各Hart PC；Address定位、follow選定Hart |
| DMEM | [memory_panel.py](../src/ui/memory_panel.py) | 真實DMEM的4-byte顯示列、symbol、實際存取範圍與變更；不是所有Cache的合成內容 |
| Terminal | [terminal_panel.py](../src/ui/terminal_panel.py)、[terminal_input.py](../src/ui/terminal_input.py) | Console display history、輸入Hart選擇、草稿、送出與捲動 |

### Cache

`Updated`是line的資料／tag／狀態實際改變的cycle，不是最後讀取時間。Cache在修改前呼叫`before_line_update()`；panel只擷取受影響line前態，step後比對。新增fill、失效、write-back或狀態轉換時不可漏掉通知。

非一致性Cache以V／VD／無效符號顯示；一致性模式以M／O／E／S／I顯示。完整狀態定義維護於[使用指南](usage.md)，不要另外發明與核心enum不一致的簡寫。

Cache follow顯示`follow: Hn`或`follow: off`。Go只接受十進位Set並把該Set定位到頂端；Way不是位址欄位，不能增加「依address找way」的錯誤選擇模型。T切Tag／Line，V切valid篩選。當前pending access的Set高亮與實際line更新框是不同訊號，不要混為一個「有寫入」標記。

### DMEM與IMEM

DMEM高亮依typed MEMORY event的address與size計算。16-byte fill／write-back涵蓋四個word列是正常行為，不應強制只亮一列。peer write-back使用`writer_hart_id`識別資料擁有者；一般事件沿用transaction Hart。

DMEM的value變更框來自`track_changes()`，與「存取中」背景分開。讀取也會高亮；寫入相同值不一定產生變更框。Cache dirty store尚未write-back時，DMEM內容可以維持舊值。

IMEM／DMEM使用十六進位Address定位，定位到對齊word作為頂端，停止follow；Home恢復跟隨選定Hart。DMEM以實際記憶體access追蹤，不是跟CPU PC。兩者顯示`follow: Hn`，不要改回`Hn follow:on`。

### Code與來源保留

各Hart獨立保存來源與捲動位置。進入libc等缺少原始碼的位置時，保留最後可讀來源，狀態列顯示目前解析失敗原因；不能為了顯示新檔名而清空仍有用的程式碼。

Shift+C切換Code／Assembly；手動捲動停止該檢視follow，Home恢復。follow資訊獨立列出，與Cache布局一致。Assembly反映當前PC，不是假裝存在的source歷史。

### Terminal與Console分工

Terminal只讀Console的`display_lines`，不消耗`output_lines`作繪圖。Console處理byte buffer、write／flush、輸入及紀錄；`TerminalInput.sync()`從`waiting_for_input`取得候選Hart，UI自行選擇，不由核心random派送。

- 多Hart等待時提供下拉選單；無等待對象時控制項變灰。
- 草稿與游標按Hart保存，切換對象不得把草稿送到另一Hart。
- Enter提交文字並加換行，Console紀錄input echo，後續輸出另起顯示行；UI沒有EOF按鈕。
- 程式可能只讀取部分已輸入byte，剩餘內容留在該Hart buffer；不要在UI按一次Enter就清空核心佇列。
- 手動捲動停止追蹤最新輸出，End恢復；輸入框焦點中的方向鍵應編輯文字而非捲動panel。

## 6. 輸入、焦點與文字操作

### 6.1 事件優先順序

`window.handle_event()`先處理close、方向鍵repeat與menu等通用事件，再將鍵盤交給App。`App.handle_key()`的主要順序是：edit menu→focused Go→Terminal input→speed editor→text selection→mode menu→全域快捷鍵／panel操作。

新的文字編輯器必須在全域Enter、Space、R、Q之前消費事件，否則輸入文字可能意外Run、Reset或返回Launcher。文字內容由`TEXTINPUT`接收，不要只用KEYDOWN推導字元。失焦時清除drag、repeat、編輯狀態與Space hold。

方向鍵長按由ArrowRepeat管理；不要對全部pygame按鍵啟用重複，避免Enter／Reset連發。Space另外有hold執行語意，KEYUP必須停止對應狀態。

### 6.2 共用剪下／複製／貼上

選單順序固定為Cut、Copy、Paste。不可用的操作顯示淺灰；唯讀面板可Copy，但不能Cut／Paste。Entry保留標準游標、選取及clipboard行為，右鍵位置、選取區與輸入游標需同步。

面板文字透過`theme.draw_text()`與TextSelection的capture記錄可見文字及幾何。直接font render的新文字若未接入紀錄，可能看得到卻無法選取。裁切或覆蓋文字不應仍留在可選取紀錄。

目前選取以畫面已繪製文字為基礎，不能假設可跨捲動頁複製所有歷史。若新增全文匯出，應做明確功能，而不是在draw偷偷讀取全部Cache或Terminal歷史。

## 7. 幾何、定位與主題規則

- `DockLayout`保存分割樹，`Workspace`管理tab與cell焦點；不要讓單一panel重新排列其他panel。
- 依傳入rect計算可見列與裁切範圍，避免使用全視窗固定座標。小尺寸不能產生負寬度或把Go推出面板。
- 操作提示放主內容下方且獨立一列；底部定位只有label、輸入框與Go，不加另一行格式說明。
- Go固定在最右側；錯誤顯示於上一列，覆蓋操作提示，而非擠壓輸入框或改變按鈕位置。
- 有Go錯誤時不要先畫hint再蓋掉：Cache／IMEM／DMEM須停止記錄被覆蓋hint，避免反白選到不可見文字。編輯輸入清錯後恢復hint。
- 位址／資料使用既有hex格式，不新增decimal顯示切換；Cache Set定位維持十進位。
- Mode selector位置固定，沒有P快捷鍵；不要從舊截圖恢復已移除的操作。
- 使用`theme.py`的文字、弱化、錯誤與Hart色；Hart色識別來源，stage色識別階段，兩者不要互相取代。
- FETCH、DECODE、EXECUTE、MEMORY_ACCESS、WRITE_BACK使用不同stage色；EXITED用弱化色。Terminal也沿用Hart主題色。

ScrollPosition與各panel目前採固定頁首翻頁；上下移動一列、左右移動一頁，最後不足一頁不倒退補滿。DMEM改變欄數時保留第一筆位址，再換算頁與頁內偏移。不要為了填滿畫面而使Go定位目標離開頂端。

## 8. 效能與可觀察性要求

使用者曾遇到放大Cache後UI明顯變慢，目前已有增量與lazy顯示設計。新增功能應維持：

| 資料 | 現有策略 | 不應加入的每幀／每cycle工作 |
| --- | --- | --- |
| Cache | mutation前通知、受影響line snapshot、valid／changed索引、CacheRows可見切片 | 全Cache deepcopy、掃描所有Set找變更、先格式化所有列再slice |
| DMEM | `track_changes()`回報改變byte，換算word；只繪製可見範圍 | 每步比較整塊Memory或格式化完整address space |
| Event | 每task已觀察位置cursor，只處理新events | 每次draw重掃所有歷史WAIT或重新開啟無限`system.events` |
| Source | 按路徑快取檔案內容，各Hart記錄位置 | 每幀重讀source檔或執行objdump |
| Terminal | 以可見範圍顯示歷史 | 為了顯示最後一頁遍歷所有舊行 |

Cache observer與Go callback使用弱參照等機制，模式重建後舊panel應可回收。不要用新增closure永久持有已丟棄的App／panel。

「不全掃描」不表示零成本：初始化、Reset、真正flush或大量line變更仍可能按容量工作；Console歷史與單條長WAIT transaction仍未設上限。改良時先量測觸發點，分清建構成本、每cycle成本與每幀成本。

單次`System.step()`若陷入零cycle無限guest迴圈，App的幀deadline也無法中斷它；這是核心進度控制問題，不應靠調低pygame FPS掩蓋。

## 9. 常見修改工作流程

### 新增Config欄位

1. 先在核心Config定義語意與驗證，確認它不是只屬於view的狀態。
2. 檢查ConfigForm的schema、typed conversion、literal、defaults與隱藏欄位；只在需要時加入SECTIONS／CHOICES／field info。
3. 更新適用的預設settings與YAML往返測試；不要修改使用者last_settings。
4. 若影響時序，更新System layout模型與圖上cycle標示。
5. 在820×620與較大視窗驗證換行、捲動、欄位可達；使用者說明只寫用途、範例、限制。

### 新增面板或顯示欄位

先決定資料所有者、刷新時機與Reset行為。簡單格式欄位放panel；新可觀察核心狀態由typed資料提供，不解析message字串。需要獨立分頁才擴充DockLayout／Workspace page mapping及App路由。

繪製走共用theme與text capture；輸入走既有Entry／menu；捲動走既有規則。測試隱藏分頁仍追蹤、拖曳後焦點、窄panel裁切、模式重建與關閉清理。

### 修改follow或Go

列出「跟隨誰、依哪種事件、何時停止、Home如何恢復、Reset如何重設」。區分viewport與模擬state；Go失敗不能變更cycle、PC或有效資料。Address與Set解析規則不可為方便而共用成相同進位。

測試定位首筆／末筆、非法輸入、範圍外、錯誤→編輯恢復、Go幾何不動，以及錯誤覆蓋列不能複製到隱藏hint。

### 修改layout圖

System layout是Config快照，不是live data flow動畫。cycle放在edge或node內，並由`system_layout.py`提供目前模型的數據；無競爭公式不可標成含排隊的總耗時。

Cache圖呈現bit格、不同顏色及區段下方bit數／用途；依Config計算Tag／Set／Offset，Way是set內候選列，不是地址bit欄位。1個Set時索引0 bits，4-byte對齊不代表byte offset從地址格式消失。圖形用現有pygame繪製，不引入靜態圖片取代可配置內容。

## 10. 測試與畫面驗證

在同一Python環境確認pygame-ce、PyYAML、pyelftools與pytest可用。`import pygame`對應套件可為pygame-ce；不要因pip中沒有名為pygame的distribution就判定圖形依賴不存在。Windows Python與WSL Python的套件互不共用。

### 10.1 測試選擇

| 改動 | 相關測試 |
| --- | --- |
| Launcher／表單／設定 | `test_launcher.py`、`test_launcher_layout.py`、`test_ui_config_help.py`、`test_real_settings.py`、`test_ui_yaml_format.py` |
| Build／dialog／關閉 | `test_compile.py`、`test_launcher_dialog.py`、`test_ui_shutdown.py` |
| Dock／cell／resize | `test_ui_workspace.py`、`test_ui_code_cell.py`、`test_ui_window_resize.py`、`test_ui_memory_resize.py` |
| 鍵盤／選取／速度 | `test_ui_arrow_repeat.py`、`test_ui_text_selection.py`、`test_ui_speed.py`、`test_ui_space.py` |
| Go／follow／翻頁 | `test_ui_goto.py`、`test_ui_goto_feedback.py`、`test_ui_cache_follow.py`、`test_ui_memory_follow.py`、`test_ui_paging.py` |
| 狀態與資料變更 | `test_ui_status.py`、`test_ui_bus.py`、`test_ui_cache_updated.py`、`test_ui_memory_writes.py` |
| Code／IMEM／Terminal | `test_ui_source_retention.py`、`test_ui_disassembly.py`、`test_ui_imem.py`、`test_ui_terminal.py`、`test_ui_stdin.py` |
| 效能 | `test_ui_performance.py` |
| 圖與文件 | `test_system_layout.py`、`test_ui_cache_layout.py`、`test_doc_screenshots.py`、`test_usage_docs.py`、`test_development_docs.py` |

多數UI測試使用pygame Surface與dummy driver，不需要真的操作桌面。Linux／WSL可用：

```bash
SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy python3 -B -m pytest tests/test_ui_goto_feedback.py tests/test_ui_config_help.py -q
SDL_VIDEODRIVER=dummy SDL_AUDIODRIVER=dummy python3 -B -m pytest tests/test_ui_performance.py -q
```

部分測試用unittest撰寫，可用`python3 -B -m unittest tests.test_ui_goto_feedback tests.test_ui_config_help -v`；這不代表pytest函式測試也會被unittest執行。部分測試匯入外部ELF fixtures，缺檔應明確回報，參見[核心手冊](development-emulator.md)。

以上是驗證入口，不是全套通過聲明。先建立修改前baseline；遇到舊欄位名稱或環境缺依賴，分開記錄，不為了讓本次UI測試通過而順手更動核心模型。

### 10.2 人工互動矩陣

- 1Hart與4Hart；No cache與一致性模式；Paused、Running、Finished與錯誤現場。
- Launcher最小尺寸、執行視窗窄panel、拖曳分割、切換隱藏tab、連續resize。
- 方向鍵單按／長按／失焦；文字框中的Space、Enter、R、Q不可穿透成全域操作。
- 右鍵menu的游標與反白位置；Cut／Copy／Paste啟用狀態；被裁切與覆蓋文字不可誤選。
- Compile成功／失敗／取消、Run不重編、Esc返回、叉號全關、子行程不殘留。
- stdin多Hart切換、草稿保留、空行提交、輸入後換行；Terminal手動捲動後不被新輸出拉回。
- 大Cache與長Terminal紀錄下，僅畫面捲動／切tab不應改變System.cycle或造成全儲存掃描。

### 10.3 更新文件截圖

使用[tools/capture_docs.py](../tools/capture_docs.py)由真實UI繪製；從專案根目錄執行：

```bash
python3 -B -m tools.capture_docs --launcher-only
python3 -B -m tools.capture_docs --build
```

第一個命令只更新Launcher圖片；第二個包含建置及完整capture，先確認工具鏈與本機paths。工具使用臨時Launcher設定，不應覆寫使用者last_settings。

capture會更新`docs/images`既有PNG，執行前確認任務需要哪些圖，執行後檢查Git diff。每張usage圖只框當段正在說明的1～2個重點，圖下直接說明操作目的，不寫「紅框是…」。修改`USAGE_HIGHLIGHTS`時同步檢查圖片尺寸、框線座標與引用測試。

實際開圖檢查裁切、按鈕可見、hint重疊與主題色；只通過像素／尺寸測試不足以證明布局正確。

## 11. 後續改良與交付準則

可優先改善App觀察更新與view的界線、明確的有界歷史策略，以及從核心取得完整事件的訂閱介面。這些是改良方向，現在沒有完整的event subscription或背景模擬worker；不要在新panel中假設它們已存在。

若搬到背景模擬執行緒，需要另外設計snapshot、輸入命令佇列、取消與一致性邊界；直接讓pygame繪製同時讀取正在變動的Cache，會破壞目前單執行緒觀察假設。此類改動應獨立規劃，不附帶在文字或布局任務中。

交付時列出修改檔案、可見行為、實際測試與未驗證範圍。保留現有worktree修改，不自動push、清除本機設定或重建所有截圖。純UI修改應能說明為何不改變核心結果與cycle；跨核心需求則同時依Emulator手冊驗證。
