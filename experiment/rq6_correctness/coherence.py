"""Execute multi-Hart fixtures without retaining an unbounded event history."""

import io
import json
from contextlib import redirect_stdout
from dataclasses import dataclass, field, replace

from src.memory.loader import ELFLoader
from src.system import System

MODES = {"cache": "NONE", "msi": "MSI", "mesi": "MESI", "moesi": "MOESI"}


@dataclass
class Observation:
    output: bytes
    cycles: int
    trace: list[dict]
    stdout_harts: set[int]
    atomic_ops: set[str] = field(default_factory=set)


def line_state(cache, address):
    """Inspect lines directly without changing lookup/miss metadata."""
    tag, index, _ = cache.decode_address(address)
    for line in cache.sets[index]:
        if line.valid and line.tag == tag:
            if hasattr(line, "coherence_state"):
                return line.coherence_state.value
            return "D" if line.dirty else "C"
    return "I"


def snapshot(system, address, private_address):
    return {
        "states": [line_state(cache, address) for cache in system.caches],
        "private_states": [line_state(cache, private_address) for cache in system.caches],
        "memory": system.dmem.peek(address, 4),
    }


def simulate(case, config, mode, console_type):
    settings = replace(config.system, protocol=MODES[mode], use_cache=True, keeping_event=0)
    system = System(replace(config, system=settings), ELFLoader(case / "bin/main_risc.elf"))
    address = system.image.symbols["shared"]
    if case.name == "16_false_sharing" and address // 16 != (address + 4) // 16:
        raise ValueError("shared.data[0:2] must occupy the same 16 Byte cache line")
    output, log = io.BytesIO(), io.StringIO()
    system.console = console_type(output)
    for hart in system.harts:
        hart.console = system.console
    trace, previous = [], None
    finished_address = system.image.symbols.get(
        "results_ready", address + 1024 + 16 + settings.num_cores * 8
    )
    private_address = system.image.symbols.get("private_data", address + 64)
    atomic_ops = set()
    with redirect_stdout(log):
        while not system.finished:
            system.step()
            for hart in system.harts:
                instruction = hart.current_instruction
                if instruction and (
                    instruction.op.startswith("AMO") or instruction.op in ("LR.W", "SC.W")
                ):
                    atomic_ops.add(instruction.op)
            if system.dmem.peek(finished_address, 4) < settings.num_cores:
                current = snapshot(system, address, private_address)
                if current != previous:
                    trace.append({"cycle": system.cycle, **current})
                    previous = current
    if system.failed:
        raise RuntimeError(f"{mode}: nonzero Hart exit code")
    writers = {hart for hart, _ in system.console.output_lines}
    return Observation(output.getvalue(), system.cycle, trace, writers, atomic_ops), log.getvalue()


def collect_modes(case, config, console_type):
    results = {}
    for mode in MODES:
        observation, log = simulate(case, config, mode, console_type)
        results[mode] = observation
        (case / f"output/{mode}.txt").write_bytes(observation.output)
        (case / f"build/{mode}.run.log").write_text(
            f"{log}\ncycles={observation.cycles}\nexit_codes=all zero\n"
            f"atomic_ops={','.join(sorted(observation.atomic_ops))}\n",
            encoding="utf-8",
        )
        (case / f"build/{mode}.trace.json").write_text(
            json.dumps(observation.trace, indent=2) + "\n", encoding="utf-8"
        )
        print(f"  {mode}: {observation.cycles} cycles")
    return results
