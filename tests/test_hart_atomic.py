"""RV32 word AMOs from instruction decoding through memory and write-back."""

import pytest

from src.bus.bus import Bus
from src.bus.snoop_bus import SnoopBus
from src.cache.cache import Cache
from src.cache.coherent_cache import CoherentCache
from src.cache.coherent_protocol import (
    MESICoherentProtocol,
    MOESICoherentProtocol,
    MSICoherentProtocol,
)
from src.config import BusConfig, CacheConfig, Config, HartConfig, InstructionConfig
from src.config.memory import DmemConfig, ImemConfig
from src.core.hart_stage import HartStage
from src.cpu.decoder import decode
from src.cpu.hart import Hart
from src.memory.loader import ELFLoader
from src.memory.memory import DMEM_BASE, DataMemory, InstructionMemory
from src.system import System
from tests.helpers import run_task
from tests.test_loader import make_elf

# funct5, mnemonic, expected memory value for old=0xffffffff and operand=2.
OPERATIONS = [
    (0x01, "AMOSWAP.W", 2),
    (0x00, "AMOADD.W", 1),
    (0x04, "AMOXOR.W", 0xFFFFFFFD),
    (0x0C, "AMOAND.W", 2),
    (0x08, "AMOOR.W", 0xFFFFFFFF),
    (0x10, "AMOMIN.W", 0xFFFFFFFF),
    (0x14, "AMOMAX.W", 2),
    (0x18, "AMOMINU.W", 2),
    (0x1C, "AMOMAXU.W", 0xFFFFFFFF),
]


def amo(funct5=0, *, rd=3, rs1=1, rs2=2, aq=False, rl=False, width=2):
    return (
        funct5 << 27
        | int(aq) << 26
        | int(rl) << 25
        | rs2 << 20
        | rs1 << 15
        | width << 12
        | rd << 7
        | 0x2F
    )


def make_hart(word, mode="bus", latencies=None):
    memory = DataMemory(DmemConfig(size=4096, read_latency=3, write_latency=3))
    bus = Bus(BusConfig(latency=2), memory)
    if mode == "memory":
        port = memory
    elif mode == "bus":
        port = bus
    elif mode == "cache":
        port = Cache(CacheConfig(), bus)
    else:
        if mode == "MSI":
            protocol = MSICoherentProtocol()
        elif mode == "MESI":
            protocol = MESICoherentProtocol()
        else:
            protocol = MOESICoherentProtocol()
        bus = SnoopBus(BusConfig(latency=2), memory, protocol=protocol)
        port = CoherentCache(CacheConfig(), bus, protocol=protocol)
    imem = InstructionMemory(ImemConfig(size=16))
    imem.write(0, word, 4)
    hart = Hart(HartConfig(), imem, port, instruction_config=InstructionConfig(latencies))
    hart.write_reg(1, DMEM_BASE)
    hart.write_reg(2, 2)
    return hart, memory


@pytest.mark.parametrize("funct5,op,expected", OPERATIONS)
@pytest.mark.parametrize("aq,rl", [(False, False), (True, False), (False, True), (True, True)])
@pytest.mark.parametrize("rd,rs1,rs2", [(0, 31, 17), (31, 0, 1)])
def test_decode_amo_fields(funct5, op, expected, aq, rl, rd, rs1, rs2):
    word = amo(funct5, rd=rd, rs1=rs1, rs2=rs2, aq=aq, rl=rl)
    instruction = decode(word)
    assert instruction.word == word and instruction.op == op
    assert (instruction.rd, instruction.rs1, instruction.rs2) == (rd, rs1, rs2)
    assert (instruction.aq, instruction.rl) == (aq, rl)
    assert instruction.imm is None


def test_reject_reserved_operations_and_non_word_widths():
    supported = {code for code, _, _ in OPERATIONS} | {3}  # SC.W；本測試 rs2=2，LR.W 仍非法
    for funct5 in range(32):
        for width in range(8):
            if width == 2 and funct5 in supported:
                continue
            with pytest.raises(ValueError, match="unsupported"):
                decode(amo(funct5, width=width, aq=True, rl=True))


@pytest.mark.parametrize("mode", ["memory", "bus", "cache", "MSI", "MESI", "MOESI"])
@pytest.mark.parametrize("funct5,op,expected", OPERATIONS)
def test_amo_executes_through_each_port(mode, funct5, op, expected):
    hart, memory = make_hart(amo(funct5, aq=True, rl=True), mode)
    run_task(hart.memory_port.request_write(DMEM_BASE, -1, 4))
    result = run_task(hart.step())
    assert result.instruction.op == op and result.value == 0xFFFFFFFF
    assert memory.peek(DMEM_BASE, 4) == expected
    assert hart.read_reg(3) == 0xFFFFFFFF
    assert hart.pc == 4 and hart.stage is HartStage.IDLE


@pytest.mark.parametrize("rd", [0, 1, 2, 3])
def test_operand_aliases_and_x0_do_not_suppress_memory_update(rd):
    hart, memory = make_hart(amo(rd=rd))
    memory.write(DMEM_BASE, 5, 4)
    run_task(hart.step())
    assert memory.peek(DMEM_BASE, 4) == 7
    assert hart.read_reg(rd) == (0 if rd == 0 else 5)


def test_execute_only_captures_operands_and_writeback_waits_for_memory():
    hart, memory = make_hart(amo(aq=True, rl=True), latencies={"AMOADD.W": 4})
    memory.write(DMEM_BASE, 5, 4)
    task = hart.step()
    cycle = 0
    for duration, stage in [
        (4, HartStage.EXECUTE),
        (2, HartStage.MEMORY_ACCESS),
        (6, HartStage.MEMORY_ACCESS),
    ]:
        event = next(task)
        assert event.required_cycles == duration and hart.stage is stage
        assert memory.peek(DMEM_BASE, 4) == 5
        assert hart.pc == 0 and hart.read_reg(3) == 0
        event.start(cycle)
        cycle += duration
        assert event.done(cycle)
    assert run_task(task).value == 5
    assert hart.read_reg(3) == 5 and memory.peek(DMEM_BASE, 4) == 7
    assert cycle == 12


@pytest.mark.parametrize(
    "address,error",
    [(DMEM_BASE + 1, ValueError), (DMEM_BASE + 2, ValueError), (DMEM_BASE + 4096, IndexError)],
)
def test_atomic_address_errors_preserve_registers_and_memory(address, error):
    hart, memory = make_hart(amo())
    hart.write_reg(1, address)
    before = hart.regs.copy()
    with pytest.raises(error, match="Hart 0, PC=0x00000000"):
        run_task(hart.step())
    assert hart.regs == before and hart.pc == 0
    assert memory.peek(DMEM_BASE, len(memory), read_byte=True) == bytes(len(memory))
    assert all(not cell.state.locked and cell.state.active_accesses == 0 for cell in memory._data)


@pytest.mark.parametrize("mode", ["DIRECT", "NONE", "MSI", "MESI", "MOESI"])
@pytest.mark.parametrize("latency", [0, 2])
def test_multihart_atomic_program_and_reset_replay(mode, latency):
    # Every Hart increments the same word sixteen times, then exits.
    words = [
        0x800000B7,
        0x00100113,
        *([amo(aq=True, rl=True)] * 16),
        0x05D00893,
        0x00000513,
        0x00000073,
    ]
    code = b"".join(word.to_bytes(4, "little") for word in words)
    loader = ELFLoader(bytes(make_elf([(0, code, len(code), 5)], entry=0)))
    config = Config.from_mapping(
        {
            "system": {
                "num_cores": 4,
                "use_cache": mode != "DIRECT",
                "protocol": "NONE" if mode == "DIRECT" else mode,
                "max_cycles": 2000,
            },
            "bus": {"latency": latency},
            "dmem": {"read_latency": latency, "write_latency": latency},
            "cache": {"latency": latency},
            "instruction": {"latency": {"AMOADD.W": latency}},
        }
    )
    system = System(config, loader)
    histories = []
    for _ in range(2):
        system.run()
        assert system.finished and not system.failed
        assert system.dmem.peek(DMEM_BASE, 4) == 64
        assert max(h.read_reg(3) for h in system.harts) == 63
        assert len({h.read_reg(3) for h in system.harts}) == 4
        assert all(h.stage is HartStage.EXITED for h in system.harts)
        assert all(
            not cell.state.locked and cell.state.active_accesses == 0 for cell in system.dmem._data
        )
        events = [(hart, event.message, event.completed_cycle) for hart, event in system.events]
        assert sum(message.startswith("DMEM atomic") for _, message, _ in events) == 64
        histories.append((system.cycle, [list(h.regs) for h in system.harts], events))
        system.reset()
    assert histories[0] == histories[1]
