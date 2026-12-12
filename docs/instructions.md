# 支援指令：種類、意義與行為

本文件依目前解碼器與執行程式整理，共 **58 種指令**。

| 指令群組 | 數量 | 用途 |
| --- | ---: | --- |
| RV32I 基本整數指令 | 39 | 整數運算、位元操作、分支、跳躍、讀寫記憶體、FENCE、ECALL |
| M 整數乘除法 | 8 | 乘法、除法與餘數 |
| A word atomic | 11 | LR／SC 與不可分割的 read-modify-write |

## 1. 閱讀方式與共同規則

- `rd`：目的暫存器；`rs1`、`rs2`：來源暫存器。
- `R[x]`：暫存器 x 的值；`PC`：目前指令位址；`M[a]`：位址 a 的記憶體值。
- `imm`：立即數；一般 I／S 型立即數為帶符號 12-bit，位移立即數另使用 5-bit。
- `u20`：組語中的高位立即數，使用時左移 12 位；`offset`：相對於目前 PC 的 Byte 位移。
- `signed(v)`：將 32-bit 位元內容視為二補數有號整數；`unsigned(v)`：視為無號整數。
- 暫存器為 32-bit，寫入時保留低 32 位；`x0` 恆為 0，對它的寫入不改變其值。
- 指令長度為 4 Byte。一般完成後 `PC ← PC + 4`；跳躍、成立的分支與 exit 依下文處理。
- 資料採 little-endian。Byte 存取可使用任意位址，halfword 須對齊 2 Byte，word 須對齊 4 Byte；指令位址須對齊 4 Byte。

下表的 R／I／S／B／U／J 是指令編碼格式。Atomic 使用 R 型欄位並帶有 `aq`／`rl` 位元；FENCE／ECALL 使用各自的專用欄位。

## 2. 整數算術與比較

| 指令 | 格式／語法 | 意義與行為 |
| --- | --- | --- |
| `ADD` | R：`add rd, rs1, rs2` | 加法：`rd ← R[rs1] + R[rs2]`。 |
| `SUB` | R：`sub rd, rs1, rs2` | 減法：`rd ← R[rs1] - R[rs2]`。 |
| `ADDI` | I：`addi rd, rs1, imm` | 立即數加法：`rd ← R[rs1] + imm`。 |
| `SLT` | R：`slt rd, rs1, rs2` | 有號小於：`signed(R[rs1]) < signed(R[rs2])` 時寫入 1，否則 0。 |
| `SLTU` | R：`sltu rd, rs1, rs2` | 無號小於：`unsigned(R[rs1]) < unsigned(R[rs2])` 時寫入 1，否則 0。 |
| `SLTI` | I：`slti rd, rs1, imm` | 有號比較暫存器與立即數，小於時寫入 1，否則 0。 |
| `SLTIU` | I：`sltiu rd, rs1, imm` | 立即數先符號延伸為 32-bit，再與暫存器作無號比較，小於時寫入 1，否則 0。 |

加減法溢位直接保留低 32 位。例如 `0xffffffff + 1` 的結果為 0。`SLTIU` 的立即數不是零延伸：`imm = -1` 會以 `0xffffffff` 參與無號比較。

## 3. 位元邏輯與位移

| 指令 | 格式／語法 | 意義與行為 |
| --- | --- | --- |
| `AND` | R：`and rd, rs1, rs2` | 兩個暫存器逐位元 AND。 |
| `OR` | R：`or rd, rs1, rs2` | 兩個暫存器逐位元 OR。 |
| `XOR` | R：`xor rd, rs1, rs2` | 兩個暫存器逐位元 XOR。 |
| `ANDI` | I：`andi rd, rs1, imm` | 暫存器與符號延伸後的立即數逐位元 AND。 |
| `ORI` | I：`ori rd, rs1, imm` | 暫存器與符號延伸後的立即數逐位元 OR。 |
| `XORI` | I：`xori rd, rs1, imm` | 暫存器與符號延伸後的立即數逐位元 XOR。 |
| `SLL` | R：`sll rd, rs1, rs2` | 邏輯左移，低位補 0；位移量為 `R[rs2]` 的低 5 位。 |
| `SRL` | R：`srl rd, rs1, rs2` | 邏輯右移，高位補 0；位移量為 `R[rs2]` 的低 5 位。 |
| `SRA` | R：`sra rd, rs1, rs2` | 算術右移，高位補原符號位；位移量為 `R[rs2]` 的低 5 位。 |
| `SLLI` | I：`slli rd, rs1, shamt` | 依立即數位移量邏輯左移。 |
| `SRLI` | I：`srli rd, rs1, shamt` | 依立即數位移量邏輯右移。 |
| `SRAI` | I：`srai rd, rs1, shamt` | 依立即數位移量算術右移。 |

位移量範圍為 0～31。例如 `0x80000000` 右移 1 位，SRL 得到 `0x40000000`，SRA 得到 `0xc0000000`。

## 4. 高位立即數、跳躍與分支

### 高位立即數與跳躍

| 指令 | 格式／語法 | 意義與行為 |
| --- | --- | --- |
| `LUI` | U：`lui rd, u20` | 載入高位立即數：`rd ← u20 << 12`，低 12 位為 0。 |
| `AUIPC` | U：`auipc rd, u20` | PC 相對位址：`rd ← PC + (u20 << 12)`。 |
| `JAL` | J：`jal rd, offset` | `rd ← PC + 4`，跳到 `PC + offset`。 |
| `JALR` | I：`jalr rd, imm(rs1)` | `rd ← PC + 4`，跳到 `(R[rs1] + imm) & ~1`。來源值取自寫入 rd 之前。 |

JAL／JALR 將返回位址寫入 rd；使用 `ra`（x1）可供函式返回，使用 `x0` 則捨棄返回位址。JALR 清除目標的最低位後，仍檢查 4 Byte 對齊。位址運算保留低 32 位。

### 條件分支

以下指令均為 B 型，語法為 `指令 rs1, rs2, offset`。條件成立時 `PC ← PC + offset`，否則 `PC ← PC + 4`，不寫入通用暫存器。

| 指令 | 意義 | 分支成立條件 |
| --- | --- | --- |
| `BEQ` | 相等時分支 | `R[rs1] == R[rs2]`。 |
| `BNE` | 不相等時分支 | `R[rs1] != R[rs2]`。 |
| `BLT` | 有號小於時分支 | `signed(R[rs1]) < signed(R[rs2])`。 |
| `BGE` | 有號大於等於時分支 | `signed(R[rs1]) >= signed(R[rs2])`。 |
| `BLTU` | 無號小於時分支 | `unsigned(R[rs1]) < unsigned(R[rs2])`。 |
| `BGEU` | 無號大於等於時分支 | `unsigned(R[rs1]) >= unsigned(R[rs2])`。 |

## 5. 記憶體讀取與寫入

一般 load／store 的有效位址為 `(R[rs1] + imm)` 的低 32 位。Load 是 I 型，語法為 `指令 rd, imm(rs1)`；store 是 S 型，語法為 `指令 rs2, imm(rs1)`。

| 指令 | 存取大小 | 意義與行為 |
| --- | --- | --- |
| `LB` | 1 Byte | 讀取 8-bit，符號延伸為 32-bit 後寫入 rd。 |
| `LBU` | 1 Byte | 讀取 8-bit，零延伸為 32-bit 後寫入 rd。 |
| `LH` | 2 Byte | 讀取 16-bit，符號延伸為 32-bit 後寫入 rd。 |
| `LHU` | 2 Byte | 讀取 16-bit，零延伸為 32-bit 後寫入 rd。 |
| `LW` | 4 Byte | 將讀取的 32-bit 位元內容寫入 rd。 |
| `SB` | 1 Byte | 將 `R[rs2]` 的低 8 位寫入記憶體。 |
| `SH` | 2 Byte | 將 `R[rs2]` 的低 16 位寫入記憶體。 |
| `SW` | 4 Byte | 將 `R[rs2]` 的 32 位寫入記憶體。 |

例如記憶體的單一 Byte 為 `0xff`，LB 會得到 `0xffffffff`，LBU 會得到 `0x000000ff`。

Load／store 透過 Hart 連接的 Cache 或 Bus 存取資料，並等待相關事件完成。Cached store 更新本地 write-back Cache；DMEM 面板在資料寫回後才反映該值。即使 load 的 rd 是 x0，記憶體存取仍會執行。

## 6. M：整數乘法、除法與餘數

均為 R 型，語法為 `指令 rd, rs1, rs2`。

| 指令 | 意義 | 行為 |
| --- | --- | --- |
| `MUL` | 低位乘積 | 乘積的低 32 位寫入 rd。 |
| `MULH` | 有號 × 有號高位乘積 | 64-bit 乘積的高 32 位寫入 rd。 |
| `MULHSU` | 有號 × 無號高位乘積 | rs1 視為有號、rs2 視為無號，取 64-bit 乘積的高 32 位。 |
| `MULHU` | 無號 × 無號高位乘積 | 64-bit 乘積的高 32 位寫入 rd。 |
| `DIV` | 有號除法 | `signed(R[rs1]) / signed(R[rs2])` 的整數商，朝 0 截斷。 |
| `DIVU` | 無號除法 | `unsigned(R[rs1]) / unsigned(R[rs2])` 的整數商。 |
| `REM` | 有號餘數 | `被除數 - 商 × 除數`；非零餘數與被除數同號。 |
| `REMU` | 無號餘數 | 無號除法的餘數。 |

除法的特殊輸入：

| 輸入 | DIV／DIVU 結果 | REM／REMU 結果 |
| --- | --- | --- |
| 除數為 0 | `0xffffffff` | 原被除數的 32-bit 值 |
| 有號 `-2147483648 / -1` | DIV 得到 `0x80000000` | REM 得到 0 |

## 7. A：LR／SC 與 atomic

這組指令存取 **4 Byte word**，位址直接取自 `R[rs1]`，不帶位址立即數。

### LR／SC：保留與條件寫入

| 指令 | 語法 | 意義與行為 |
| --- | --- | --- |
| `LR.W` | `lr.w rd, (rs1)` | 讀取 word 到 rd，並為此 Hart 記錄該範圍的 reservation；新的 LR 取代先前 reservation。 |
| `SC.W` | `sc.w rd, rs2, (rs1)` | 完成時檢查 reservation：有效則寫入 `R[rs2]` 並回傳 `rd = 0`；失效則不寫入並回傳 `rd = 1`。嘗試後清除此 Hart 的 reservation。 |

本模擬器以存取的 Byte 範圍追蹤 reservation。重疊範圍被寫入時會使 reservation 失效；LR 到 SC 之間不持續持有鎖。失敗的 SC 仍支付 DMEM write 延遲。

### AMO：不可分割的讀取、運算、寫回

語法為 `指令 rd, rs2, (rs1)`。令 `old` 為原本的 word、`value = R[rs2]`：所有 AMO 依下表更新記憶體，並把 **old 回傳到 rd**。

| 指令 | 意義 | 寫回 `M[R[rs1]]` 的新值 |
| --- | --- | --- |
| `AMOSWAP.W` | 原子交換 | `value`。 |
| `AMOADD.W` | 原子加法 | `old + value` 的低 32 位。 |
| `AMOXOR.W` | 原子 XOR | `old XOR value`。 |
| `AMOAND.W` | 原子 AND | `old AND value`。 |
| `AMOOR.W` | 原子 OR | `old OR value`。 |
| `AMOMIN.W` | 有號最小值 | 依有號比較取 old 與 value 的較小者。 |
| `AMOMAX.W` | 有號最大值 | 依有號比較取 old 與 value 的較大者。 |
| `AMOMINU.W` | 無號最小值 | 依無號比較取 old 與 value 的較小者。 |
| `AMOMAXU.W` | 無號最大值 | 依無號比較取 old 與 value 的較大者。 |

AMO 在 DMEM 端執行受保護的 read-modify-write。Coherent 模式會先處理相關 Cache 副本與必要寫回，再進行記憶體操作；DMEM 部分的成本是 read latency + write latency。rd 使用 x0 時只捨棄舊值，原子操作仍會完成。

Atomic 編碼中的 `aq`（acquire）與 `rl`（release）會被解碼並保留，可表示為 `.aq`、`.rl`、`.aqrl`。本模擬器各 Hart 採 blocking、in-order 執行，等待存取完成後才執行下一條指令，因此不為這兩個位元額外插入 stall。

## 8. 記憶體順序與系統操作

| 指令 | 語法 | 意義與本模擬器行為 |
| --- | --- | --- |
| `FENCE` | `fence pred, succ` | 表示前後存取的排序要求。解碼保留 pred／succ／fm；目前 blocking、in-order 執行下，支付本指令的 Execute 延遲後繼續，不額外搬運資料或清空 Cache。 |
| `ECALL` | `ecall` | 依 a7 呼叫平台服務；目前接入 stdout write 與 Hart exit，參數如下。 |

### ECALL 參數

| 服務 | a7 | 輸入 | 完成行為 |
| --- | ---: | --- | --- |
| stdout write | 64 | a0 = 1（stdout）；a1 = buffer 位址；a2 = Byte 數 | 發布 buffer 的內容，a0 回傳寫出的 Byte 數，PC 前進 4 Byte。 |
| exit | 93 | a0 = exit code | 結束目前 Hart，flush 該 Hart 的輸出；PC 保持在 ECALL 位址。 |

Stdout buffer 透過目前 memory port 的即時快照讀取，不另產生逐 Byte 的 timed load。ECALL 本身仍支付 Execute 延遲。標準 C 的 `printf` 經 Picolibc 與 `stdio_port.c` 接到此服務，UI Terminal 會附上 Hart 與 cycle 前綴。

## 9. 組語別名與可調延遲

組語常見的偽指令由 assembler 展開，不是額外的硬體指令。例如：

| 寫法 | 對應指令 |
| --- | --- |
| `nop` | `addi x0, x0, 0` |
| `mv rd, rs` | `addi rd, rs, 0` |
| `j offset` | `jal x0, offset` |
| `ret` | `jalr x0, 0(ra)` |

在 Launcher 的 **Config → Instructions** 可逐條設定上述 58 種指令的 Execute latency，單位為 cycles，接受 0 以上整數。Load／store／atomic 另外計算 Cache、Bus、DMEM 存取及資源等待的時間；該欄位不是整條指令的總完成時間。

本表對應的解碼範圍為 RV32I（不含 EBREAK）、M 與 word atomic。FENCE.I、CSR／特權指令、壓縮指令及浮點指令不在目前解碼範圍；不支援的編碼會回報錯誤。

## 實作對照

- [解碼器](../src/cpu/decoder.py)：指令名稱、編碼與欄位。
- [Execute](../src/cpu/execute.py)、[ALU](../src/cpu/alu.py)：運算、PC 與 ECALL。
- [Hart](../src/cpu/hart.py)：對齊、memory access 與 write-back。
- [Atomic 運算](../src/core/atomic.py)、[Memory](../src/memory/memory.py)：AMO、LR／SC 與 reservation。
- [指令延遲設定](../src/config/instruction.py)：58 種可設定的 Execute latency。
