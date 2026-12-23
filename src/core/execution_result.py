"""Intermediate CPU results awaiting memory access and write-back."""

from dataclasses import dataclass

from src.core.atomic import AtomicOperation
from src.core.instruction import Instruction


@dataclass
class ExecutionResult:
    """Describe an instruction's effects without committing them."""

    instruction: Instruction
    next_pc: int
    value: int | None = None  # ALU result, link address, or captured store value
    address: int | None = None  # load/store effective address
    exit_code: int | None = None  # exit request, not a completed exit
    stdout_address: int | None = None  # ECALL write buffer; not read during execute
    stdout_size: int | None = None  # ECALL write byte count
    stdout_data: bytes | None = None  # captured stdout bytes, awaiting write-back
    stdin_address: int | None = None
    stdin_size: int | None = None
    stdin_count: int | None = None
    atomic_operation: AtomicOperation | None = None  # 交由 MemoryPort 執行的 AMO 操作
