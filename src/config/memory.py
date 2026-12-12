"""Instruction/data memory layout, data latency, and per-Hart stack capacity."""

from dataclasses import dataclass

from src.config.hart import INSTRUCTION_SIZE
from src.config.validation import require_int, validate_memory

DEFAULT_IMEM_BASE = 0x0000_0000  # instruction memory base address
DEFAULT_MEMORY_LATENCY = 0  # 基底 Memory 與 IMEM 的 request latency
DEFAULT_IMEM_SIZE = 16 * 1024  # instruction memory capacity in bytes
DEFAULT_DMEM_BASE = 0x8000_0000  # data memory base address
DEFAULT_DMEM_SIZE = 64 * 1024  # data memory capacity in bytes
DEFAULT_DMEM_READ_LATENCY = 20  # cycles per data memory read / LR
DEFAULT_DMEM_WRITE_LATENCY = 20  # cycles per data memory write / SC
MEMORY_RETRY_CYCLES = 1  # 範圍衝突時，每隔一個 cycle 重試
DEFAULT_STACK_SIZE = 1024  # bytes reserved for each Hart's stack
STACK_ALIGNMENT = 16  # standard RISC-V ABI stack alignment in bytes


@dataclass(frozen=True)
class ImemConfig:
    """Instruction storage has no independent fetch latency."""

    base_address: int = DEFAULT_IMEM_BASE
    size: int = DEFAULT_IMEM_SIZE

    def validate(self) -> None:
        validate_memory("imem", self.base_address, self.size)
        if self.base_address % INSTRUCTION_SIZE or self.size < INSTRUCTION_SIZE:
            raise ValueError("imem must start on an instruction boundary and hold an instruction")


@dataclass(frozen=True)
class DmemConfig:
    """Shared data storage and independently allocated Hart stacks."""

    base_address: int = DEFAULT_DMEM_BASE
    size: int = DEFAULT_DMEM_SIZE
    read_latency: int = DEFAULT_DMEM_READ_LATENCY
    write_latency: int = DEFAULT_DMEM_WRITE_LATENCY
    stack_size: int = DEFAULT_STACK_SIZE

    def validate(self) -> None:
        validate_memory("dmem", self.base_address, self.size)
        require_int("dmem.read_latency", self.read_latency, 0)
        require_int("dmem.write_latency", self.write_latency, 0)
        require_int("dmem.stack_size", self.stack_size, 1)
        if self.stack_size % STACK_ALIGNMENT or (self.base_address + self.size) % STACK_ALIGNMENT:
            raise ValueError("dmem end address and stack_size must be 16-byte aligned")
