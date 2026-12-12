"""LR/SC decoding, stage timing and multi-Hart retry loops."""

import pytest

from src.config import Config
from src.core.hart_stage import HartStage
from src.cpu.decoder import decode
from src.memory.loader import ELFLoader
from src.memory.memory import DMEM_BASE
from src.system import System
from tests.helpers import run_task
from tests.test_hart_atomic import amo, make_hart
from tests.test_loader import make_elf


@pytest.mark.parametrize("aq,rl", [(False, False), (True, False), (False, True), (True, True)])
@pytest.mark.parametrize("rd,rs1", [(0, 31), (31, 0), (1, 1)])
def test_lr_sc_fields(aq, rl, rd, rs1):
    lr = decode(amo(2, rs2=0, rd=rd, rs1=rs1, aq=aq, rl=rl))
    sc = decode(amo(3, rs2=17, rd=rd, rs1=rs1, aq=aq, rl=rl))
    assert (lr.op, lr.rd, lr.rs1, lr.rs2) == ("LR.W", rd, rs1, None)
    assert (sc.op, sc.rd, sc.rs1, sc.rs2) == ("SC.W", rd, rs1, 17)
    assert (lr.aq, lr.rl) == (aq, rl) == (sc.aq, sc.rl)


@pytest.mark.parametrize("rs2", range(1, 32))
def test_lr_rejects_nonzero_rs2(rs2):
    with pytest.raises(ValueError, match="unsupported"):
        decode(amo(2, rs2=rs2))


@pytest.mark.parametrize("mode", ["memory", "bus", "cache", "MSI", "MESI", "MOESI"])
@pytest.mark.parametrize("rd", [0, 1, 2, 3])
def test_lr_sc_writeback_aliases_and_x0(mode, rd):
    hart, mm = make_hart(amo(2, rs2=0, rd=rd), mode)
    mm.write(DMEM_BASE, 0xFFFFFFFF, 4)
    result = run_task(hart.step())
    assert result.value == 0xFFFFFFFF
    assert hart.read_reg(rd) == (0 if rd == 0 else 0xFFFFFFFF)
    hart.write_reg(1, DMEM_BASE)
    hart.write_reg(2, 7)
    hart.imem.write(4, amo(3, rd=rd), 4)
    result = run_task(hart.step())
    assert result.value == 0
    assert hart.read_reg(rd) == 0
    assert mm.peek(DMEM_BASE, 4) == 7
    assert hart.pc == 8 and hart.stage is HartStage.IDLE
    hart.imem.write(8, amo(3), 4)
    hart.write_reg(1, DMEM_BASE)
    run_task(hart.step())
    assert hart.read_reg(3) == 1
    assert mm.peek(DMEM_BASE, 4) == 7


@pytest.mark.parametrize("funct5", [2, 3])
@pytest.mark.parametrize("latency", [0, 4])
def test_lr_sc_commit_after_cpu_bus_and_memory_events(funct5, latency):
    op = "LR.W" if funct5 == 2 else "SC.W"
    hart, mm = make_hart(amo(funct5, rs2=0 if funct5 == 2 else 2), latencies={op: latency})
    mm.write(DMEM_BASE, 9, 4)
    if funct5 == 3:
        run_task(mm.request_load_reserved(DMEM_BASE, 0))
    hart.write_reg(3, 99)
    task = hart.step()
    for duration in (latency, 2, 3):
        event = next(task)
        assert event.required_cycles == duration
        assert hart.pc == 0 and hart.read_reg(3) == 99
        assert mm.peek(DMEM_BASE, 4) == 9
    run_task(task)
    assert hart.read_reg(3) == (9 if funct5 == 2 else 0)
    assert mm.peek(DMEM_BASE, 4) == (9 if funct5 == 2 else 2)


@pytest.mark.parametrize("funct5", [2, 3])
@pytest.mark.parametrize(
    "address,error",
    [(DMEM_BASE + 1, ValueError), (DMEM_BASE + 2, ValueError), (DMEM_BASE + 4096, IndexError)],
)
def test_address_errors_do_not_write_back(funct5, address, error):
    hart, mm = make_hart(amo(funct5, rs2=0 if funct5 == 2 else 2))
    hart.write_reg(1, address)
    before = hart.regs.copy()
    with pytest.raises(error, match="Hart 0, PC=0x00000000"):
        run_task(hart.step())
    assert hart.regs == before and hart.pc == 0
    assert all(not c.state.locked and c.state.active_accesses == 0 for c in mm._data)


@pytest.mark.parametrize("mode", ["memory", "bus", "cache", "MSI", "MESI", "MOESI"])
def test_hart_reset_clears_only_its_reservation(mode):
    hart, mm = make_hart(amo(2, rs2=0), mode)
    run_task(hart.step())
    run_task(mm.request_load_reserved(DMEM_BASE, 1))
    hart.reset()
    assert all(c.state.reservations == {1} for c in mm._data[:4])
    assert run_task(mm.request_store_conditional(DMEM_BASE, 7, 0)) == 1
    assert run_task(mm.request_store_conditional(DMEM_BASE, 7, 1)) == 0


def bne(rs1, offset):
    imm = offset & 0x1FFF
    return (
        (imm >> 12) << 31
        | ((imm >> 5) & 63) << 25
        | rs1 << 15
        | 1 << 12
        | ((imm >> 1) & 15) << 8
        | ((imm >> 11) & 1) << 7
        | 0x63
    )


@pytest.mark.parametrize("mode", ["DIRECT", "NONE", "MSI", "MESI", "MOESI"])
@pytest.mark.parametrize("latency", [0, 2])
def test_four_harts_retry_until_all_increments_commit_and_reset_replays(mode, latency):
    # Each Hart retries LR/add/SC until it has committed eight increments.
    words = [
        0x800000B7,
        0x00800213,
        amo(2, rs2=0),
        0x00118193,
        amo(3, rd=5, rs2=3),
        bne(5, -12),
        0xFFF20213,
        bne(4, -20),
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
                "max_cycles": 10000,
            },
            "imem": {"size": "2^10"},
            "dmem": {"size": "2^12", "read_latency": latency, "write_latency": latency},
            "bus": {"latency": latency},
            "cache": {"latency": latency},
            "instruction": {"latency": {"LR.W": latency, "SC.W": latency}},
        }
    )
    system = System(config, loader)
    histories = []
    for _ in range(2):
        system.run()
        assert system.finished and not system.failed
        assert system.dmem.peek(DMEM_BASE, 4) == 32
        assert all(h.read_reg(4) == 0 and h.read_reg(5) == 0 for h in system.harts)
        assert not system.dmem._reservations
        assert all(not c.state.locked and not c.state.reservations for c in system.dmem._data)
        events = [(hart, event.message, event.completed_cycle) for hart, event in system.events]
        assert sum(message.startswith("DMEM sc") for _, message, _ in events) > 32
        histories.append((system.cycle, [h.regs.copy() for h in system.harts], events))
        system.reset()
    assert histories[0] == histories[1]
