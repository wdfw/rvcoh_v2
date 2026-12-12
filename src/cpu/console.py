"""Per-Hart guest output buffering and completed output lines."""


class Console:
    """Print completed guest lines immediately and retain their raw bytes."""

    def __init__(self):
        self.cycle = 0
        self.pending: dict[int, bytes] = {}
        self.pending_cycles: dict[int, int] = {}
        self.lines: list[tuple[int, bytes]] = []
        self.records: list[tuple[int, int, bytes]] = []  # Hart, publish cycle, raw line

    def write(self, hart_id: int, data: bytes) -> None:
        """Publish complete lines while preserving partial writes."""
        parts = (self.pending.get(hart_id, b"") + data).split(b"\n")
        for line in parts[:-1]:
            self._publish(hart_id, line)
        self.pending[hart_id] = parts[-1]
        self.pending_cycles[hart_id] = self.cycle

    def flush(self, hart_id: int) -> None:
        """Publish any remaining partial line at exit."""
        tail = self.pending.pop(hart_id, b"")
        self.pending_cycles.pop(hart_id, None)
        if tail:
            self._publish(hart_id, tail)

    def reset(self, hart_id: int) -> None:
        """Clear one Hart's output without changing other Hart buffers."""
        self.pending.pop(hart_id, None)
        self.pending_cycles.pop(hart_id, None)
        self.lines = [(source, data) for source, data in self.lines if source != hart_id]
        self.records = [record for record in self.records if record[0] != hart_id]

    def drain_lines(self) -> list[tuple[int, bytes]]:
        """Return completed lines and clear the delivered output."""
        lines = self.lines
        self.lines = []
        return lines

    def _publish(self, hart_id: int, line: bytes) -> None:
        """Record and display one line, flushing the host output stream."""
        self.lines.append((hart_id, line))
        self.records.append((hart_id, self.cycle, line))
        print(f"[hart {hart_id}] {line.decode('utf-8', errors='replace')}", flush=True)
