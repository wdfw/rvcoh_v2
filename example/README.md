# 範例程式

在Launcher選擇範例程式與同目錄的`config.yaml`，Build folder指定為該範例的`build`資料夾，再依序按Compile、Run。

| 範例 | Program | 內容 |
| --- | --- | --- |
| hello_world | [main.c](hello_world/main.c) | 印出Hello World |
| matmul | [main.c](matmul/main.c) | 3×3矩陣乘法與Cache存取 |
| shared_data | [main.c](shared_data/main.c) | 兩個Hart輪流更新共享資料 |
| input | [main.c](input/main.c) | 每個Hart分別輸入數字與姓名 |
| asm_input | [main.s](asm_input/main.s) | 用Assembly讀取文字並回顯 |

範例的Config已設定Hart數量與記憶體配置，載入後可在表單調整。多Hart共享資料可選MSI、MESI或MOESI觀察一致性行為。

## Hello World

```text
Program:      example/hello_world/main.c
Config:       example/hello_world/config.yaml
Build folder: example/hello_world/build
```

執行後切到Terminal，會看到：

```text
Hello world
```

## 矩陣乘法

執行時可在Cache觀察讀寫，並用Code追蹤迴圈。完成後輸出：

```text
30 24 18
84 69 54
138 114 90
```

## 共享資料

兩個Hart各執行8輪，最後由Hart0輸出：

```text
count=16 total=24 checksum=136 turn=0
```

## 互動輸入

`input`會先詢問數字，再詢問姓名。在Terminal下拉選單選擇等待輸入的Hart，輸入後按Enter。每個Hart有自己的輸入，不會共用答案。

`asm_input`則直接使用`ecall`讀取文字並回顯；來源副檔名為小寫`.s`，程式內自行定義`_start`。

完整操作請見[使用指南](../docs/usage.md)。
