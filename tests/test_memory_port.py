"""All timed data-access components implement the abstract MemoryPort interface."""

from inspect import isabstract, signature

import pytest

from src.bus.bus import Bus
from src.bus.snoop_bus import SnoopBus
from src.cache.cache import Cache
from src.cache.coherent_cache import CoherentCache
from src.cache.coherent_protocol import MSICoherentProtocol
from src.config import BusConfig, CacheConfig, HartConfig
from src.config.memory import DmemConfig, ImemConfig
from src.core.atomic import AtomicOperation
from src.core.memory_port import MemoryPort
from src.cpu.hart import Hart
from src.memory.memory import DMEM_BASE, DataMemory, InstructionMemory, Memory
from tests.helpers import run_task


def test_interface_cannot_be_instantiated():
    with pytest.raises(TypeError):
        MemoryPort()


def test_memory_inheritance_is_single_and_requests_are_shared():
    assert Memory.__bases__ == (MemoryPort,)
    assert DataMemory.__bases__ == (Memory,)
    assert InstructionMemory.__bases__ == (Memory,)
    for component in (InstructionMemory, DataMemory):
        assert component.request_read is Memory.request_read
        assert component.request_atomic is Memory.request_atomic
        assert component.request_load_reserved is Memory.request_load_reserved
        assert component.request_store_conditional is Memory.request_store_conditional


@pytest.mark.parametrize(
    "component,label,latency",
    [
        (Memory, "Memory", 0),
        (InstructionMemory, "IMEM", 0),
        (DataMemory, "DMEM", 3),
    ],
)
def test_all_memories_provide_concrete_port_operations(component, label, latency):
    if component is DataMemory:
        memory = component(
            DmemConfig(size=32, base_address=0x1000, read_latency=latency, write_latency=latency)
        )
    elif component is InstructionMemory:
        memory = component(ImemConfig(size=32, base_address=0x1000))
    else:
        memory = component(size=32, base_address=0x1000)
    task = memory.request_write(0x1000, 7, 4)
    event = next(task)
    assert event.required_cycles == latency
    assert event.message.startswith(label + " write ")
    assert memory.peek(0x1000, 4) == 0
    run_task(task)
    assert run_task(memory.request_read(0x1000, 4)) == 7
    assert run_task(memory.request_atomic(0x1000, AtomicOperation.ADD, 1)) == 7
    assert run_task(memory.request_load_reserved(0x1000, 0)) == 8
    assert run_task(memory.request_store_conditional(0x1000, 9, 0)) == 0
    assert memory.peek(0x1000, 4) == 9
    run_task(memory.request_load_reserved(0x1000, 0))
    memory.reset()
    assert not memory._reservations
    assert memory.peek(0x1000, 4) == 0


@pytest.mark.parametrize(
    "component", [Cache, CoherentCache, Bus, SnoopBus, Memory, InstructionMemory, DataMemory]
)
def test_components_inherit_and_implement_port(component):
    assert issubclass(component, MemoryPort)
    assert not isabstract(component)
    assert signature(component.request_read) == signature(MemoryPort.request_read)
    assert signature(component.request_write) == signature(MemoryPort.request_write)
    assert signature(component.request_atomic) == signature(MemoryPort.request_atomic)
    assert signature(component.request_load_reserved) == signature(MemoryPort.request_load_reserved)
    assert signature(component.request_store_conditional) == signature(
        MemoryPort.request_store_conditional
    )
    assert signature(component.clear_reservation) == signature(MemoryPort.clear_reservation)
    assert signature(component.peek) == signature(MemoryPort.peek)


def test_atomic_is_required_by_interface():
    class MissingAtomic(MemoryPort):
        request_read = DataMemory.request_read
        request_write = DataMemory.request_write
        peek = DataMemory.peek
        request_load_reserved = DataMemory.request_load_reserved
        request_store_conditional = DataMemory.request_store_conditional
        clear_reservation = DataMemory.clear_reservation

    assert MissingAtomic.__abstractmethods__ == {"request_atomic"}
    with pytest.raises(TypeError, match="request_atomic"):
        MissingAtomic()


def test_components_keep_their_own_config():
    imem_config = ImemConfig(size=64, base_address=0x1000)
    dmem_config = DmemConfig(size=4096, read_latency=7, write_latency=7)
    bus_config = BusConfig(latency=2)
    cache_config = CacheConfig(replacement="LRU")
    imem = InstructionMemory(imem_config)
    dmem = DataMemory(dmem_config)
    bus = Bus(bus_config, dmem)
    protocol = MSICoherentProtocol()
    snoop_bus = SnoopBus(bus_config, dmem, protocol=protocol)
    cache = Cache(cache_config, bus)
    coherent_cache = CoherentCache(cache_config, snoop_bus, protocol=protocol)
    assert imem.config is imem_config
    assert dmem.config is dmem_config
    assert bus.config is snoop_bus.config is bus_config
    assert cache.config is coherent_cache.config is cache_config
    assert len(imem) == imem_config.size
    assert len(dmem) == dmem_config.size
    assert next(dmem.request_read(DMEM_BASE, 4)).required_cycles == dmem_config.read_latency


@pytest.mark.parametrize("component", [Cache, CoherentCache, Bus, SnoopBus, DataMemory])
def test_hart_uses_one_port_for_store_load_and_stdout(component, capsys):
    dmem = DataMemory(DmemConfig(size=2048, read_latency=3, write_latency=3))
    bus = Bus(BusConfig(latency=1), dmem)
    protocol = MSICoherentProtocol()
    snoop_bus = SnoopBus(BusConfig(latency=1), dmem, protocol=protocol)
    ports = {
        DataMemory: dmem,
        Bus: bus,
        SnoopBus: snoop_bus,
        Cache: Cache(CacheConfig(), bus),
        CoherentCache: CoherentCache(CacheConfig(), snoop_bus, protocol=protocol),
    }
    port = ports[component]
    imem = InstructionMemory(ImemConfig(size=64))
    hart = Hart(HartConfig(), imem, memory_port=port)
    assert not hasattr(hart, "bus") and not hasattr(hart, "cache")
    hart.write_reg(1, DMEM_BASE)
    hart.write_reg(2, 0x0A80)
    imem.write(0, 0x0020A023, 4)  # SW x2, 0(x1)
    imem.write(4, 0x00008183, 4)  # LB x3, 0(x1)
    imem.write(8, 0x00000073, 4)  # ECALL

    run_task(hart.step())
    assert port.peek(DMEM_BASE, 4) == 0x0A80
    run_task(hart.step())
    assert hart.read_reg(3) == 0xFFFFFF80

    run_task(port.request_write(DMEM_BASE, b"ok\n", 3, write_byte=True))
    hart.write_reg(17, 64)
    hart.write_reg(10, 1)
    hart.write_reg(11, DMEM_BASE)
    hart.write_reg(12, 3)
    task = hart.step()
    event = next(task)
    assert event.message.startswith("CPU execute ECALL")
    event.start(0)
    assert event.done(event.required_cycles)
    with pytest.raises(StopIteration):
        next(task)
    assert capsys.readouterr().out == "[hart 0] ok\n"
    assert hart.read_reg(10) == 3

    hart.reset()
    assert hart.memory_port is port
