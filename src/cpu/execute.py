"""Execute-stage instruction operations; architectural state is committed later."""

from typing import TYPE_CHECKING

from src.config.hart import (
    A0_REG,
    A1_REG,
    A2_REG,
    A7_REG,
    INSTRUCTION_SIZE,
    STDIN_FD,
    STDOUT_FD,
    SYSCALL_EXIT,
    SYSCALL_READ,
    SYSCALL_WRITE,
    WORD_MASK,
)
from src.core.atomic import AtomicOperation
from src.core.execution_result import ExecutionResult
from src.core.instruction import Instruction
from src.cpu.alu import ALU_OPS, execute_alu, signed

if TYPE_CHECKING:
    from src.cpu.hart import Hart


def execute(instruction: Instruction, hart: "Hart") -> ExecutionResult:
    """Calculate pending effects without advancing PC or changing storage."""
    result = ExecutionResult(instruction, _next_pc(hart.pc, INSTRUCTION_SIZE))
    match instruction.op:
        case "LUI":
            result.value = instruction.imm
        case "AUIPC":
            result.value = hart.pc + instruction.imm
        case "JAL" | "JALR":
            result.next_pc = _jump_target(hart, instruction)
            result.value = hart.pc + INSTRUCTION_SIZE
        case "BEQ" | "BNE" | "BLT" | "BGE" | "BLTU" | "BGEU":
            if _branch_taken(hart, instruction):
                result.next_pc = _next_pc(hart.pc, instruction.imm)
                hart._check_instruction_alignment(result.next_pc)
        case "LB" | "LH" | "LW" | "LBU" | "LHU" | "SB" | "SH" | "SW":
            result.address = (hart.read_reg(instruction.rs1) + instruction.imm) & WORD_MASK
            if instruction.rs2 is not None:
                result.value = hart.read_reg(instruction.rs2)
        case "LR.W" | "SC.W":
            result.address = hart.read_reg(instruction.rs1)
            if instruction.op == "SC.W":
                result.value = hart.read_reg(instruction.rs2)
        case (
            "AMOSWAP.W"
            | "AMOADD.W"
            | "AMOXOR.W"
            | "AMOAND.W"
            | "AMOOR.W"
            | "AMOMIN.W"
            | "AMOMAX.W"
            | "AMOMINU.W"
            | "AMOMAXU.W"
        ):
            result.address = hart.read_reg(instruction.rs1)
            result.value = hart.read_reg(instruction.rs2)
            result.atomic_operation = _atomic_operation(instruction)
        case op if op in ALU_OPS:
            result.value = _alu(hart, instruction)
        case "ECALL":
            _ecall(hart, result)
        case "FENCE":
            pass  # blocking, in-order execution needs no additional operation
        case _:
            raise ValueError(hart._context(f"unsupported operation: {instruction.op}"))
    return result


def _atomic_operation(instruction: Instruction) -> AtomicOperation:
    match instruction.op:
        case "AMOSWAP.W":
            return AtomicOperation.SWAP
        case "AMOADD.W":
            return AtomicOperation.ADD
        case "AMOXOR.W":
            return AtomicOperation.XOR
        case "AMOAND.W":
            return AtomicOperation.AND
        case "AMOOR.W":
            return AtomicOperation.OR
        case "AMOMIN.W":
            return AtomicOperation.MIN
        case "AMOMAX.W":
            return AtomicOperation.MAX
        case "AMOMINU.W":
            return AtomicOperation.MINU
        case "AMOMAXU.W":
            return AtomicOperation.MAXU


def _alu(hart: "Hart", instruction: Instruction) -> int:
    """Normalize both operands to RV32 bit patterns before ALU evaluation."""
    left = hart.read_reg(instruction.rs1)
    right = (
        hart.read_reg(instruction.rs2) if instruction.rs2 is not None else instruction.imm
    ) & WORD_MASK
    return execute_alu(instruction.op, left, right)


def _branch_taken(hart: "Hart", instruction: Instruction) -> bool:
    """Compare registers using the instruction's signedness."""
    left = hart.read_reg(instruction.rs1)
    right = hart.read_reg(instruction.rs2)
    match instruction.op:
        case "BEQ":
            return left == right
        case "BNE":
            return left != right
        case "BLT":
            return signed(left) < signed(right)
        case "BGE":
            return signed(left) >= signed(right)
        case "BLTU":
            return left < right
        case "BGEU":
            return left >= right


def _next_pc(base: int, offset: int) -> int:
    """Calculate a next-instruction address within the RV32 address space."""
    return (base + offset) & WORD_MASK


def _jump_target(hart: "Hart", instruction: Instruction) -> int:
    """Use the original source value and clear JALR's lowest address bit."""
    if instruction.op == "JAL":
        target = _next_pc(hart.pc, instruction.imm)
    else:
        target = _next_pc(hart.read_reg(instruction.rs1), instruction.imm) & ~1
    hart._check_instruction_alignment(target)
    return target


def _ecall(hart: "Hart", result: ExecutionResult) -> None:
    """Capture syscall arguments without reading buffers, printing, or exiting."""
    number = hart.read_reg(A7_REG)
    if number == SYSCALL_EXIT:
        result.exit_code = hart.read_reg(A0_REG)
        result.next_pc = hart.pc
    elif number == SYSCALL_READ:
        fd = hart.read_reg(A0_REG)
        if fd != STDIN_FD:
            raise ValueError(hart._context(f"unsupported read fd: {fd}"))
        result.stdin_address = hart.read_reg(A1_REG)
        result.stdin_size = hart.read_reg(A2_REG)
    elif number == SYSCALL_WRITE:
        fd = hart.read_reg(A0_REG)
        if fd != STDOUT_FD:
            raise ValueError(hart._context(f"unsupported write fd: {fd}"))
        result.stdout_address = hart.read_reg(A1_REG)
        result.stdout_size = hart.read_reg(A2_REG)
    else:
        raise ValueError(hart._context(f"unsupported syscall: a7={number}"))
