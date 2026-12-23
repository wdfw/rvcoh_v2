"""Measure Windows process memory and throughput during a continuous ELF run."""

import argparse
import ctypes
import json
import os
from dataclasses import replace
from pathlib import Path
from time import perf_counter, process_time

from src.config import load_config
from src.memory.loader import ELFLoader
from src.system import System


class MemoryCounters(ctypes.Structure):
    _fields_ = [("cb", ctypes.c_ulong), ("faults", ctypes.c_ulong)] + [
        (name, ctypes.c_size_t)
        for name in (
            "peak_working_set",
            "working_set",
            "peak_paged",
            "paged",
            "peak_nonpaged",
            "nonpaged",
            "pagefile",
            "peak_pagefile",
            "private",
        )
    ]


def process_memory():
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    psapi = ctypes.WinDLL("psapi", use_last_error=True)
    kernel.GetCurrentProcess.restype = ctypes.c_void_p
    psapi.GetProcessMemoryInfo.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(MemoryCounters),
        ctypes.c_ulong,
    ]
    counters = MemoryCounters()
    counters.cb = ctypes.sizeof(counters)
    if not psapi.GetProcessMemoryInfo(
        kernel.GetCurrentProcess(), ctypes.byref(counters), counters.cb
    ):
        raise ctypes.WinError(ctypes.get_last_error())
    return {
        key + "_mib": round(getattr(counters, key) / 2**20, 3)
        for key in ("working_set", "private", "peak_working_set")
    }


def setup(args):
    config = load_config(args.config)
    config = replace(config, system=replace(config.system, keeping_event=0, max_cycles=None))
    system = System(config, ELFLoader(args.elf))
    if args.mode == "core":
        return system, None, None, None
    os.environ["SDL_VIDEODRIVER"] = "dummy"
    import pygame

    from src.ui.app import App
    from src.ui.theme import Fonts

    pygame.display.init()
    pygame.font.init()
    surface = pygame.display.set_mode((1280, 720))
    app = App(system, source_root=args.source_root)
    return system, app, surface, Fonts()


def sample(system, app, elapsed, previous, frames, maxima):
    now, cpu = perf_counter(), process_time()
    old_time, old_cycle, old_cpu = previous
    tasks = system.active_transactions + [task for task in system.transactions if task is not None]
    address = system.image.symbols["shared"]
    values = {
        "elapsed_s": round(elapsed, 2),
        "cycle": system.cycle,
        "cycles_per_s": round((system.cycle - old_cycle) / (now - old_time), 1),
        "cpu_core_pct": round(100 * (cpu - old_cpu) / (now - old_time), 1),
        "frames": frames,
        "raw_events": len(system.events),
        "completed_slots": len(system.transactions),
        "active_tasks": len(system.active_transactions),
        "retained_task_events": sum(len(task.events) for task in tasks),
        "max_task_events": maxima[0],
        "max_retained_events": maxima[1],
        "stdout_lines": len(system.console.output_lines),
        "stdout_pending_bytes": sum(map(len, system.console.output_buffers.values())),
        "source_files": len(app.sources.files) if app else 0,
        "shared_count": system.peek(address + 4, 4),
        "finished": system.finished,
    }
    values.update(process_memory())
    print(json.dumps(values), flush=True)
    return now, system.cycle, cpu


def run(args):
    system, app, surface, fonts = setup(args)
    step = app.step if app else system.step
    start = perf_counter()
    previous = (start, 0, process_time())
    next_sample, next_frame, frames = start, start, 0
    maxima = [0, 0]
    while perf_counter() - start < args.seconds and not system.finished:
        for _ in range(256 if app is None else 32):
            step()
            if app and app.message:
                raise RuntimeError(app.message)
            if system.finished:
                break
        tasks = system.active_transactions + [t for t in system.transactions if t is not None]
        maxima[0] = max(maxima[0], max((len(t.events) for t in tasks), default=0))
        maxima[1] = max(maxima[1], sum(len(t.events) for t in tasks))
        now = perf_counter()
        if app and now >= next_frame:
            app.draw(surface, fonts)
            frames += 1
            next_frame = now + 1 / 30
        if now >= next_sample:
            previous = sample(system, app, now - start, previous, frames, maxima)
            next_sample = now + args.interval
    sample(system, app, perf_counter() - start, previous, frames, maxima)
    if app:
        import pygame

        pygame.quit()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--elf", type=Path, required=True)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--source-root", type=Path, required=True)
    parser.add_argument("--mode", choices=("core", "ui"), required=True)
    parser.add_argument("--seconds", type=float, default=300)
    parser.add_argument("--interval", type=float, default=30)
    args = parser.parse_args()
    if os.name != "nt" or args.seconds <= 0 or args.interval <= 0:
        parser.error("Windows and positive duration/interval are required")
    run(args)


if __name__ == "__main__":
    main()
