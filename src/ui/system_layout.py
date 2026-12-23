"""Read-only topology and uncontended data-path timing from a Config snapshot."""

from dataclasses import dataclass

from src.config import Config


@dataclass(frozen=True)
class DataFlow:
    name: str
    path: str
    stages: tuple[tuple[str, int], ...]
    note: str = ""
    additive: bool = False

    @property
    def cycles(self):
        return sum(cycles for _, cycles in self.stages)


def data_flows(config: Config) -> tuple[DataFlow, ...]:
    """Model one aligned access; CPU execute latency is separate from these totals."""
    config.validate()
    cached = config.system.use_cache
    coherent = cached and config.system.protocol != "NONE"
    peers = config.system.num_cores - 1
    lookup = (("lookup", config.cache.lookup_latency),) if cached else ()
    request = (("request", config.bus.request_latency),)
    response = (("response", config.bus.response_latency),)
    read = (("DMEM read", config.dmem.read_latency),)
    write = (("DMEM write", config.dmem.write_latency),)
    snoop = (("snoop", config.cache.snoop_latency if peers else 0),) if coherent else ()
    flows = [
        DataFlow(
            "Instruction fetch",
            "IMEM -> Hart",
            (("fetch", 0),),
            "Immediate IMEM peek; no instruction cache or fetch delay.",
        )
    ]
    if cached:
        flows.extend(
            (
                DataFlow(
                    "Read hit / writable write hit",
                    "Hart <-> private L1",
                    lookup,
                    "Write hit already has permission (M, or E in MESI/MOESI)."
                    if coherent
                    else "Write-back cache: a store hit does not immediately write DMEM.",
                ),
                DataFlow(
                    "Miss from DMEM",
                    "Hart -> L1 -> Bus -> DMEM -> L1 -> Hart",
                    lookup + request + snoop + read + response,
                    "Read or write-allocate miss; no dirty victim and no dirty supplier.",
                ),
                DataFlow(
                    "Dirty victim write-back",
                    "L1 -> Bus -> DMEM -> acknowledgement",
                    request + write + response,
                    "Add before the miss/fill path when its victim is dirty.",
                    additive=True,
                ),
            )
        )
        if coherent:
            flows.append(
                DataFlow(
                    "Write permission upgrade",
                    "L1 -> Bus -> peer invalidation -> L1",
                    lookup + request + snoop + response,
                    "Shared -> Modified (also Owned -> Modified in MOESI); no data refill.",
                )
            )
            if peers:
                read_writeback = write if config.system.protocol in ("MSI", "MESI") else ()
                flows.extend(
                    (
                        DataFlow(
                            "Cache-to-cache read",
                            "Dirty peer L1 -> Bus -> requester L1",
                            lookup + request + snoop + read_writeback + response,
                            "MSI/MESI: dirty supplier also writes DMEM before responding."
                            if read_writeback
                            else "MOESI: dirty owner supplies data without writing DMEM.",
                        ),
                        DataFlow(
                            "Cache-to-cache write miss",
                            "Dirty peer L1 -> Bus -> requester L1",
                            lookup + request + snoop + response,
                            "BusRdX transfers dirty data and invalidates peers; "
                            "no DMEM read/write.",
                        ),
                    )
                )
    else:
        flows.extend(
            (
                DataFlow(
                    "Direct read / LR", "Hart -> Bus -> DMEM -> Hart", request + read + response
                ),
                DataFlow(
                    "Direct write / SC",
                    "Hart -> Bus -> DMEM -> acknowledgement",
                    request + write + response,
                ),
            )
        )
    atomic_snoop = (("snoop all", config.cache.snoop_latency),) if coherent else ()
    flows.append(
        DataFlow(
            "Atomic read-modify-write",
            "Hart -> Bus -> DMEM -> Hart",
            lookup + request + atomic_snoop + read + write + response,
            "One aligned word, clean cached copies; dirty copies add write-back before the AMO."
            if cached
            else "AMO pays both DMEM read and write latency.",
        )
    )
    return tuple(flows)


def mode_name(config: Config) -> str:
    if not config.system.use_cache:
        return "No cache"
    return "Cache / no coherence" if config.system.protocol == "NONE" else config.system.protocol
