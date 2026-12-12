# RVCOH v2 與原版：架構與參數的概念差異

比較版本：原版 `../rvcoh-main`（HEAD `d49965e`）與 v2 的 `src/`。操作步驟見 [使用方法](usage.md)。

兩者共同目標是讓多個 RV32 Hart 執行程式，每個 Hart 可有 private L1 data cache，並觀察 shared DMEM 與 cache coherence。v2 調整了執行時間、資源占用模型、參數與 UI 工作流程。

## 1. 執行模型：整筆交易占用，改為分階段等待

原版採固定的全域 cycle 流程：先完成 Bus 交易、輪流推進各 Hart、Bus 再挑下一個請求。Cache miss／Upgrade 進入 Bus queue；Bus 選中後完成該筆狀態與資料操作，再保持 busy 到延遲結束。

v2 將每個 Hart 的指令執行視為會分階段暫停、恢復的工作。CPU、Cache、Bus、DMEM 在需要等待時產生事件，系統依事件所需 cycles 決定何時繼續；後續資料與狀態操作在對應等待之後發生。

概念上，原版偏向「交易選中時套用效果，再等待整筆成本」，v2 偏向「流程走到哪裡，就等待那個元件的成本」。因此相同程式可能在不同 cycle 才看見狀態或資料變化。

v2 每個 Hart 依序完成 Fetch／Decode／Execute／Memory／Write-back，再執行下一條指令。

## 2. Bus：全域單一忙碌資源，改為可重疊請求

| 概念 | 本機原版 | v2 |
| --- | --- | --- |
| Bus 同時處理數 | 一筆，其他 Hart 排隊 | 不同請求可重疊等待 |
| 選擇下一筆 | Round-robin queue | 沒有同等的全域仲裁 queue |
| 衝突保護 | Bus 全域序列化 | Coherence line reservation；衝突 line 才等待 |
| 傳輸成本 | 依資料來源、Upgrade 與 jitter 決定 | 分 request 與 response 固定延遲 |

v2 的 Bus 時間成本採每筆請求獨立計算，不配置全域傳輸占用或每 Byte 序列化時間。

同一 line 的 coherence 交易互斥，不同地址請求可以重疊。DMEM 的 atomic／reservation 另有範圍保護。

## 3. No cache 與無 coherence Cache 是兩種模式

原版的 No cache 是功能式參考路徑：每輪每個 Hart 執行一整條指令，直接存取 DMEM；該路徑不模擬正常 cached Bus 的延遲。

v2 的 No cache 仍走有時間成本的 CPU → Bus → DMEM 路徑，只是不建立 private Cache。因此即使關閉 Cache，request／response 與 DMEM 延遲仍有效。

v2 另外提供 Cache（無 coherence）模式：每個 Hart 有自己的 write-back Cache，各副本獨立保留資料；跨核共享存取可能讀到本地舊值。

比較版本中的原版實作 MSI／MESI，MOESI 為預留選項；v2 提供 MSI／MESI／MOESI 的執行路徑。

## 4. 延遲參數：由交易類型改為工作階段

| 參數概念 | 本機原版 | v2 |
| --- | --- | --- |
| DMEM 存取 | 一個 `dmem.latency` | `read_latency` 與 `write_latency` |
| 本地 Cache 存取 | YAML 沒有獨立 lookup 延遲欄位 | `cache.lookup_latency` |
| Coherence snoop | 屬於 Bus 選中交易時的處理 | `cache.snoop_latency` |
| Cache-to-cache | 獨立 `bus.c2c_latency` | request + snoop + response |
| Upgrade | 獨立 `bus.upgrade_latency` | request + snoop + response，沒有資料搬運／DMEM read |
| 指令 Execute | 程式內的逐指令基準成本 | `instruction.latency` 可逐指令設定 |

v2 分別設定 Cache lookup／snoop、Bus request／response 與 DMEM read／write 延遲；`instruction.latency` 則設定指令本身的 Execute 成本。

各階段的工作如下：

- Lookup：發起端對本地 Cache 的查詢／存取，hit 與 miss 都支付。
- Request：請求或控制訊息送達；不包含對端 Cache 狀態處理。
- Snoop：參與 Cache 查詢 tag、處理 coherence 狀態；沒有副本也要查詢。同組 Cache 並行等待，不把延遲乘 Hart 數。
- Response：資料或完成確認回傳；寫入和 Upgrade 也有確認成本。
- DMEM read／write：主記憶體的方向性操作成本，與 Bus 延遲分開。

Cache-to-cache 路徑的延遲為 `bus.request_latency + cache.snoop_latency + bus.response_latency`，分別代表取資料請求、對端探測與資料回傳。發起端的 `cache.lookup_latency`、衝突等待及協定要求的 dirty writeback 另外計算，不再疊加獨立的 C2C latency。

一般 clean miss 的總成本由 lookup、request、必要 snoop、DMEM read 與 response 組成；dirty victim 會多出寫回路徑。Upgrade 只處理權限，省略 DMEM read。沒有對端 Cache 時 snoop 時間為 0。

這些成本目前不隨 payload 大小而增加，所以較大的 line 即使搬運更多 Byte，也不會自動增加 Bus cycles。容量、line size、way 仍會改變 hit／miss 行為，但不會自動推導 SRAM 或線路的物理延遲。

## 5. 記憶體與 atomic

v2 將 IMEM／DMEM base address 納入設定，並要求與 linker／ELF 一致；容量與每 Hart stack 則決定程式是否能載入。原版的設定主要提供容量與 stack，base 由既有記憶體布局決定。

v2 的 AMO 在 DMEM 端以受保護的 read-modify-write 執行，延遲為 read + write。Coherent Cache 先處理相關 dirty 副本與失效，避免在主記憶體操作舊資料。LR／SC 分別支付 read／write；SC 在完成時檢查 reservation，即使失敗也支付 write 延遲。

普通 Cached store 更新本地 write-back Cache；AMO 則走上述受保護的 DMEM 路徑。

## 6. Cache 幾何與替換策略

容量、line size、way 的基本含義沒有改變：容量等於 set 數 × way 數 × line size。

| 原版欄位 | v2 主要欄位 |
| --- | --- |
| `l1d.size` | `cache.capacity_bytes` |
| `l1d.line_size` | `cache.line_size_bytes` |
| `l1d.assoc` | `cache.associativity` |

v2 載入設定時接受上述 `l1d` 幾何別名，輸出使用 `cache` 名稱。容量字串新增 `B`，`16B` 與 `2^4` 均可表示 16 Byte。

原版 Cache 的 replacement policy 預設為 LRU；v2 將 LRU／RANDOM 與 Cache seed 提供為設定欄位，預設同樣是 LRU。

## 7. 編譯與平台服務

原版主要建置流程以專案 runtime、固定 linker／startup，以及 `mini_lib`／`rvcoh.h` 等小型支援程式為基礎。

v2 的 compiler 是獨立的參數化工具：由外部指定 GCC、objdump、標頭、Picolibc 與輸出位置；linker／startup 可自訂或生成。C 函式庫採 Picolibc，stdout 透過生成的轉接程式接到模擬器。

兩者產物皆為 RISC-V 裸機 ELF。v2 由 Picolibc 提供 C 函式，平台服務目前接入 stdout 與 exit。

## 8. 設定、觀測與資料保留

v2 將「UI 路徑設定」與「模擬器 Config」分開：最後設定可保存使用者路徑；Defaults 只還原 `config:`，不重設工具鏈與程式位置。載入欄位先保留字串寫法，直到使用時才轉成型別。

Cache 模式在進入模擬器後、執行前選擇，可切換 No cache、Cache（無 coherence）、MSI、MESI 或 MOESI。

原版 System 內建統計、miss classifier 與可選 coherence checker；v2 的實驗計數在實驗腳本中另行處理。Miss 計數依 Cache 存取結果累計，WAIT 記錄資源等待。

v2 的事件描述時間與觀測資訊，`EventOperation` 提供操作分類。資料操作由元件流程負責，協定狀態轉換由 coherence 邏輯決定。

v2 每個 Hart 保留最新完成的 transaction 與執行中的 transaction，供面板呈現目前狀態。

執行中指令的 transaction events 與 stdout 歷史會隨事件及輸出累積。

## 9. 實驗設定

比較實驗時固定 ELF、Hart 數、Cache 幾何、replacement 與延遲設定，再逐項改變研究參數。編譯器與最佳化會影響指令及資料存取，Bus 並行模型則影響交錯與等待時間。

`real_settings.yaml` 集中保存延遲參考值，設定依據見檔案註解。UI 的 cycles/s 獨立控制播放速度。

以上概念依本機原版的 `rvcoh/config.py`、`system.py`、`snoop_bus.py`、`bus.py`、`cache.py`，以及 v2 的 [設定](../src/config)、[系統](../src/system.py)、[Bus](../src/bus)、[Cache](../src/cache)、[編譯器](../src/compiler) 實作整理。
