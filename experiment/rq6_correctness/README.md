# RQ6：正確性驗證

RQ6驗證C程式輸出、Cache一致性與atomic行為。
執行方式與測試資料集中於本目錄，總覽見[實驗說明](../README.md)。
目前不包含原版完整的checker故障注入、轉移表涵蓋率或全配置掃描，不能將既有案例通過視為那些項目也已完成。

每個子資料夾是一個測資。目前共**30種**：1～10為單Hart，11～20為Cache一致性測試，
21～30為3／4 Harts的多階段shared／unshared混合工作負載與atomic測試。
每組都包含完整的native／RISC-V原始碼、設定、編譯產物、執行檔與實際輸出。

| 順序 | 資料夾 | 練習內容 |
| --- | --- | --- |
| 1 | `01_hello_world` | 標準stdout、程式進入與結束 |
| 2 | `02_arithmetic` | 有號加減乘除、負數餘數、無號位元運算與位移 |
| 3 | `03_branch_loop` | for、if/else、奇偶分支、條件累加 |
| 4 | `04_array_stats` | 陣列讀寫、最小／最大值、prefix sum |
| 5 | `05_string_ops` | 字元存取、strlen／strcpy／strcat／strcmp、字串反轉 |
| 6 | `06_bubble_sort` | 函式與指標、雙層迴圈、負數與重複元素交換排序 |
| 7 | `07_matrix_multiply` | 3×3矩陣、三層迴圈、索引計算與checksum |
| 8 | `08_recursive_fibonacci` | 遞迴呼叫、stack、返回值、共享呼叫計數 |
| 9 | `09_shortest_path` | Dijkstra、圖的鄰接矩陣、最小節點選取與距離更新 |
| 10 | `10_sudoku` | 9×9 Sudoku、遞迴回溯、bit mask、狀態復原與解答驗證 |

第1～10組使用標準C，無對齊巨集或inline assembly。兩份程式的計算邏輯相同，
僅入口參數不同；不使用原生多執行緒。第2～9組預留4KiB stack、最多1,000,000 cycles，
保持MSI、1KiB L1、16 Byte line、2-way LRU，方便在相同設定下觀察。
`tests/test_dataset.py`另以固定正確答案驗證輸出，不只比較兩邊是否相同。

第10組使用8KiB stack、最多10,000,000 cycles，其餘記憶體／Cache設定相同。
依序嘗試數字1～9，失敗時還原board與row／column／box bit mask；
共4,209次遞迴呼叫、4,157次回退。程式與測試會驗證每列、每欄、每個3×3宮
都是1～9，且不改變題目原有數字。目前指定設定下為1,635,093 cycles、exit 0，
native／RISC-V stdout完全一致；這組會比前九組花更多模擬時間。

```text
01_hello_world/
├── main.c           # Linux 原生 C，main(void)
├── main_risc.c      # RISC-V C，main(hartid, num_cores)
├── config.yaml      # 模擬器設定，1 Hart
├── build/           # 組語、object、map、反組譯、runtime 與執行紀錄
├── bin/
│   ├── main         # WSL/Linux 原生執行檔
│   └── main_risc.elf # RV32IMA 裸機 ELF，需由模擬器執行
└── output/
    ├── main.txt
    └── main_risc.txt
```

在WSL的v2根目錄重新編譯、執行並比對stdout：

```bash
python -B -m experiment.rq6_correctness.run experiment/rq6_correctness/01_hello_world
```

也可以在`experiment/rq6_correctness`目錄直接執行：

```bash
cd "/mnt/d/RISC Emulator/rvoch-v2/experiment/rq6_correctness"
./run.py 01_hello_world
```

其他測資只需換資料夾名稱，例如`./run.py 10_sudoku`。
在`experiment/rq6_correctness/`依序重建全部10組：

```bash
for case in 01_hello_world 02_arithmetic 03_branch_loop 04_array_stats \
            05_string_ops 06_bubble_sort 07_matrix_multiply \
            08_recursive_fibonacci 09_shortest_path 10_sudoku; do
    ./run.py "$case" || break
done
```

若要像一般指令一樣省略`./`，在目前終端加入PATH：

```bash
export PATH="$PWD:$PATH"
run.py 01_hello_world
```

PATH設定只影響目前終端。若執行權限遺失，可執行`chmod +x run.py`；
也可使用不需要執行權限的`python run.py 01_hello_world`。

可用`--cc`、`--riscv-cc`、`--objdump`、`--picolibc`指定工具。
原生GCC使用WSL系統標準庫；RISC-V使用既有compiler與Picolibc。
runner不變更UI設定、不複製舊專案測資。第11～30組的`main.c`使用pthread，
每個執行緒對應一個Hart；`main_risc.c`由模擬器啟動各Hart。
兩份C的行為須由測資作者維持對應；config必須有有限的max_cycles。

`output/*.txt`是實際執行時取得的原始stdout bytes，不加Hart前綴，不補換行。
模擬器的Hart訊息、cycle／exit code在`build/main_risc.run.log`；編譯log
在`build/compile.log`，原生stderr在`build/main.stderr.log`。
重跑會覆寫此測資的同名產物與結果。第1～10組需兩邊exit成功且stdout完全相同；
第11～30組另按下面的case-specific規則檢查。

只執行原生版本：`./experiment/rq6_correctness/01_hello_world/bin/main`。
UI請選`bin/main_risc.elf`與此測資的`config.yaml`後按Run。

## 第11～20組：多Hart Cache

| 編號／資料夾 | Harts | 測試重點 |
| --- | --- | --- |
| `11_read_shared` | 2 | 共用唯讀資料；MESI／MOESI的E → S |
| `12_private_write` | 2 | 不同cache line的私有寫入；E → M |
| `13_write_invalidate` | 2 | 共享副本寫入升級，其他副本失效 |
| `14_dirty_share` | 2 | M → S寫回；MOESI的M → O保留髒資料 |
| `15_ownership_handoff` | 2 | 寫入所有權在兩個Hart間轉移 |
| `16_false_sharing` | 2 | 同一line中不同word的寫入與假共享 |
| `17_invalidate_fanout` | 4 | 一次寫入使三個讀者副本失效 |
| `18_dirty_eviction` | 2 | 超過128 Byte Cache容量，髒line淘汰寫回 |
| `19_owner_upgrade` | 3 | MOESI的O → M，並使兩個共享讀者失效 |
| `20_token_ring` | 4 | 四輪輪流遞增，同一line的所有權反覆轉移 |

每組都有`main.c`、`main_risc.c`、`config.yaml`，編譯產物仍在`build/`，
兩個執行檔在`bin/main`、`bin/main_risc.elf`。runner編譯一次後使用同一ELF跑四種模式：

| 模式 | 設定 | 實際輸出 |
| --- | --- | --- |
| 非一致性Cache | `use_cache: true`、`protocol: NONE` | `output/cache.txt` |
| MSI | `use_cache: true`、`protocol: MSI` | `output/msi.txt` |
| MESI | `use_cache: true`、`protocol: MESI` | `output/mesi.txt` |
| MOESI | `use_cache: true`、`protocol: MOESI` | `output/moesi.txt` |

這裡的`NONE` **不是停用Cache**。runner只在記憶體中切換設定，不修改`config.yaml`。
除了第18組外，預設為4KiB Cache；全數使用16 Byte line、2-way LRU、4KiB/Hart stack。
最大執行1,000,000 cycles，原生程式有120秒timeout。

### 共享結果與固定輸出順序

各Hart執行測試後，先將兩個觀察值寫入`shared.result[hartid][0..1]`，
再增加完成計數。**只有Hart 0**等待所有Hart完成，按Hart ID順序印出：

```text
h0: 12 13
h1: 13 14
h2: 14 15
h3: 15 16
```

上述為第20組的一致性模式輸出；非一致性模式則每列為`hN: 3 4`。
第16組的兩欄是相鄰兩個word的觀察值，其餘是該Hart測試階段的前／後值。
所有結果都是實際執行取得，不由Python填入。

受測資料使用普通`volatile`讀寫；控制旗標、結果與完成計數使用GCC `__atomic_*`
內建函式，RISC-V編譯成AMO。`volatile`本身不提供同步或一致性保證。
控制區與受測資料位於不同cache line，避免同步操作刷新受測line。
沒有`_Alignas`或inline assembly；runner會確認假共享的兩個word確實在同一line。
此為指定模擬器／Cache設定的可重現測試，不是以非一致性Cache執行一般C程式的可攜保證。

### Case by case驗證

`run.py`的`check_11()`～`check_20()`分開檢查每組的精確輸出及Cache狀態證據。
11、12、18四種輸出相同；其餘非一致性模式預期保留舊值，不能視為一般輸出比對失敗。
三種一致性模式均需符合原生pthread程式的結果。
原生輸出與第1～10組相同，存入`output/main.txt`；加上四種Cache模式，
每組`output/`共五份結果，不再產生`build/native.reference.txt`。
每種模式另存`build/<mode>.run.log`（cycles、exit）及`build/<mode>.trace.json`
（受測line的狀態變化、私有line狀態、DMEM值）。狀態只觀察到所有Hart完成結果收集前，
不把最後printf引起的Cache活動當成測試證據；`keeping_event`固定為0。
`tests/test_coherence_dataset.py`會重跑模擬並測試檢查器能否拒絕錯誤輸出／缺失狀態。

```bash
cd "/mnt/d/RISC Emulator/rvoch-v2/experiment/rq6_correctness"
./run.py 20_token_ring

# 依序重編、執行並驗證第 11～20 組
for case in 1[1-9]_*/ 20_*/; do
    ./run.py "$case" || break
done
```

## 第21～30組：混合資料與多種Atomic

這十組不是單次原子操作展示。每組含獨立scratch計算、普通共享資料讀寫、
多個同步階段或重複迭代，以及實際參與演算法的原子操作。
奇數編號使用**3 Harts**，偶數編號使用**4 Harts**；原生程式使用相同數目的pthread。

| 資料夾 | 工作量／階段 | 核心atomic用途 |
| --- | --- | --- |
| `21_parallel_histogram` | 每核64個樣本，私有checksum、共享4-bin histogram、結果合併 | fetch-add計數，fetch-or完成集合 |
| `22_ticket_lock` | 每核4輪、64個私有資料更新，共16次臨界區 | fetch-add領號／放行，保護普通共享累加器 |
| `23_cas_work_queue` | 三核競爭領取16個工作，驗證完整性與唯一性 | CAS工作分配、CAS成敗測試、fetch-or已領工作集合 |
| `24_graph_bitset` | 8頂點圖、8輪frontier展開，分散處理頂點 | OR frontier／visited、AND剩餘集合、XOR活動校驗、exchange換代 |
| `25_producer_consumer` | 8-slot ring、24筆資料，producer／consumer／auditor各一核 | 原子sequence控制重用與背壓，累加產出／消費數與checksum |
| `26_tiled_matmul` | 8×8矩陣，每核計算2列，共512次乘加 | ADD歸約、OR完成列、CAS最大值 |
| `27_signed_unsigned_reduce` | 192個正負／邊界樣本，四種極值加checksum歸約 | CAS signed／unsigned min/max、XOR、ADD |
| `28_double_buffer_stencil` | 16個週期邊界格點、8輪、128次更新 | 多階段barrier、exchange重置歸約、ADD總量／完成數 |
| `29_cas_bank_transfer` | 三個共享帳戶，每核8次轉帳，另有私有ledger | 雙鎖CAS（依帳戶序避免死鎖）、exchange解鎖、ADD統計；檢查失敗CAS |
| `30_parallel_merge_sort` | 64筆資料，4個私有insertion sort → 2個pair merge → 1個final merge | OR排序完成集合、AND消耗任務集合、ADD工作完成數 |

CAS在目前RV32IMA GCC工具鏈會展開成`lr.w`／`sc.w`迴圈。
第27組用CAS實作min/max，**不是**宣稱直接執行`amomin.w`／`amomax.w`。
runner會收集各Hart實際走到的atomic指令種類，檢查該case必要的種類，
並寫在`build/<mode>.run.log`的`atomic_ops`。

### 記憶體與輸出

- `shared.data`：普通cached shared payload。
- `private_data[hartid]`：只由該Hart存取的scratch／ledger；不是靠atomic包裝的payload。
- `atomic_values`、`gates`：獨立於payload的同步、工作分配、歸約資料。
- `result[hartid][8]`：最終共享結果陣列。全部完成後只由Hart 0按Hart ID輸出。

每個barrier使用獨立phase counter，不在仍可能有等待者時重設同一個counter。
預設8KiB、16 Byte line、4-way LRU，保留工作集以隔離一致性差異；
每核4KiB stack、32KiB IMEM、64KiB DMEM、最多2,000,000 cycles。
這些case的`NONE`預期值針對附帶設定，不是所有Cache容量／排程的通用結論。

每組都實際執行原生及四種模擬，輸出仍為五份：
`main.txt`、`cache.txt`、`msi.txt`、`mesi.txt`、`moesi.txt`，全在`output/`。
每列格式為`hN: v0 v1 v2 v3 v4 v5 v6 v7`，八欄意義依case如下：

| 編號 | 八欄（依序） |
| --- | --- |
| 21 | 私有checksum、樣本數、bin0、bin1、bin2、bin3、可見payload合計、完成bitmask |
| 22 | 私有checksum、取得鎖次數、next ticket、serving ticket、可見共享計數、原子累加、私有首值、私有尾值 |
| 23 | 固定私有checksum、工作總和、完成數、領取cursor、可見工作總和、可見工作mask、全域領取mask、錯誤數 |
| 24 | 私有鄰接mask合計、處理頂點數、visited mask、remaining mask、XOR校驗、可見處理集合、輪數、處理邊數 |
| 25 | 私有checksum、產出數、消費數、消費checksum、可見ring合計、slot0、slot7、產出checksum |
| 26 | 私有分塊合計、原子全域合計、可見矩陣合計、完成列mask、最大值、可見對角合計、完成cell數、私有首值 |
| 27 | 私有合計、signed min、signed max、unsigned min、unsigned max、XOR、可見payload合計、原子總和 |
| 28 | 私有最後一輪合計、原子最後一輪總和、可見最後buffer合計、私有歷史合計、首格、尾格、輪數、總更新數 |
| 29 | 私有餘額、可見帳戶0、帳戶1、帳戶2、加權checksum、轉帳次數、轉帳金額合計、已驗證失敗CAS次數 |
| 30 | 私有排序區合計、可見合計、最小、最大、索引加權checksum、相鄰逆序數、sort工作數、merge工作數 |

第27組unsigned極值以相同32-bit位元的signed十進位輸出；`-1`代表`0xffffffff`。
第23組的工作分配取決於排程：非一致性模式的私有可見mask不硬寫成固定分工，
而是逐核檢查checksum對應該mask，並檢查三個mask不重複且聯集涵蓋全部16個工作。
三種一致性模式皆必須看見全部工作，並與實際原生輸出完全相同。
其餘case透過`mixed_expected.py`的有限reference model檢查精確結果，
`run.py`的`check_21()`～`check_30()`逐case指定驗證與所需atomic指令。
非一致性Cache即使使用lock/barrier，也不會自動使普通payload的其他快取副本失效。

```bash
cd "/mnt/d/RISC Emulator/rvoch-v2/experiment/rq6_correctness"
./run.py 30_parallel_merge_sort

for case in 2[1-9]_*/ 30_*/; do
    ./run.py "$case" || break
done
```
