"""Component connections, global cycle advancement and execution limits."""

from src.bus.bus import Bus
from src.bus.snoop_bus import SnoopBus
from src.cache.cache import Cache
from src.cache.coherent_cache import CoherentCache
from src.cache.coherent_protocol import (
    CoherentProtocol,
    MESICoherentProtocol,
    MOESICoherentProtocol,
    MSICoherentProtocol,
)
from src.cache.replacement_policy import RandomReplacementPolicy
from src.config import DISPLAY_CONFIG, Config, HartConfig
from src.config.validation import require_int
from src.core.event import Event, Transication
from src.cpu.hart import Hart
from src.io.console import Console
from src.memory.loader import ELFLoader
from src.memory.memory import DataMemory, InstructionMemory


class System:
    """Advance active transactions and retain the latest completed task per Hart."""

    def __init__(self, config: Config, loader: ELFLoader):
        config.validate()
        self.config = config
        self._loader = loader
        DISPLAY_CONFIG.address_format = config.display.address_format
        self.imem = InstructionMemory(config.imem)
        self.dmem = DataMemory(config.dmem)
        self.image = loader.load_into(
            self.imem, self.dmem, stack_bytes=config.system.num_cores * config.dmem.stack_size
        )
        if config.system.protocol == "MSI":
            protocol = MSICoherentProtocol()
        elif config.system.protocol == "MESI":
            protocol = MESICoherentProtocol()
        elif config.system.protocol == "MOESI":
            protocol = MOESICoherentProtocol()
        else:
            protocol = None
        self.bus = (
            SnoopBus(config.bus, self.dmem, protocol=protocol)
            if config.system.use_cache and protocol is not None
            else Bus(config.bus, self.dmem)
        )
        self.console = Console()
        self.harts, self.caches = self._create_harts_and_caches(protocol)
        self.cycle = 0
        self.active_transactions: list[Transication] = []  # 正在執行，依目前 Event 發起順序排列
        self.transactions: list[Transication | None] = [None] * len(self.harts)
        self.events: list[tuple[int, Event]] = []  # Raw completion order, capped by keeping_event.

    @property
    def loader(self) -> ELFLoader:
        """Reuse the loaded ELF when constructing a system with another config."""
        return self._loader

    @property
    def finished(self) -> bool:
        return all(hart.exited for hart in self.harts)

    @property
    def failed(self) -> bool:
        return any(hart.exited and hart.exit_code != 0 for hart in self.harts)

    def reset(self) -> None:
        """Cancel pending instructions and restore the loaded program's startup state."""
        for transaction in self.active_transactions:
            transaction.close()
        self.events.clear()
        self.transactions[:] = [None] * len(self.harts)
        self.active_transactions.clear()
        for cache in self.caches:
            cache.reset()
        self.cycle = 0
        self.imem.reset()
        self.console.current_cycle = 0
        self.dmem.reset()
        self.image = self._loader.load_into(
            self.imem,
            self.dmem,
            stack_bytes=self.config.system.num_cores * self.config.dmem.stack_size,
        )
        for hart in self.harts:
            hart.reset()

    def step(self) -> None:
        """Settle this cycle, then advance one cycle unless all Harts have exited."""
        if self.finished:
            return

        self._check_cycle_limit()
        self._process_current_cycle()
        if self.finished:
            return
        self.cycle += 1
        self._process_current_cycle()
        self._check_cycle_limit()

    def run(self, steps: int | None = None) -> int:
        """Run to exit or for a cycle budget, preserving pending events on pause."""
        if steps is not None:
            require_int("steps", steps, 0)
        start = self.cycle
        while not self.finished and (steps is None or self.cycle - start < steps):
            self.step()
        return self.cycle - start

    def peek(
        self, address: int, size: int, *, read_byte: bool = False, hart_id: int = 0
    ) -> int | bytes:
        """Inspect one Hart's cache/DMEM view; this is not a coherent global snapshot."""
        memory = self.caches[hart_id] if self.caches else self.bus
        return memory.peek(address, size, read_byte=read_byte)

    def dump(self) -> str:
        """Format completed events in completion order without clearing the history."""
        lines = []
        for hart_id, event in self.events:
            lines.append(
                f"[hart {hart_id}] start_cycle={event.start_cycle} "
                f"required_cycles={event.required_cycles} "
                f"completed_cycle={event.completed_cycle} | {event.message}"
            )
        return "\n".join(lines)

    def _record_event(self, hart_id: int, event: Event) -> None:
        limit = self.config.system.keeping_event
        if limit != 0:
            self.events.append((hart_id, event))
        if limit is not None:
            del self.events[: max(0, len(self.events) - limit)]

    def _create_harts_and_caches(
        self, protocol: CoherentProtocol | None
    ) -> tuple[list[Hart], list[Cache]]:
        """Create each Hart with its private cache, or connect it directly to Bus."""
        harts = []
        caches = []
        for hart_id in range(self.config.system.num_cores):
            config = HartConfig(
                hart_id=hart_id,
                entry_point=self.image.entry_point,
                stack_pointer=self.dmem.end_address - hart_id * self.config.dmem.stack_size,
                num_cores=self.config.system.num_cores,
            )
            memory_port = self.bus
            if self.config.system.use_cache:
                replacement_policy = (
                    RandomReplacementPolicy(self.config.system.seed + hart_id)
                    if self.config.cache.replacement == "RANDOM"
                    else None
                )
                if protocol is None:
                    cache = Cache(
                        self.config.cache,
                        self.bus,
                        hart_id=hart_id,
                        replacement_policy=replacement_policy,
                    )
                else:
                    cache = CoherentCache(
                        self.config.cache,
                        self.bus,
                        protocol=protocol,
                        hart_id=hart_id,
                        replacement_policy=replacement_policy,
                    )
                caches.append(cache)
                memory_port = cache
            harts.append(
                Hart(config, self.imem, memory_port, self.console, self.config.instruction)
            )
        return harts, caches

    def _process_current_cycle(self) -> None:
        """Run ready Harts until each has exited or is waiting for a future cycle."""
        self.console.current_cycle = self.cycle
        self._update_transactions()
        while True:
            active_harts = {transaction.hart_id for transaction in self.active_transactions}
            idle = [
                i for i, hart in enumerate(self.harts) if i not in active_harts and not hart.exited
            ]
            if not idle:
                return
            for hart_id in idle:
                transaction = Transication(hart_id, self.harts[hart_id].step())
                self._resume(transaction)
            self._update_transactions()

    def _update_transactions(self) -> None:
        """Complete ready events and resume their transactions in wait order."""
        index = 0
        while index < len(self.active_transactions):
            transaction = self.active_transactions[index]
            event = transaction.events[-1]
            if event.done(self.cycle):
                del self.active_transactions[index]
                self._record_event(transaction.hart_id, event)
                self._resume(transaction)
            else:
                index += 1

    def _resume(self, transaction: Transication) -> None:
        """Run until the instruction finishes or yields its next component event."""
        try:
            event = next(transaction)
        except StopIteration:
            pass
        else:
            event.start(self.cycle)
        if transaction.done():
            self.transactions[transaction.hart_id] = transaction
        else:
            self.active_transactions.append(transaction)

    def _check_cycle_limit(self) -> None:
        limit = self.config.system.max_cycles
        if limit is not None and self.cycle >= limit and not self.finished:
            waiting = ", ".join(
                f"Hart {hart.hart_id} PC={DISPLAY_CONFIG.format_address(hart.pc)}"
                for hart in self.harts
                if not hart.exited
            )
            raise TimeoutError(
                f"cycle {self.cycle} reached max_cycles={limit}; unfinished: {waiting}"
            )
