"""Common coherence interface and MSI/MESI/MOESI state-transition rules."""

from abc import ABC, abstractmethod

from src.core.cache import BusTransaction, CacheState


class CoherentProtocol(ABC):
    """Define CPU requests, peer snoop responses and completed-fill states."""

    @abstractmethod
    def cpu_transaction(self, state: CacheState, operation: str) -> BusTransaction | None:
        pass

    @abstractmethod
    def snoop(self, state: CacheState, transaction: BusTransaction) -> tuple[CacheState, bool]:
        """Return the peer's new state and whether DMEM needs a write-back."""
        pass

    @abstractmethod
    def fill_state(self, transaction: BusTransaction, shared: bool = False) -> CacheState:
        pass


class MSICoherentProtocol(CoherentProtocol):
    """Modified, Shared and Invalid coherence transitions."""

    def cpu_transaction(self, state: CacheState, operation: str) -> BusTransaction | None:
        if state is CacheState.INVALID:
            return BusTransaction.READ if operation == "read" else BusTransaction.READ_EXCLUSIVE
        if state is CacheState.SHARED and operation == "write":
            return BusTransaction.UPGRADE
        return None

    def snoop(self, state: CacheState, transaction: BusTransaction) -> tuple[CacheState, bool]:
        if state is CacheState.INVALID:
            return CacheState.INVALID, False
        if transaction is BusTransaction.READ:
            return CacheState.SHARED, state is CacheState.MODIFIED
        if transaction is BusTransaction.UPGRADE and state is CacheState.MODIFIED:
            raise RuntimeError("MSI: BusUpgr cannot coexist with a Modified peer")
        return CacheState.INVALID, False

    def fill_state(self, transaction: BusTransaction, shared: bool = False) -> CacheState:
        return CacheState.SHARED if transaction is BusTransaction.READ else CacheState.MODIFIED


class MESICoherentProtocol(MSICoherentProtocol):
    """Add exclusive clean fills and silent exclusive-to-modified writes."""

    def snoop(self, state: CacheState, transaction: BusTransaction) -> tuple[CacheState, bool]:
        if state is CacheState.EXCLUSIVE:
            if transaction is BusTransaction.UPGRADE:
                raise RuntimeError("MESI: BusUpgr cannot coexist with an Exclusive peer")
            return (
                CacheState.SHARED if transaction is BusTransaction.READ else CacheState.INVALID,
                False,
            )
        return super().snoop(state, transaction)

    def fill_state(self, transaction: BusTransaction, shared: bool = False) -> CacheState:
        if transaction is BusTransaction.READ:
            return CacheState.SHARED if shared else CacheState.EXCLUSIVE
        return CacheState.MODIFIED


class MOESICoherentProtocol(MESICoherentProtocol):
    """Keep a dirty owner when sharing data, without an immediate memory write-back."""

    def cpu_transaction(self, state: CacheState, operation: str) -> BusTransaction | None:
        if state is CacheState.OWNED:
            return BusTransaction.UPGRADE if operation == "write" else None
        return super().cpu_transaction(state, operation)

    def snoop(self, state: CacheState, transaction: BusTransaction) -> tuple[CacheState, bool]:
        if transaction is BusTransaction.READ and state in (CacheState.MODIFIED, CacheState.OWNED):
            return CacheState.OWNED, False
        if state is CacheState.OWNED:
            return CacheState.INVALID, False
        return super().snoop(state, transaction)
