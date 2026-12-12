"""Register and instruction-fetch tests for the local simplified Hart."""

import pytest

from src.bus.bus import Bus
from src.config import DISPLAY_CONFIG, BusConfig, HartConfig
from src.config.hart import A0_REG, A1_REG, SP_REG
from src.config.memory import DmemConfig, ImemConfig
from src.core.instruction import Instruction
from src.cpu.hart import Hart
from src.memory.memory import DataMemory, InstructionMemory


def test_registers_start_with_config_defaults():
    hart = Hart(
        HartConfig(),
        InstructionMemory(ImemConfig(size=16)),
        Bus(BusConfig(latency=0), DataMemory(DmemConfig(size=64, read_latency=3, write_latency=3))),
    )
    expected = [0] * 32
    expected[A1_REG] = 1
    assert hart.regs == expected
    assert hart.pc == 0


@pytest.mark.parametrize("index", [1, 2, 10, 31])
@pytest.mark.parametrize("value,expected", [(42, 42), (-1, 0xFFFFFFFF), (0x100000001, 1)])
def test_register_write_keeps_low_32_bits(index, value, expected):
    hart = Hart(
        HartConfig(),
        InstructionMemory(ImemConfig(size=16)),
        Bus(BusConfig(latency=0), DataMemory(DmemConfig(size=64, read_latency=3, write_latency=3))),
    )
    hart.write_reg(index, value)
    assert hart.read_reg(index) == expected


def test_x0_ignores_writes():
    hart = Hart(
        HartConfig(),
        InstructionMemory(ImemConfig(size=16)),
        Bus(BusConfig(latency=0), DataMemory(DmemConfig(size=64, read_latency=3, write_latency=3))),
    )
    hart.write_reg(0, -1)
    assert hart.read_reg(0) == 0
    assert hart.regs[0] == 0


def test_harts_share_imem_but_not_registers_or_pc():
    imem = InstructionMemory(ImemConfig(size=16))
    first = Hart(
        HartConfig(hart_id=0, num_cores=2),
        imem,
        Bus(BusConfig(latency=0), DataMemory(DmemConfig(size=64, read_latency=3, write_latency=3))),
    )
    second = Hart(
        HartConfig(hart_id=1, num_cores=2),
        imem,
        Bus(BusConfig(latency=0), DataMemory(DmemConfig(size=64, read_latency=3, write_latency=3))),
    )
    first.write_reg(5, 123)
    first.pc = 4
    assert second.read_reg(5) == 0
    assert second.pc == 0
    assert first.imem is second.imem


def test_reset_applies_startup_values_without_changing_imem():
    imem = InstructionMemory(ImemConfig(size=16))
    imem.write(4, 0x00A00093, 4)
    config = HartConfig(hart_id=2, entry_point=4, stack_pointer=0x80001000, num_cores=4)
    hart = Hart(
        config,
        imem,
        Bus(BusConfig(latency=0), DataMemory(DmemConfig(size=64, read_latency=3, write_latency=3))),
    )
    initial_registers = hart.regs.copy()
    initial_pc = hart.pc
    hart.write_reg(31, 123)
    hart.pc = 12
    hart.reset()
    expected = [0] * 32
    expected[SP_REG] = 0x80001000
    expected[A0_REG] = 2
    expected[A1_REG] = 4
    assert hart.regs == expected
    assert hart.pc == 4
    assert hart.fetch() == 0x00A00093
    assert hart.config is config
    assert hart.regs == initial_registers
    assert hart.pc == initial_pc


@pytest.mark.parametrize("size", [16, 64])
@pytest.mark.parametrize("base", [0, 0x1000])
def test_fetch_reads_four_little_endian_bytes_without_advancing(size, base):
    imem = InstructionMemory(ImemConfig(size=size, base_address=base))
    address = base + size - 4
    imem.write(address, b"\x93\x00\xa0\x00", 4, write_byte=True)
    hart = Hart(
        HartConfig(entry_point=address),
        imem,
        Bus(BusConfig(latency=0), DataMemory(DmemConfig(size=64, read_latency=3, write_latency=3))),
    )
    initial_registers = hart.regs.copy()
    assert hart.fetch() == 0x00A00093
    assert hart.fetch() == 0x00A00093
    assert hart.pc == address
    assert hart.regs == initial_registers


@pytest.mark.parametrize("pc,error_type", [(2, ValueError), (16, IndexError)])
def test_fetch_errors_include_hart_and_pc_without_changing_state(pc, error_type):
    hart = Hart(
        HartConfig(hart_id=3, entry_point=pc),
        InstructionMemory(ImemConfig(size=16)),
        Bus(BusConfig(latency=0), DataMemory(DmemConfig(size=64, read_latency=3, write_latency=3))),
    )
    hart.write_reg(5, 123)
    with pytest.raises(error_type) as error:
        hart.fetch()
    assert f"Hart 3, PC={DISPLAY_CONFIG.format_address(pc)}" in str(error.value)
    assert hart.pc == pc
    assert hart.read_reg(5) == 123


def test_fetch_diagnostics_use_display_config(monkeypatch):
    monkeypatch.setattr(DISPLAY_CONFIG, "address_format", "04X")
    hart = Hart(
        HartConfig(hart_id=1, entry_point=0xAB),
        InstructionMemory(ImemConfig(size=16)),
        Bus(BusConfig(latency=0), DataMemory(DmemConfig(size=64, read_latency=3, write_latency=3))),
    )
    with pytest.raises(ValueError, match="Hart 1, PC=0x00AB"):
        hart.fetch()


def test_fetch_then_decode_does_not_execute_or_change_state():
    imem = InstructionMemory(ImemConfig(size=16))
    imem.write(4, 0x00A00093, 4)
    hart = Hart(
        HartConfig(entry_point=4),
        imem,
        Bus(BusConfig(latency=0), DataMemory(DmemConfig(size=64, read_latency=3, write_latency=3))),
    )
    before = hart.regs.copy()
    instruction = hart.decode(hart.fetch())
    assert instruction == Instruction(0x00A00093, "ADDI", rd=1, rs1=0, imm=10)
    assert hart.regs == before
    assert hart.pc == 4


def test_decode_error_uses_display_config_and_hart_context(monkeypatch):
    monkeypatch.setattr(DISPLAY_CONFIG, "address_format", "08X")
    hart = Hart(
        HartConfig(hart_id=2, entry_point=4),
        InstructionMemory(ImemConfig(size=16)),
        Bus(BusConfig(latency=0), DataMemory(DmemConfig(size=64, read_latency=3, write_latency=3))),
    )
    before = hart.regs.copy()
    with pytest.raises(ValueError) as error:
        hart.decode(0xFFFFFFFF)
    assert "Hart 2, PC=0x00000004" in str(error.value)
    assert "0xFFFFFFFF" in str(error.value)
    assert hart.regs == before
    assert hart.pc == 4
