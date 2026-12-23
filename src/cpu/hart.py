"""RV32 Hart stages with event-driven memory access and architectural write-back."""

from collections.abc import Generator

from src.config import DISPLAY_CONFIG, HartConfig, InstructionConfig
from src.config.hart import (
    A0_REG,
    A1_REG,
    INSTRUCTION_SIZE,
    MEMORY_WIDTHS,
    REGISTER_COUNT,
    SP_REG,
    WORD_MASK,
    WORD_SIZE,
    ZERO_REG,
)
from src.core.event import Event, EventComponent, EventOperation
from src.core.execution_result import ExecutionResult
from src.core.hart_stage import HartStage
from src.core.instruction import Instruction
from src.core.memory_port import MemoryPort
from src.cpu.alu import signed
from src.cpu.decoder import decode as decode_instruction
from src.cpu.execute import execute as execute_instruction
from src.io.console import Console
from src.memory.memory import InstructionMemory


class Hart:
    """Commit instruction results after event-driven memory access completes."""

    def __init__(
        self,
        config: HartConfig,
        imem: InstructionMemory,
        memory_port: MemoryPort,
        console: Console | None = None,
        instruction_config: InstructionConfig | None = None,
    ):
        self.config = config
        self.instruction_config = (
            InstructionConfig() if instruction_config is None else instruction_config
        )
        self.hart_id = config.hart_id
        self.imem = imem
        self.memory_port = memory_port  # can be cache/memory/bus
        self.console = Console() if console is None else console
        self.reset()

    def reset(self) -> None:
        """Clear registers and apply startup values from the Hart config."""
        self.memory_port.clear_reservation(self.hart_id)
        self.regs = [0] * REGISTER_COUNT
        self.pc = self.config.entry_point & WORD_MASK
        self.exited = False
        self.exit_code: int | None = None
        self.current_instruction: Instruction | None = None  # 保留最近解碼的指令，直到下次 fetch
        self.stage = HartStage.IDLE
        self.console.reset_hart(self.hart_id)
        self.write_reg(SP_REG, self.config.stack_pointer)
        self.write_reg(A0_REG, self.hart_id)
        self.write_reg(A1_REG, self.config.num_cores)

    def read_reg(self, index: int) -> int:
        """Read an unsigned register value; x0 always reads as zero."""
        return 0 if index == ZERO_REG else self.regs[index]

    def write_reg(self, index: int, value: int) -> None:
        """Store the low 32 bits, ignoring writes to x0."""
        if index != ZERO_REG:
            self.regs[index] = value & WORD_MASK

    def fetch(self) -> int:
        """Read one aligned instruction word without changing PC or registers."""
        self._check_instruction_alignment(self.pc)
        try:
            return self.imem.peek(self.pc, INSTRUCTION_SIZE)
        except IndexError as error:
            raise IndexError(self._context(str(error))) from error

    def decode(self, word: int) -> Instruction:
        """Decode a fetched word and add Hart context to unsupported encodings."""
        try:
            return decode_instruction(word)
        except ValueError as error:
            raise ValueError(self._context(str(error))) from error

    def execute(self, instruction: Instruction) -> Generator[Event, None, ExecutionResult]:
        """Calculate pending effects and await execution before the next stage."""
        result = execute_instruction(instruction, self)
        yield Event(
            required_cycles=self.instruction_config.latency(instruction.op),
            message=f"CPU execute {instruction.op}, PC={DISPLAY_CONFIG.format_address(self.pc)}",
            component=EventComponent.CPU,
            operation=EventOperation.EXECUTE,
            address=self.pc,
        )
        return result

    def memory_access(self, result: ExecutionResult) -> Generator[Event, None, ExecutionResult]:
        """Access data through the connected memory port."""
        op = result.instruction.op
        try:
            if op in ("LR.W", "SC.W"):
                result.value = yield from self._reservation_access(result)
            elif result.atomic_operation is not None:
                self._check_data_alignment(result.address, WORD_SIZE)
                result.value = yield from self.memory_port.request_atomic(
                    result.address, result.atomic_operation, result.value, WORD_SIZE
                )  # 順序執行且等待完成，aq／rl 不需額外 stall
            elif op in MEMORY_WIDTHS:
                size = MEMORY_WIDTHS[op]
                self._check_data_alignment(result.address, size)
                if result.instruction.rs2 is None:
                    value = yield from self.memory_port.request_read(result.address, size)
                    result.value = signed(value, size * 8) if op in ("LB", "LH") else value
                else:
                    yield from self.memory_port.request_write(result.address, result.value, size)
            elif result.stdin_size is not None:
                data = yield from self.console.read_input(self.hart_id, result.stdin_size)
                # Byte writes handle unaligned buffers and cache-line boundaries,
                # retaining the issuing Hart's normal coherence and timing rules.
                for offset, byte in enumerate(data):
                    yield from self.memory_port.request_write(
                        result.stdin_address + offset, byte, 1
                    )
                result.stdin_count = len(data)
            elif result.stdout_size is not None:
                result.stdout_data = (
                    self.memory_port.peek(result.stdout_address, result.stdout_size, read_byte=True)
                    if result.stdout_size
                    else b""
                )  # platform output uses an immediate snapshot, not a timed load
        except IndexError as error:
            raise IndexError(self._context(str(error))) from error
        return result

    def write_back(self, result: ExecutionResult) -> None:
        """Commit registers, PC, output bytes, and exit state."""
        if result.instruction.rd is not None:
            self.write_reg(result.instruction.rd, result.value)
        if result.stdout_data is not None:
            self.console.write_output(self.hart_id, result.stdout_data)
            self.write_reg(A0_REG, len(result.stdout_data))
        if result.stdin_count is not None:
            self.write_reg(A0_REG, result.stdin_count)
        if result.exit_code is not None:
            self.exited = True
            self.exit_code = result.exit_code
            self.console.flush_output(self.hart_id)
        self.pc = result.next_pc

    def step(self) -> Generator[Event, None, ExecutionResult | None]:
        """Run one instruction, yielding execution and memory waits to the scheduler.

        The caller starts each Event and resumes this task only when it is done.
        An exited Hart returns without fetching another instruction.
        """
        if self.exited:
            return None
        self.current_instruction = None

        self.stage = HartStage.FETCH
        word = self.fetch()

        self.stage = HartStage.DECODE
        instruction = self.decode(word)

        self.current_instruction = instruction
        self.stage = HartStage.EXECUTE
        result = yield from self.execute(instruction)

        self.stage = HartStage.MEMORY_ACCESS
        result = yield from self.memory_access(result)

        self.stage = HartStage.WRITE_BACK
        self.write_back(result)

        self.stage = HartStage.EXITED if self.exited else HartStage.IDLE
        return result

    def _reservation_access(self, result: ExecutionResult) -> Generator[Event, None, int]:
        self._check_data_alignment(result.address, WORD_SIZE)
        if result.instruction.op == "LR.W":
            return (
                yield from self.memory_port.request_load_reserved(
                    result.address, self.hart_id, WORD_SIZE
                )
            )
        return (
            yield from self.memory_port.request_store_conditional(
                result.address, result.value, self.hart_id, WORD_SIZE
            )
        )

    def _check_data_alignment(self, address: int, size: int) -> None:
        """Reject misaligned loads/stores before requesting a memory event."""
        if address % size:
            text = DISPLAY_CONFIG.format_address(address)
            raise ValueError(self._context(f"misaligned data address={text}, size={size}"))

    def _check_instruction_alignment(self, address: int) -> None:
        """Reject instruction addresses that are not aligned to four bytes."""
        if address % INSTRUCTION_SIZE:
            text = DISPLAY_CONFIG.format_address(address)
            raise ValueError(self._context(f"misaligned instruction address={text}"))

    def _context(self, message: str) -> str:
        """Attach the issuing Hart and PC to a diagnostic."""
        return f"Hart {self.hart_id}, PC={DISPLAY_CONFIG.format_address(self.pc)}: {message}"
