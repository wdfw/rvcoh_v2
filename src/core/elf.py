"""ELF program metadata and segment payloads loaded before CPU execution."""

from dataclasses import dataclass


@dataclass(frozen=True)
class ELFSegment:
    """One loadable segment, addressed using the ELF virtual address."""

    address: int
    memory_size: int
    flags: int
    data: bytes

    @property
    def end_address(self) -> int:
        return self.address + self.memory_size


@dataclass(frozen=True)
class SourceRange:
    """One source line for the half-open instruction address range."""

    start_address: int
    end_address: int
    path: str
    line: int


@dataclass(frozen=True)
class ELFImage:
    """Program entry, initialized bytes, and optional defined symbols."""

    entry_point: int
    segments: tuple[ELFSegment, ...]
    symbols: dict[str, int]
    source_ranges: tuple[SourceRange, ...] = ()

    def source_at(self, pc: int) -> SourceRange | None:
        """Find the source line containing this PC, without bridging sequence gaps."""
        for source in self.source_ranges:
            if source.start_address <= pc < source.end_address:
                return source
        return None
