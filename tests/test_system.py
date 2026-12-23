"""Exercise the shared clock and plain event-list scheduler."""

import pytest

from src.config import BusConfig, Config, DmemConfig, InstructionConfig, SystemConfig
from src.config.instruction import DEFAULT_INSTRUCTION_LATENCIES
from src.memory.loader import ELFLoader
from src.memory.memory import DMEM_BASE
from src.system import System
from tests.helpers import pending_events
from tests.test_loader import make_elf

NOP = 0x00000013
LOAD = 0x0000A183  # lw x3, 0(x1)
STORE = 0x0020A023  # sw x2, 0(x1)
EXIT = [0x05D00893, 0x00000513, 0x00000073]


def make_system(words, *, cores=1, bus=2, memory=3, limit=None, latencies=None):
    code = b"".join(word.to_bytes(4, "little") for word in words)
    loader = ELFLoader(bytes(make_elf([(0, code, len(code), 5)], entry=0)))
    config = Config(
        system=SystemConfig(num_cores=cores, max_cycles=limit, use_cache=False),
        bus=BusConfig(request_latency=bus),
        dmem=DmemConfig(read_latency=memory, write_latency=memory),
        instruction=InstructionConfig(
            latency=dict.fromkeys(DEFAULT_INSTRUCTION_LATENCIES, 1) | (latencies or {})
        ),
    )
    return System(config, loader)


def test_shared_components_and_per_hart_startup():
    system = make_system(EXIT, cores=4)
    assert system.cycle == 0 and pending_events(system) == []
    for i, hart in enumerate(system.harts):
        assert hart.imem is system.imem and hart.memory_port is system.bus
        assert hart.console is system.console
        assert hart.pc == system.image.entry_point
        assert hart.read_reg(10) == i and hart.read_reg(11) == 4
        assert hart.read_reg(2) == system.dmem.end_address - i * 1024
    assert system.run() == 3
    assert system.finished and not system.failed
    system.step()
    assert system.cycle == 3 and pending_events(system) == []


@pytest.mark.parametrize("word", [LOAD, STORE])
def test_bus_then_memory_events_removed_at_completion(word):
    system = make_system([word, *EXIT])
    hart = system.harts[0]
    hart.write_reg(1, DMEM_BASE)
    hart.write_reg(2, 42)
    system.dmem.write(DMEM_BASE, 7, 4)
    system.step()
    owner, bus_event = pending_events(system)[0]
    assert owner == 0 and bus_event.start_cycle == 1
    assert bus_event.required_cycles == 2 and hart.pc == 0
    system.step()
    assert pending_events(system) == [(0, bus_event)]
    system.step()
    owner, memory_event = pending_events(system)[0]
    assert bus_event.completed_cycle == 3
    assert memory_event is not bus_event and memory_event.start_cycle == 3
    assert memory_event.required_cycles == 3
    system.run(2)
    assert hart.pc == 0 and hart.read_reg(3) == 0
    assert system.peek(DMEM_BASE, 4) == 7
    system.step()
    assert memory_event.completed_cycle == 6
    assert hart.pc == 4
    assert pending_events(system)[0][1].message.startswith("CPU execute ADDI")
    assert pending_events(system)[0][1].start_cycle == 6
    assert hart.read_reg(3) == (7 if word == LOAD else 0)
    assert system.peek(DMEM_BASE, 4) == (42 if word == STORE else 7)
    assert system.run() == 3


@pytest.mark.parametrize("bus,memory", [(0, 0), (0, 2), (2, 0), (2, 3)])
def test_concurrent_harts_and_zero_latency(bus, memory):
    system = make_system([STORE, *EXIT], cores=4, bus=bus, memory=memory)
    for i, hart in enumerate(system.harts):
        hart.write_reg(1, DMEM_BASE)
        hart.write_reg(2, i + 10)
    system.step()
    assert len(pending_events(system)) == 4
    system.run(bus + memory)
    assert all(e.message.startswith("CPU execute ADDI") for _, e in pending_events(system))
    assert all(e.start_cycle == 1 + bus + memory for _, e in pending_events(system))
    assert system.peek(DMEM_BASE, 4) == 13
    assert all(hart.pc == 4 for hart in system.harts)
    assert system.run() == 3


def test_same_cycle_completions_follow_list_order_not_hart_id():
    system = make_system([STORE, NOP, STORE, *EXIT], cores=2, bus=1, memory=2)
    for i, hart in enumerate(system.harts):
        hart.write_reg(1, DMEM_BASE)
        hart.write_reg(2, 10 + i)
    system.harts[0].pc = 4
    system.step()
    system.bus.config = BusConfig(latency=0)
    system.step()
    assert [owner for owner, event in pending_events(system)] == [1, 0]
    assert all(event.start_cycle == 2 for owner, event in pending_events(system))
    system.run(2)
    assert all(e.message.startswith("CPU") for _, e in pending_events(system))
    assert system.peek(DMEM_BASE, 4) == 10
    memory_events = [(owner, e) for owner, e in system.events if not e.message.startswith("CPU")]
    assert [owner for owner, event in memory_events] == [1, 1, 0]
    assert [event.completed_cycle for owner, event in memory_events] == [2, 4, 4]


def test_pause_preserves_pending_event_and_matches_continuous_run():
    paused = make_system([LOAD, *EXIT])
    continuous = make_system([LOAD, *EXIT])
    for system in (paused, continuous):
        system.harts[0].write_reg(1, DMEM_BASE)
        system.dmem.write(DMEM_BASE, 91, 4)
    paused.run(1)
    event = pending_events(paused)[0][1]
    assert paused.run(0) == 0 and pending_events(paused)[0][1] is event
    paused.run(1)
    assert pending_events(paused)[0][1] is event and event.start_cycle == 1
    paused.run()
    continuous.run()
    assert paused.cycle == continuous.cycle
    assert paused.harts[0].regs == continuous.harts[0].regs


def test_cycle_limit_allows_exit_at_limit():
    system = make_system(EXIT, limit=3)
    assert system.run() == 3 and system.finished


def test_cycle_limit_reports_context_without_completing_pending_store():
    system = make_system([STORE, *EXIT], limit=4)
    system.harts[0].write_reg(1, DMEM_BASE)
    system.harts[0].write_reg(2, 42)
    with pytest.raises(TimeoutError, match=r"cycle 4.*max_cycles=4.*Hart 0 PC=0x00000000"):
        system.run()
    assert system.cycle == 4 and len(pending_events(system)) == 1
    assert system.peek(DMEM_BASE, 4) == 0
    assert system.run(0) == 0
    with pytest.raises(TimeoutError):
        system.step()
    assert system.cycle == 4


def test_nonzero_exit_does_not_stop_other_harts():
    system = make_system([0x05D00893, 0x00000073], cores=2)
    system.run()
    assert system.finished and system.failed
    assert [hart.exit_code for hart in system.harts] == [0, 1]


def test_reset_one_hart_preserves_other_console_output():
    system = make_system(EXIT, cores=2)
    system.console.write_output(0, b"first\npartial")
    system.console.write_output(1, b"second\nremaining")
    system.harts[0].reset()
    assert system.console.take_output_lines() == [(1, b"second")]
    assert system.console.output_buffers == {1: b"remaining"}


@pytest.mark.parametrize("cycles", [1, 3])
def test_system_reset_cancels_pending_bus_and_memory_stores(cycles):
    system = make_system([STORE, *EXIT], cores=2)
    for hart in system.harts:
        hart.write_reg(1, DMEM_BASE)
        hart.write_reg(2, 99)
    system.run(cycles)
    tasks = list(system.active_transactions)
    events = [event for owner, event in pending_events(system)]
    components = (system.imem, system.dmem, system.bus, system.console, *system.harts)
    system.reset()
    assert system.cycle == 0 and pending_events(system) == []
    assert system.active_transactions == []
    assert all(task.task.gi_frame is None for task in tasks)
    assert all(event.completed_cycle is None for event in events)
    assert components == (system.imem, system.dmem, system.bus, system.console, *system.harts)
    for i, hart in enumerate(system.harts):
        assert hart.pc == 0 and not hart.exited and hart.exit_code is None
        assert hart.read_reg(1) == 0 and hart.read_reg(10) == i
        assert hart.read_reg(2) == system.dmem.end_address - i * 1024
        assert hart.read_reg(11) == 2
    assert system.peek(DMEM_BASE, 4) == 0


def test_reset_restores_elf_data_and_clears_bss_stack_and_console():
    system = System(
        Config(instruction=InstructionConfig({"ADDI": 2})), ELFLoader(bytes(make_elf()))
    )
    system.run(1)
    system.imem.write(16, 0, 4)
    system.dmem.write(DMEM_BASE + 8, b"\xff" * 16, 16, write_byte=True)
    system.dmem.write(system.dmem.end_address - 4, 99, 4)
    system.console.write_output(0, b"line\ntail")
    system.reset()
    system.reset()
    assert system.imem.peek(16, 4) == 0x00700513
    assert system.peek(DMEM_BASE + 8, 4) == 7
    assert system.peek(DMEM_BASE + 12, 12, read_byte=True) == bytes(12)
    assert system.peek(system.dmem.end_address - 4, 4) == 0
    assert system.console.output_lines == [] and system.console.output_buffers == {}
    assert system.harts[0].pc == 16 and system.harts[0].read_reg(10) == 0


def test_reset_after_exit_can_run_again():
    system = make_system(EXIT, cores=2, limit=3)
    assert system.run() == 3
    system.reset()
    assert not system.finished and not system.failed
    assert system.run() == 3 and system.finished


def test_reset_after_timeout_restarts_cycle_budget():
    system = make_system([NOP, *EXIT], limit=2)
    with pytest.raises(TimeoutError):
        system.run()
    system.reset()
    assert system.run(1) == 1 and system.cycle == 1
    assert system.harts[0].pc == 4


def test_dump_only_completed_events_and_preserves_history(capsys):
    system = make_system([LOAD, *EXIT])
    system.harts[0].write_reg(1, DMEM_BASE)
    assert system.dump() == ""
    assert capsys.readouterr().out == ""
    system.step()
    bus_event = pending_events(system)[0][1]
    cpu_event = system.events[0][1]
    cpu_line = (
        "[hart 0] start_cycle=0 required_cycles=1 completed_cycle=1 | CPU execute LW, PC=0x00000000"
    )
    assert system.dump() == cpu_line
    assert capsys.readouterr().out == ""
    system.run(2)
    assert system.events == [(0, cpu_event), (0, bus_event)]
    memory_event = pending_events(system)[0][1]
    expected = cpu_line + (
        "\n[hart 0] start_cycle=1 required_cycles=2 completed_cycle=3 | Bus read 0x80000000, size=4"
    )
    assert system.dump() == expected
    assert system.dump() == expected
    assert system.cycle == 3 and pending_events(system) == [(0, memory_event)]
    system.run(3)
    assert system.events == [(0, cpu_event), (0, bus_event), (0, memory_event)]
    assert system.dump() == expected + (
        "\n[hart 0] start_cycle=3 required_cycles=3 completed_cycle=6 "
        "| DMEM read 0x80000000, size=4"
    )
    system.reset()
    assert system.events == []
    assert system.dump() == ""
    assert capsys.readouterr().out == ""


def test_completed_history_includes_zero_cycle_events():
    system = make_system([LOAD, *EXIT], bus=0, memory=0)
    system.harts[0].write_reg(1, DMEM_BASE)
    system.step()
    assert pending_events(system)[0][1].message.startswith("CPU execute ADDI")
    assert len(system.events) == 2
    owner, event = system.events[1]
    assert owner == 0 and event.required_cycles == 0
    assert event.start_cycle == event.completed_cycle == 1


def test_history_records_completion_order_not_issue_order():
    system = make_system([LOAD, *EXIT], cores=2)
    for hart in system.harts:
        hart.write_reg(1, DMEM_BASE)
    system.step()
    pending_events(system)[0][1].required_cycles = 5
    system.run(5)
    assert [owner for owner, event in system.events] == [0, 1, 1, 0, 1]
    assert [event.completed_cycle for owner, event in system.events] == [1, 1, 3, 6, 6]


def test_cpu_events_account_for_all_cycles_without_extra_scheduler_delay():
    system = make_system([LOAD, *EXIT])
    system.harts[0].write_reg(1, DMEM_BASE)
    system.run()
    events = [event for owner, event in system.events]
    assert [event.message.split()[0] for event in events] == [
        "CPU",
        "Bus",
        "DMEM",
        "CPU",
        "CPU",
        "CPU",
    ]
    assert [(event.start_cycle, event.completed_cycle) for event in events] == [
        (0, 1),
        (1, 3),
        (3, 6),
        (6, 7),
        (7, 8),
        (8, 9),
    ]
    assert sum(event.required_cycles for event in events) == system.cycle == 9


@pytest.mark.parametrize("cores", [1, 2])
def test_per_op_latency_reaches_each_hart_and_survives_reset(cores):
    words = [0x00200093, 0x00300113, 0x022081B3, *EXIT]  # x1=2; x2=3; MUL x3,x1,x2
    system = make_system(words, cores=cores, latencies={"ADDI": 3, "MUL": 7, "ECALL": 2})
    for _ in range(2):
        assert system.run() == 21
        assert all(h.read_reg(3) == 6 and h.exit_code == 0 for h in system.harts)
        assert all(h.instruction_config is system.config.instruction for h in system.harts)
        for owner in range(cores):
            events = [e for hart_id, e in system.events if hart_id == owner]
            assert [e.required_cycles for e in events] == [3, 3, 7, 3, 3, 2]
            assert events[2].message.startswith("CPU execute MUL")
        system.reset()


def test_load_execution_latency_finishes_before_bus_and_memory():
    system = make_system([LOAD, *EXIT], latencies={"LW": 4})
    hart = system.harts[0]
    hart.write_reg(1, DMEM_BASE)
    system.dmem.write(DMEM_BASE, 42, 4)
    system.run(3)
    owner, event = pending_events(system)[0]
    assert event.message.startswith("CPU execute LW")
    assert event.start_cycle == 0 and event.required_cycles == 4
    assert event.completed_cycle is None and hart.pc == 0 and hart.read_reg(3) == 0
    system.step()
    assert event.completed_cycle == 4
    assert pending_events(system)[0][1].message.startswith("Bus read")
    assert pending_events(system)[0][1].start_cycle == 4
    system.run(5)
    assert hart.pc == 4 and hart.read_reg(3) == 42
    assert [(e.start_cycle, e.completed_cycle) for _, e in system.events] == [
        (0, 4),
        (4, 6),
        (6, 9),
    ]
    assert system.run() == 3


def test_timeout_and_reset_during_multi_cycle_execute():
    system = make_system([0x00500093, *EXIT], limit=2, latencies={"ADDI": 4})
    with pytest.raises(TimeoutError):
        system.run()
    hart = system.harts[0]
    assert hart.pc == 0 and hart.read_reg(1) == 0
    assert system.events == []
    task = system.active_transactions[0]
    system.reset()
    assert task.task.gi_frame is None and pending_events(system) == []
    system.step()
    assert pending_events(system)[0][1].required_cycles == 4
    assert pending_events(system)[0][1].start_cycle == 0
