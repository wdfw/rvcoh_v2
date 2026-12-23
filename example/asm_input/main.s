    .section .rodata
prompt:
    .ascii "Enter text: "

    # Each Hart starts here with its own sp. No C runtime is linked.
    .section .text.start
    .globl _start
_start:
    addi sp, sp, -32

    # write(1, prompt, 12)
    li a0, 1
    la a1, prompt
    li a2, 12
    li a7, 64
    ecall

    # read(0, sp, 32): input goes into this Hart's private stack buffer.
    li a0, 0
    mv a1, sp
    li a2, 32
    li a7, 63
    ecall

    # Echo exactly the number of bytes returned by read.
    mv a2, a0
    li a0, 1
    mv a1, sp
    li a7, 64
    ecall

    # exit(0)
    li a0, 0
    li a7, 93
    ecall
1:  j 1b

