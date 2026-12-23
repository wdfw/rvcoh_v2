# 指令格式與支援指令

## 1. R／I／S／B／U／J編碼格式

每條指令長度為32-bit。R、I、S、U是基本格式；B與J分別用於條件分支與跳躍，其立即數採分散編碼。格式表示機器碼的欄位配置，與指令的功能種類不同。[RISC-V RV32I規格](https://docs.riscv.org/reference/isa/v20260120/unpriv/rv32.html)

### 欄位用途

| 欄位 | 位元數 | 用途 |
| --- | ---: | --- |
| opcode | 7 | 識別主要指令群組，位於指令的`[6:0]` |
| rd | 5 | 目的暫存器編號，位於`[11:7]` |
| funct3 | 3 | 搭配opcode識別指令，位於`[14:12]` |
| rs1 | 5 | 第一個來源暫存器編號，位於`[19:15]` |
| rs2 | 5 | 第二個來源暫存器編號，位於`[24:20]` |
| funct7 | 7 | R型的附加功能編碼，位於`[31:25]` |
| imm | 依格式而定 | 立即數、位址偏移或高位常數 |

rd、rs1、rs2各使用5-bit選擇`x0`～`x31`。未使用某個暫存器欄位的格式，會將相應位置用於立即數或其他編碼。

### 各格式配置

以下欄位由左至右對應指令的bit31至bit0。`imm[n:m]`表示立即數中的位元，不是指令中的位元位置。

| 格式 | 欄位配置：bit31 → bit0 | 用途 |
| --- | --- | --- |
| R | `funct7 · rs2 · rs1 · funct3 · rd · opcode` | 兩個來源暫存器與一個目的暫存器，例如ADD、SUB、MUL |
| I | `imm[11:0] · rs1 · funct3 · rd · opcode` | 暫存器與12-bit立即數，例如ADDI、LW、JALR |
| S | `imm[11:5] · rs2 · rs1 · funct3 · imm[4:0] · opcode` | 記憶體寫入；12-bit立即數分成兩段，沒有rd |
| B | `imm[12] · imm[10:5] · rs2 · rs1 · funct3 · imm[4:1] · imm[11] · opcode` | 條件分支；重組為13-bit帶符號偏移，最低位固定為0 |
| U | `imm[31:12] · rd · opcode` | 20-bit高位立即數，形成結果時低12位補0 |
| J | `imm[20] · imm[10:1] · imm[11] · imm[19:12] · rd · opcode` | PC相對跳躍；重組為21-bit帶符號偏移，最低位固定為0 |

> **注意**
>
> I型位移指令將12-bit區域分為功能編碼與5-bit位移量`shamt`。FENCE與ECALL沿用I型欄位位置，但使用專用或固定欄位。
> 原子指令使用R型配置，將高7位分為`funct5`、`aq`與`rl`；LR.W的rs2欄位固定為0。[RISC-V原子指令規格](https://docs.riscv.org/reference/isa/v20260120/unpriv/a-st-ext.html)

## 2. 指令一覽

共58種指令：RV32I基本整數指令39種、M乘除法指令8種、A原子指令11種。表中的「種類」依功能分類，「格式」與「語法」分欄列出。

### 符號與共通規則

- `R[x]`表示暫存器x的值；`PC`表示目前指令位址；`rd`、`rs1`、`rs2`為暫存器名稱。
- `signed(v)`與`unsigned(v)`分別表示有號與無號解讀。寫入暫存器時保留低32位，`x0`恆為0。
- 一般I／S型的`imm`為帶符號12-bit立即數；`shamt`範圍為0～31；`u20`為20-bit高位立即數。
- `offset`是相對於目前PC的Byte偏移。一般指令完成後前進4B，分支、跳躍與exit依表中行為處理。
- Load／store的有效位址為`R[rs1] + imm`的低32位；原子指令的位址直接使用`R[rs1]`。
- 原子指令均存取4B的word。`old`是原本的word，`value`是`R[rs2]`；所有AMO都將原值寫入rd。
- 資料採little-endian。Byte可用任意位址，halfword對齊2B，word與指令位址對齊4B。

| 種類 | 指令 | 格式 | 語法 | 功能與行為 |
| --- | --- | --- | --- | --- |
| 整數算術與比較 | `ADD` | R | `add rd, rs1, rs2` | 加法：`rd ← R[rs1] + R[rs2]`。 |
| 整數算術與比較 | `SUB` | R | `sub rd, rs1, rs2` | 減法：`rd ← R[rs1] - R[rs2]`。 |
| 整數算術與比較 | `ADDI` | I | `addi rd, rs1, imm` | 立即數加法：`rd ← R[rs1] + imm`。 |
| 整數算術與比較 | `SLT` | R | `slt rd, rs1, rs2` | 有號小於：`signed(R[rs1]) < signed(R[rs2])`時寫入1，否則0。 |
| 整數算術與比較 | `SLTU` | R | `sltu rd, rs1, rs2` | 無號小於：`unsigned(R[rs1]) < unsigned(R[rs2])`時寫入1，否則0。 |
| 整數算術與比較 | `SLTI` | I | `slti rd, rs1, imm` | 有號比較暫存器與立即數，小於時寫入1，否則0。 |
| 整數算術與比較 | `SLTIU` | I | `sltiu rd, rs1, imm` | 立即數先符號延伸為32-bit，再與暫存器作無號比較，小於時寫入1，否則0。 |
| 位元邏輯與位移 | `AND` | R | `and rd, rs1, rs2` | 兩個暫存器逐位元AND。 |
| 位元邏輯與位移 | `OR` | R | `or rd, rs1, rs2` | 兩個暫存器逐位元OR。 |
| 位元邏輯與位移 | `XOR` | R | `xor rd, rs1, rs2` | 兩個暫存器逐位元XOR。 |
| 位元邏輯與位移 | `ANDI` | I | `andi rd, rs1, imm` | 暫存器與符號延伸後的立即數逐位元AND。 |
| 位元邏輯與位移 | `ORI` | I | `ori rd, rs1, imm` | 暫存器與符號延伸後的立即數逐位元OR。 |
| 位元邏輯與位移 | `XORI` | I | `xori rd, rs1, imm` | 暫存器與符號延伸後的立即數逐位元XOR。 |
| 位元邏輯與位移 | `SLL` | R | `sll rd, rs1, rs2` | 邏輯左移，低位補0；位移量為`R[rs2]`的低5位。 |
| 位元邏輯與位移 | `SRL` | R | `srl rd, rs1, rs2` | 邏輯右移，高位補0；位移量為`R[rs2]`的低5位。 |
| 位元邏輯與位移 | `SRA` | R | `sra rd, rs1, rs2` | 算術右移，高位補原符號位；位移量為`R[rs2]`的低5位。 |
| 位元邏輯與位移 | `SLLI` | I | `slli rd, rs1, shamt` | 依立即數位移量邏輯左移。 |
| 位元邏輯與位移 | `SRLI` | I | `srli rd, rs1, shamt` | 依立即數位移量邏輯右移。 |
| 位元邏輯與位移 | `SRAI` | I | `srai rd, rs1, shamt` | 依立即數位移量算術右移。 |
| 高位立即數 | `LUI` | U | `lui rd, u20` | 載入高位立即數：`rd ← u20 << 12`，低12位為0。 |
| 高位立即數 | `AUIPC` | U | `auipc rd, u20` | PC相對位址：`rd ← PC + (u20 << 12)`。 |
| 跳躍 | `JAL` | J | `jal rd, offset` | `rd ← PC + 4`，跳到`PC + offset`。 |
| 跳躍 | `JALR` | I | `jalr rd, imm(rs1)` | `rd ← PC + 4`，跳到`(R[rs1] + imm) & ~1`。來源值取自寫入rd之前。 |
| 條件分支 | `BEQ` | B | `beq rs1, rs2, offset` | `R[rs1] == R[rs2]`成立時跳到`PC + offset`，否則前進4B。 |
| 條件分支 | `BNE` | B | `bne rs1, rs2, offset` | `R[rs1] != R[rs2]`成立時跳到`PC + offset`，否則前進4B。 |
| 條件分支 | `BLT` | B | `blt rs1, rs2, offset` | `signed(R[rs1]) < signed(R[rs2])`成立時跳到`PC + offset`，否則前進4B。 |
| 條件分支 | `BGE` | B | `bge rs1, rs2, offset` | `signed(R[rs1]) >= signed(R[rs2])`成立時跳到`PC + offset`，否則前進4B。 |
| 條件分支 | `BLTU` | B | `bltu rs1, rs2, offset` | `unsigned(R[rs1]) < unsigned(R[rs2])`成立時跳到`PC + offset`，否則前進4B。 |
| 條件分支 | `BGEU` | B | `bgeu rs1, rs2, offset` | `unsigned(R[rs1]) >= unsigned(R[rs2])`成立時跳到`PC + offset`，否則前進4B。 |
| 記憶體讀取 | `LB` | I | `lb rd, imm(rs1)` | 1 Byte：讀取8-bit，符號延伸為32-bit後寫入rd。 |
| 記憶體讀取 | `LBU` | I | `lbu rd, imm(rs1)` | 1 Byte：讀取8-bit，零延伸為32-bit後寫入rd。 |
| 記憶體讀取 | `LH` | I | `lh rd, imm(rs1)` | 2 Byte：讀取16-bit，符號延伸為32-bit後寫入rd。 |
| 記憶體讀取 | `LHU` | I | `lhu rd, imm(rs1)` | 2 Byte：讀取16-bit，零延伸為32-bit後寫入rd。 |
| 記憶體讀取 | `LW` | I | `lw rd, imm(rs1)` | 4 Byte：將讀取的32-bit位元內容寫入rd。 |
| 記憶體寫入 | `SB` | S | `sb rs2, imm(rs1)` | 1 Byte：將`R[rs2]`的低8位寫入記憶體。 |
| 記憶體寫入 | `SH` | S | `sh rs2, imm(rs1)` | 2 Byte：將`R[rs2]`的低16位寫入記憶體。 |
| 記憶體寫入 | `SW` | S | `sw rs2, imm(rs1)` | 4 Byte：將`R[rs2]`的32位寫入記憶體。 |
| 整數乘除法 | `MUL` | R | `mul rd, rs1, rs2` | 低位乘積：乘積的低32位寫入rd。 |
| 整數乘除法 | `MULH` | R | `mulh rd, rs1, rs2` | 有號 × 有號高位乘積：64-bit乘積的高32位寫入rd。 |
| 整數乘除法 | `MULHSU` | R | `mulhsu rd, rs1, rs2` | 有號 × 無號高位乘積：rs1視為有號、rs2視為無號，取64-bit乘積的高32位。 |
| 整數乘除法 | `MULHU` | R | `mulhu rd, rs1, rs2` | 無號 × 無號高位乘積：64-bit乘積的高32位寫入rd。 |
| 整數乘除法 | `DIV` | R | `div rd, rs1, rs2` | 有號除法：`signed(R[rs1]) / signed(R[rs2])`的整數商，朝0截斷。 |
| 整數乘除法 | `DIVU` | R | `divu rd, rs1, rs2` | 無號除法：`unsigned(R[rs1]) / unsigned(R[rs2])`的整數商。 |
| 整數乘除法 | `REM` | R | `rem rd, rs1, rs2` | 有號餘數：`被除數 - 商 × 除數`；非零餘數與被除數同號。 |
| 整數乘除法 | `REMU` | R | `remu rd, rs1, rs2` | 無號餘數：無號除法的餘數。 |
| 保留讀取與條件寫入 | `LR.W` | R | `lr.w rd, (rs1)` | 讀取word到rd，並為此Hart記錄該範圍的reservation；新的LR取代先前reservation。 |
| 保留讀取與條件寫入 | `SC.W` | R | `sc.w rd, rs2, (rs1)` | 完成時檢查reservation：有效則寫入`R[rs2]`並回傳`rd = 0`；失效則不寫入並回傳`rd = 1`。嘗試後清除此Hart的reservation。 |
| 原子讀取修改寫回 | `AMOSWAP.W` | R | `amoswap.w rd, rs2, (rs1)` | 原子交換：`value`；新值寫回word，原值寫入rd。 |
| 原子讀取修改寫回 | `AMOADD.W` | R | `amoadd.w rd, rs2, (rs1)` | 原子加法：`old + value`的低32位；新值寫回word，原值寫入rd。 |
| 原子讀取修改寫回 | `AMOXOR.W` | R | `amoxor.w rd, rs2, (rs1)` | 原子XOR：`old XOR value`；新值寫回word，原值寫入rd。 |
| 原子讀取修改寫回 | `AMOAND.W` | R | `amoand.w rd, rs2, (rs1)` | 原子AND：`old AND value`；新值寫回word，原值寫入rd。 |
| 原子讀取修改寫回 | `AMOOR.W` | R | `amoor.w rd, rs2, (rs1)` | 原子OR：`old OR value`；新值寫回word，原值寫入rd。 |
| 原子讀取修改寫回 | `AMOMIN.W` | R | `amomin.w rd, rs2, (rs1)` | 有號最小值：依有號比較取old與value的較小者；新值寫回word，原值寫入rd。 |
| 原子讀取修改寫回 | `AMOMAX.W` | R | `amomax.w rd, rs2, (rs1)` | 有號最大值：依有號比較取old與value的較大者；新值寫回word，原值寫入rd。 |
| 原子讀取修改寫回 | `AMOMINU.W` | R | `amominu.w rd, rs2, (rs1)` | 無號最小值：依無號比較取old與value的較小者；新值寫回word，原值寫入rd。 |
| 原子讀取修改寫回 | `AMOMAXU.W` | R | `amomaxu.w rd, rs2, (rs1)` | 無號最大值：依無號比較取old與value的較大者；新值寫回word，原值寫入rd。 |
| 記憶體順序 | `FENCE` | I | `fence pred, succ` | 指定前後存取的排序要求。本模擬器完成Execute延遲後繼續，不額外搬運資料或清空Cache。 |
| 系統操作 | `ECALL` | I | `ecall` | 依a7選擇輸入、輸出或結束目前Hart，參數如下。 |

### 特殊輸入與存取規則

- 加減法溢位保留低32位，例如`0xffffffff + 1 = 0`。SLTIU的立即數先符號延伸，再進行無號比較。
- 暫存器位移量取rs2的低5位。SRL右移補0；SRA右移補符號位。
- DIV／DIVU除數為0時回傳`0xffffffff`；REM／REMU回傳原被除數。有號`-2147483648 / -1`的商為`0x80000000`，餘數為0。
- JALR使用寫入rd之前的rs1值，清除跳躍目標最低位後，目標仍須符合4B對齊。
- Load或AMO使用`rd = x0`時只捨棄回傳值，記憶體操作仍會執行。
- LR.W建立的保留範圍被重疊寫入時失效；SC.W嘗試後清除保留。失敗的SC.W仍計入DMEM寫入延遲。
- 原子指令可加`.aq`、`.rl`或`.aqrl`後綴；本模擬器不因此增加額外等待cycle。

## 3. ECALL參數

ECALL依a7選擇服務，使用a0～a2傳入參數。

| 服務 | a7 | a0 | a1 | a2 | 完成行為 |
| --- | ---: | --- | --- | --- | --- |
| stdin read | 63 | `0` | buffer位址 | 最多讀取的Byte數 | 讀取目前Hart的輸入並寫入buffer，a0回傳實際Byte數，PC前進4B |
| stdout write | 64 | `1` | buffer位址 | 輸出的Byte數 | 輸出buffer內容，a0回傳寫出的Byte數，PC前進4B |
| exit | 93 | 結束碼 | — | — | 結束目前Hart並送出尚未完成一行的輸出，PC保持在ECALL位址 |

每個Hart有獨立輸入；尚無資料時會等待。在Terminal選擇等待中的Hart，輸入文字並按Enter送出。標準C可使用`printf`、`scanf`、`getchar`與`fgets`。

## 4. 組語別名與延遲設定

偽指令由assembler展開，不另計入上述58種指令。

| 寫法 | 對應指令 |
| --- | --- |
| `nop` | `addi x0, x0, 0` |
| `mv rd, rs` | `addi rd, rs, 0` |
| `j offset` | `jal x0, offset` |
| `ret` | `jalr x0, 0(ra)` |

在Launcher的Config → Instructions設定各指令的Execute延遲，單位為cycle，接受0以上整數。記憶體指令另計Cache、Bus、DMEM存取與等待時間。

本表列出RVCOH v2支援的指令。EBREAK、FENCE.I、CSR／特權指令、壓縮指令與浮點指令不在支援範圍。
