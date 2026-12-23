"""ELF program metadata and segment payloads loaded before CPU execution."""

from bisect import bisect_right
from dataclasses import dataclass
from functools import cached_property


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

    @cached_property
    def _source_index(self):
        ordered = sorted(enumerate(self.source_ranges), key=lambda pair: pair[1].start_address)
        starts, ends = [], []
        latest_end = -1
        for _, source in ordered:
            starts.append(source.start_address)
            latest_end = max(latest_end, source.end_address)
            ends.append(latest_end)
        return starts, ends, ordered

    def source_at(self, pc: int) -> SourceRange | None:
        """Find the source line containing this PC, without bridging sequence gaps."""
        starts, ends, ordered = self._source_index
        first, last = bisect_right(ends, pc), bisect_right(starts, pc)
        matches = (pair for pair in ordered[first:last] if pc < pair[1].end_address)
        # Preserve original first-match semantics for overlapping DWARF sequences.
        match = min(matches, key=lambda pair: pair[0], default=None)
        return match[1] if match is not None else None
