# C 編譯工具

入口為 `src/compiler/compile.py`。UI 可以啟動 Python 子行程並傳入參數；腳本不依賴所在專案的固定目錄、不自動搜尋 Picolibc，也不啟動 UI。

## 命令列（Linux／WSL 範例）

```text
python compile.py <source.c> <output> <cc> <objdump> <include> <libc.a> [--imem-base <imem_base>] [--dmem-base <dmem_base>] [--linker <link.ld>] [--startup <crt0.S>] [--copyright <copyright>]
```

`<...>` 表示須替換的參數，`[...]` 表示選填；執行時不輸入這些括號。

以下路徑只是本機範例，由呼叫端選擇；不是程式內的預設值。在專案根目錄執行：

```bash
PICO=".toolchains/picolibc/usr/lib/picolibc/riscv64-unknown-elf"
python -B src/compiler/compile.py ../rvcoh-main/programs/scenarios/c_std/main.c output/c_std \
  /usr/bin/riscv64-unknown-elf-gcc \
  /usr/bin/riscv64-unknown-elf-objdump \
  "$PICO/include" \
  "$PICO/lib/rv32im/ilp32/libc.a" --imem-base 0x0 --dmem-base 0x80000000 \
  --copyright "$PICO/../../../share/doc/picolibc-riscv64-unknown-elf/copyright"
```

必要位置參數依序為 `source output cc objdump include libc`。位址改用 `--imem-base`、`--dmem-base` 選項，順序不限，支援十進位或 `0x` 十六進位。未指定 `--linker` 時兩者都必填；有指定 linker 則可省略這兩個選項。

`--linker`、`--startup` 分別選填：未提供就呼叫 runtime_generator，成功後在輸出資料夾保存 `link.ld`／`crt0.S`。若明確指定不存在的檔案，顯示 usage 與錯誤，不自動替代。既有自訂檔案只讀不改。

IMEM／DMEM base 用於產生 linker；指定自訂 `--linker` 時，以該檔的 MEMORY 配置為準，不改寫它。模擬器設定必須與實際使用的 linker 一致。

`--copyright` 為選填，有提供才複製授權檔；省略時不會移除輸出資料夾已有的授權檔。相對路徑以呼叫端工作目錄為準。GCC／objdump 可以是完整路徑，也可以是呼叫端指定的 PATH 命令名稱，不推導另一個工具的名稱。

DWARF 根目錄自動使用輸入 C 檔所在資料夾，不再傳入 `source_root`。例如 `/project/case/main.c` 在 ELF 中記錄為 `main.c`，UI 應以 `/project/case` 為原始碼根目錄。所有輸入路徑先依呼叫端工作目錄解析成絕對路徑，再於 C 檔所在資料夾執行 GCC，保持 DWARF 的編譯目錄與相對檔名一致。

查詢格式：`python -B src/compiler/compile.py --help`。
缺參數、路徑錯誤顯示 usage 與原因，exit code 2；編譯失敗／逾時顯示 usage 與錯誤，exit code 1；成功為 0 並輸出 ELF 路徑。

## 函式／UI 呼叫

編譯器使用同資料夾的直接 import，不再提供 package 匯入分支。函式呼叫時，在 `compiler/` 內的呼叫腳本中使用以下寫法（或由呼叫端把該資料夾加入 Python 模組搜尋路徑）：

```python
from compile import build

elf_path = build(
    "main.c", "output",
    compiler="/tools/bin/riscv-gcc",
    objdump="/tools/bin/riscv-objdump",
    include="/picolibc/include",
    libc="/picolibc/lib/rv32im/ilp32/libc.a",
    imem_base=0x0,
    dmem_base=0x80000000,
    # linker="build/link.ld",  # Optional: use an existing file.
    # startup="build/crt0.S",  # Optional: use an existing file.
    copyright_file="/picolibc/copyright",  # Optional.
)
```

函式失敗會拋例外，由呼叫端處理；usage 由命令列入口顯示。

UI 透過外部執行時，使用 `subprocess.run([python_path, "-B", script_path, ...])` 傳入參數列表，不拼接 shell 字串；讀取 stdout／stderr 與 returncode。Python 與 GCC 必須位於同一執行環境，例如目前的 GCC 在 WSL，則由 WSL Python 執行。

## 產生啟動碼、連結檔與 stdout 轉接檔

```python
from src.compiler.runtime_generator import (
    generate_linker, generate_startup, generate_stdio_port,
)

generate_linker("output", imem_base=0x0, dmem_base=0x80000000)
generate_startup("output")
generate_stdio_port("output")
```

也可以先手動產生：資料夾與 base 無預設值，檔名固定 `link.ld`／`crt0.S`，再用 `--linker`／`--startup` 傳入路徑。一般編譯不必先呼叫產生器。

MEMORY 的 LENGTH 延伸到下一個區域起點或 32-bit 位址空間結尾；實際容量由 Loader 檢查。模擬器的 base 設定須一致。

啟動碼固定呼叫 main，再執行 exit 93。System 初始化 PC／SP／a0／a1；Loader 載入資料與清零 BSS，改 base／核心數不需改啟動碼。

## 編譯與輸出

- 固定 RV32IMA／ILP32、C11、`-O0 -g -gdwarf-4 -fno-builtin`。
- `.c` → `.s` → 連結 `.elf` → 反組譯 `.disasm`，另輸出 `.map`。
- 每次編譯呼叫 `generate_stdio_port(output)` 產生／覆寫 `<output>/stdio_port.c`，GCC 直接連結該路徑，以及指定的 Picolibc 與該 GCC 的 `libgcc`；不引用 rvcoh.h、不連結 mini_lib。compiler 目錄不再保存獨立的 stdio_port.c。
- 輸出以來源檔名命名，例如 main.elf；有提供授權檔時另附 PICOLIBC_COPYRIGHT。
- 缺省的 linker／startup 在暫存目錄產生，編譯成功後才替換輸出資料夾的同名檔案；編譯失敗保留既有 ELF 等產物，但已產生的 stdio_port.c 會保留。請勿在這個產生檔保存手動修改；輸入 C 檔若與它相同會報錯，避免覆寫原始碼。輸出檔名與 120 秒命令逾時仍是固定行為，不是路徑設定。

需要 Python 3.10+、RISC-V GCC／binutils 與 Picolibc。產物是模擬器的裸機 ELF，不是 Linux 原生執行檔。目前已驗證 abs／strlen／strcmp 與 stdout 的 printf／fwrite。

`stdio_port.c` 使用 Picolibc 的 `FDEV_SETUP_STREAM()` 提供 stdout，每個字元透過既有 ECALL 64（fd=1）輸出；格式化仍由真正的 libc 執行。沒有提供 stdin、stderr、檔案或 heap 支援。未使用 stdout 的程式會由 linker 的 section GC 移除未引用的轉接碼。UI 呼叫同一 compiler，因此不需要新增 UI 欄位，也不修改 emulator 時序或 ECALL 行為。

