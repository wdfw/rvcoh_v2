"""Per-Hart startup settings and fixed RV32 register definitions."""

from dataclasses import dataclass

DEFAULT_HART_ID = 0  # first Hart in a single-core system
DEFAULT_ENTRY_POINT = 0x0000_0000  # replaced by the loaded program's entry point
DEFAULT_STACK_POINTER = 0  # unset until the program's stack is allocated
DEFAULT_NUM_CORES = 1  # default number of Harts

REGISTER_COUNT = 32  # fixed RV32 integer registers x0 through x31
REGISTER_BITS = 32  # fixed RV32 register width
WORD_SIZE = REGISTER_BITS // 8  # RV32 word 的 byte 數
WORD_MASK = (1 << REGISTER_BITS) - 1  # keep the low 32 bits
INSTRUCTION_SIZE = 4  # bytes per instruction; no compressed instructions
SYSCALL_WRITE = 64  # platform ECALL write service
SYSCALL_READ = 63  # platform ECALL read service
SYSCALL_EXIT = 93  # platform ECALL exit service
STDOUT_FD = 1  # supported output file descriptor
STDIN_FD = 0  # each Hart has its own input stream
MEMORY_WIDTHS = {"LB": 1, "LBU": 1, "SB": 1, "LH": 2, "LHU": 2, "SH": 2, "LW": 4, "SW": 4}
ZERO_REG = 0  # x0: constant zero
RA_REG = 1  # x1: return address
SP_REG = 2  # x2: stack pointer
GP_REG = 3  # x3: global pointer
TP_REG = 4  # x4: thread pointer
T0_REG = 5  # x5: temporary
T1_REG = 6  # x6: temporary
T2_REG = 7  # x7: temporary
S0_REG = 8  # x8: callee-saved register, also frame pointer
S1_REG = 9  # x9: callee-saved register
A0_REG = 10  # x10: argument / return value; startup Hart ID
A1_REG = 11  # x11: argument / return value; startup core count
A2_REG = 12  # x12: argument
A3_REG = 13  # x13: argument
A4_REG = 14  # x14: argument
A5_REG = 15  # x15: argument
A6_REG = 16  # x16: argument
A7_REG = 17  # x17: argument / ECALL service number
S2_REG = 18  # x18: callee-saved register
S3_REG = 19  # x19: callee-saved register
S4_REG = 20  # x20: callee-saved register
S5_REG = 21  # x21: callee-saved register
S6_REG = 22  # x22: callee-saved register
S7_REG = 23  # x23: callee-saved register
S8_REG = 24  # x24: callee-saved register
S9_REG = 25  # x25: callee-saved register
S10_REG = 26  # x26: callee-saved register
S11_REG = 27  # x27: callee-saved register
T3_REG = 28  # x28: temporary
T4_REG = 29  # x29: temporary
T5_REG = 30  # x30: temporary
T6_REG = 31  # x31: temporary
FP_REG = S0_REG  # fp is an alias of s0, not a separate register
PC_NAME = "pc"  # independent program counter, not part of x0-x31

REGISTER_ABI_NAMES = (  # indexed by architectural register number x0-x31
    "zero",
    "ra",
    "sp",
    "gp",
    "tp",
    "t0",
    "t1",
    "t2",
    "s0",
    "s1",
    "a0",
    "a1",
    "a2",
    "a3",
    "a4",
    "a5",
    "a6",
    "a7",
    "s2",
    "s3",
    "s4",
    "s5",
    "s6",
    "s7",
    "s8",
    "s9",
    "s10",
    "s11",
    "t3",
    "t4",
    "t5",
    "t6",
)


@dataclass(frozen=True)
class HartConfig:
    """Startup values supplied by the system after program loading."""

    hart_id: int = DEFAULT_HART_ID
    entry_point: int = DEFAULT_ENTRY_POINT
    stack_pointer: int = DEFAULT_STACK_POINTER
    num_cores: int = DEFAULT_NUM_CORES
