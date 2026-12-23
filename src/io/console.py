"""Independent guest input streams and per-Hart output buffering."""

from collections import deque
from dataclasses import dataclass

from src.core.event import Event, EventComponent, EventOperation


@dataclass
class TerminalLine:
    hart_id: int
    cycle: int
    data: bytes
    is_input: bool = False


class Console:
    """Print completed guest lines immediately and retain their raw bytes."""

    def __init__(self):
        self.current_cycle = 0  # Simulation cycle supplied by System.
        self.output_buffers: dict[int, bytes] = {}  # Unfinished stdout line per Hart.
        self.output_lines: list[tuple[int, bytes]] = []  # Completed raw stdout, without input echo.
        self.input_buffers: dict[int, deque[int]] = {}  # Unread input bytes per Hart.
        self.input_closed_harts: set[int] = set()  # EOF after buffered input is consumed.
        self.waiting_for_input: dict[int, bool] = {}  # Per-Hart read waiting for input.
        self.display_lines: list[TerminalLine] = []  # Display history, including prompts and input.
        self._open_display_lines: dict[int, TerminalLine] = {}  # Rows still accepting output.

    def queue_input(self, hart_id, data: bytes):
        """Queue raw input bytes without adding a newline or a display entry."""
        if hart_id in self.input_closed_harts:
            raise ValueError(f"stdin for Hart {hart_id} is closed")
        self.input_buffers.setdefault(hart_id, deque()).extend(data)
        if data:
            self.waiting_for_input[hart_id] = False

    def close_input(self, hart_id):
        """Buffered bytes are consumed before reporting EOF."""
        self.input_closed_harts.add(hart_id)
        self.waiting_for_input[hart_id] = False

    def submit_input_line(self, hart_id, text: str):
        """Submit a line and echo it without adding input to the guest's stdout."""
        data = text.encode("utf-8")
        self.queue_input(hart_id, data + b"\n")
        self._open_display_lines.clear()
        self.display_lines.append(TerminalLine(hart_id, self.current_cycle, data, is_input=True))

    def _append_display_output(self, hart_id, data):
        parts = data.split(b"\n")
        for index, part in enumerate(parts):
            if not part and index == len(parts) - 1:
                continue
            row = self._open_display_lines.get(hart_id)
            if row is None:
                row = TerminalLine(hart_id, self.current_cycle, b"")
                self.display_lines.append(row)
                self._open_display_lines[hart_id] = row
            row.data += part
            row.cycle = self.current_cycle
            if index < len(parts) - 1:
                self._open_display_lines.pop(hart_id, None)

    def read_input(self, hart_id, size):
        """Wait in one-cycle events, then consume up to size input bytes."""
        if size < 0:
            raise ValueError("stdin size must not be negative")
        if size == 0:
            return b""
        self.waiting_for_input[hart_id] = (
            not self.input_buffers.get(hart_id) and hart_id not in self.input_closed_harts
        )
        try:
            while self.waiting_for_input[hart_id]:
                yield Event(
                    1,
                    f"Hart {hart_id} waiting for stdin",
                    component=EventComponent.CONSOLE,
                    operation=EventOperation.WAIT,
                )
            queue = self.input_buffers.setdefault(hart_id, deque())
            return bytes(queue.popleft() for _ in range(min(size, len(queue))))
        finally:
            self.waiting_for_input[hart_id] = False

    def write_output(self, hart_id: int, data: bytes) -> None:
        """Publish complete lines while preserving partial writes."""
        self._append_display_output(hart_id, data)
        parts = (self.output_buffers.get(hart_id, b"") + data).split(b"\n")
        for line in parts[:-1]:
            self._emit_output_line(hart_id, line)
        self.output_buffers[hart_id] = parts[-1]

    def flush_output(self, hart_id: int) -> None:
        """Publish any remaining partial line at exit."""
        tail = self.output_buffers.pop(hart_id, b"")
        self._open_display_lines.pop(hart_id, None)
        if tail:
            self._emit_output_line(hart_id, tail)

    def reset_hart(self, hart_id: int) -> None:
        """Clear one Hart's input, output and display history; leave other Harts intact."""
        self.output_buffers.pop(hart_id, None)
        self.output_lines = [
            (source, data) for source, data in self.output_lines if source != hart_id
        ]
        self.display_lines = [row for row in self.display_lines if row.hart_id != hart_id]
        self._open_display_lines.pop(hart_id, None)
        self.input_buffers.pop(hart_id, None)
        self.input_closed_harts.discard(hart_id)
        self.waiting_for_input.pop(hart_id, None)

    def take_output_lines(self) -> list[tuple[int, bytes]]:
        """Return completed lines and clear the delivered output."""
        lines = self.output_lines
        self.output_lines = []
        return lines

    def _emit_output_line(self, hart_id: int, line: bytes) -> None:
        """Record and display one line, flushing the host output stream."""
        self.output_lines.append((hart_id, line))
        print(f"[hart {hart_id}] {line.decode('utf-8', errors='replace')}", flush=True)
