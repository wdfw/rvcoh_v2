#!/usr/bin/env python3
"""Build and validate native/RISC-V correctness cases, capturing stdout in WSL."""

import argparse
import subprocess
import sys
from contextlib import redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from experiment.rq6_correctness import mixed_expected as expected  # noqa: E402
from experiment.rq6_correctness.coherence import collect_modes  # noqa: E402
from src.config import load_config  # noqa: E402
from src.io.console import Console  # noqa: E402
from src.memory.loader import ELFLoader  # noqa: E402
from src.system import System  # noqa: E402

TIMEOUT = 120


class OutputConsole(Console):
    """Capture exact guest bytes, including unterminated lines, without prefixes."""

    def __init__(self, stream):
        super().__init__()
        self.stream = stream

    def write_output(self, hart_id: int, data: bytes) -> None:
        self.stream.write(data)
        super().write_output(hart_id, data)


def command(args, log):
    print(subprocess.list2cmdline([str(arg) for arg in args]), file=log, flush=True)
    subprocess.run(args, stdout=log, stderr=subprocess.STDOUT, check=True, timeout=TIMEOUT)


def build_native(case, cc, log, *, threaded=False):
    source, build, binary = case / "main.c", case / "build", case / "bin/main"
    flags = [cc, "-std=c11", "-O0", "-g", "-Wall", "-Wextra"]
    if threaded:
        flags.append("-pthread")
    command([*flags, "-S", source, "-o", build / "main.s"], log)
    command([*flags, "-c", source, "-o", build / "main.o"], log)
    command([*flags, build / "main.o", f"-Wl,-Map={build / 'main.map'}", "-o", binary], log)


def build_risc(case, config, args, log):
    command(
        [
            sys.executable,
            "-B",
            ROOT / "src/compiler/compile.py",
            case / "main_risc.c",
            case / "build",
            args.riscv_cc,
            args.objdump,
            args.picolibc / "include",
            args.picolibc / "lib/rv32im/ilp32/libc.a",
            "--imem-base",
            hex(config.imem.base_address),
            "--dmem-base",
            hex(config.dmem.base_address),
        ],
        log,
    )
    (case / "build/main_risc.elf").replace(case / "bin/main_risc.elf")


def run_risc(case, config):
    system = System(config, ELFLoader(case / "bin/main_risc.elf"))
    with (case / "output/main_risc.txt").open("wb") as output:
        system.console = OutputConsole(output)
        for hart in system.harts:
            hart.console = system.console
        with (case / "build/main_risc.run.log").open("w", encoding="utf-8") as log:
            with redirect_stdout(log):
                system.run()
            print(f"cycles={system.cycle}", file=log)
            print(f"exit_codes={[hart.exit_code for hart in system.harts]}", file=log)
    if not system.finished or system.failed:
        raise RuntimeError("RISC-V program did not exit successfully")
    return system.cycle


def run_case(args):
    case = args.case.resolve()
    for name in ("main.c", "main_risc.c", "config.yaml"):
        if not (case / name).is_file():
            raise ValueError(f"missing experiment input: {case / name}")
    config = load_config(case / "config.yaml")
    if config.system.max_cycles is None:
        raise ValueError("experiment config must define a finite max_cycles")
    for folder in ("build", "bin", "output"):
        (case / folder).mkdir(exist_ok=True)
    if case.name in COHERENCE_CASES:
        run_coherence_case(case, config, args)
        return
    with (case / "build/compile.log").open("w", encoding="utf-8") as log:
        build_native(case, args.cc, log)
        build_risc(case, config, args, log)
    with (case / "output/main.txt").open("wb") as output:
        with (case / "build/main.stderr.log").open("wb") as error:
            subprocess.run(
                [case / "bin/main"],
                cwd=case,
                stdout=output,
                stderr=error,
                check=True,
                timeout=TIMEOUT,
            )
    cycles = run_risc(case, config)
    if (case / "output/main.txt").read_bytes() != (case / "output/main_risc.txt").read_bytes():
        raise RuntimeError("native and RISC-V stdout differ; inspect output/*.txt")
    print(f"PASS {case.name}: stdout matches; {config.system.num_cores} Hart; {cycles} cycles")


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def expect_rows(results, cached, coherent):
    """Check exact, ordered stdout and the single publishing Hart."""
    for mode, result in results.items():
        rows = cached if mode == "cache" else coherent
        expected = "".join(
            f"h{hart}: {' '.join(str(value) for value in row)}\n" for hart, row in enumerate(rows)
        ).encode()
        require(result.output == expected, f"{mode}: expected {expected!r}, got {result.output!r}")
        require(result.stdout_harts == {0}, f"{mode}: only Hart 0 may print")


def seen(result, states, *, memory=None, field="states"):
    return any(
        point[field] == list(states) and (memory is None or point["memory"] == memory)
        for point in result.trace
    )


def expect_states(results, states, *, moesi=None):
    for mode in ("msi", "mesi", "moesi"):
        expected = moesi if mode == "moesi" and moesi is not None else states
        require(seen(results[mode], expected), f"{mode}: missing cache states {expected}")


def check_11(results):
    expect_rows(results, [(7, 7)] * 2, [(7, 7)] * 2)
    expect_states(results, "SS")
    for mode in ("mesi", "moesi"):
        require(seen(results[mode], "EI"), f"{mode}: first reader must acquire Exclusive")


def check_12(results):
    expect_rows(results, [(7, 19), (31, 41)], [(7, 19), (31, 41)])
    expect_states(results, "MI")
    for mode in ("msi", "mesi", "moesi"):
        require(seen(results[mode], "IM", field="private_states"), f"{mode}: private owner")
    for mode in ("mesi", "moesi"):
        require(seen(results[mode], "EI"), f"{mode}: expected Exclusive before private write")


def check_13(results):
    expect_rows(results, [(7, 23), (7, 7)], [(7, 23), (7, 23)])
    expect_states(results, "SS")
    expect_states(results, "MI")


def check_14(results):
    expect_rows(results, [(42, 42), (7, 7)], [(42, 42)] * 2)
    for mode in ("msi", "mesi"):
        require(seen(results[mode], "SS", memory=42), f"{mode}: dirty sharing must write back")
    require(seen(results["moesi"], "OS", memory=7), "MOESI: owner must retain dirty data")


def check_15(results):
    expect_rows(results, [(10, 10), (7, 20)], [(10, 20), (10, 20)])
    expect_states(results, "MI")
    expect_states(results, "IM")


def check_16(results):
    expect_rows(results, [(30, 11), (7, 40)], [(30, 40)] * 2)
    expect_states(results, "MI")
    expect_states(results, "IM")


def check_17(results):
    expect_rows(results, [(7, 99), (7, 7), (7, 7), (7, 7)], [(7, 99)] * 4)
    expect_states(results, "SSSS")
    expect_states(results, "MIII")


def check_18(results):
    expect_rows(results, [(55, 55)] * 2, [(55, 55)] * 2)
    for mode, result in results.items():
        require(seen(result, "II", memory=55), f"{mode}: dirty victim must reach DMEM")


def check_19(results):
    expect_rows(results, [(61, 62), (7, 7), (7, 7)], [(61, 62)] * 3)
    expect_states(results, "SSS", moesi="OSS")
    expect_states(results, "MII")


def check_20(results):
    expect_rows(results, [(3, 4)] * 4, [(12, 13), (13, 14), (14, 15), (15, 16)])
    for owner in range(4):
        states = ["I"] * 4
        states[owner] = "M"
        expect_states(results, states)


def expect_mixed(results, harts, operations):
    expect_states(results, "S" * harts)
    for mode, result in results.items():
        require(set(operations) <= result.atomic_ops, f"{mode}: missing atomic operations")
        require(result.stdout_harts == {0}, f"{mode}: only Hart 0 may print")


def check_21(results):
    expect_rows(results, expected.histogram_rows(False), expected.histogram_rows(True))
    expect_mixed(results, 3, ["AMOADD.W", "AMOOR.W"])


def check_22(results):
    expect_rows(results, expected.ticket_rows(False), expected.ticket_rows(True))
    expect_mixed(results, 4, ["AMOADD.W", "AMOSWAP.W"])


def check_23(results):
    expect_mixed(results, 3, ["LR.W", "SC.W", "AMOOR.W", "AMOADD.W"])
    values = [(job + 1) ** 2 + 3 for job in range(16)]
    for mode, result in results.items():
        lines, masks = result.output.decode().splitlines(), []
        require(len(lines) == 3, f"{mode}: expected three ordered rows")
        for h, line in enumerate(lines):
            require(line.startswith(f"h{h}: "), f"{mode}: expected Hart order")
            row = [int(value) for value in line.split(": ")[1].split()]
            require(len(row) == 8, f"{mode}: expected eight result columns")
            mask = row[5]
            require(0 <= mask <= 65535, f"{mode}: expected valid job mask")
            visible = sum(value for job, value in enumerate(values) if mask & (1 << job))
            wanted = [2080 * (h + 1), sum(values), 16, 16, visible, mask, 65535, 0]
            require(row == wanted, f"{mode}: expected {wanted}, got {row}")
            if mode != "cache":
                require(mask == 65535, f"{mode}: expected every job visible")
            masks.append(mask)
        if mode == "cache":
            require(masks[0] | masks[1] | masks[2] == 65535, "cache: expected all jobs claimed")
            require(
                not any(masks[a] & masks[b] for a, b in ((0, 1), (0, 2), (1, 2))),
                "cache: expected disjoint private job ownership",
            )


def check_24(results):
    expect_rows(results, expected.graph_rows(False), expected.graph_rows(True))
    expect_mixed(results, 4, ["AMOOR.W", "AMOAND.W", "AMOXOR.W", "AMOSWAP.W"])


def check_25(results):
    expect_rows(results, expected.producer_rows(False), expected.producer_rows(True))
    expect_mixed(results, 3, ["AMOADD.W", "AMOSWAP.W"])


def check_26(results):
    expect_rows(results, expected.matrix_rows(False), expected.matrix_rows(True))
    expect_mixed(results, 4, ["LR.W", "SC.W", "AMOOR.W", "AMOADD.W"])


def check_27(results):
    expect_rows(results, expected.extrema_rows(False), expected.extrema_rows(True))
    expect_mixed(results, 3, ["LR.W", "SC.W", "AMOXOR.W", "AMOADD.W"])


def check_28(results):
    expect_rows(results, expected.stencil_rows(False), expected.stencil_rows(True))
    expect_mixed(results, 4, ["AMOADD.W", "AMOSWAP.W"])


def check_29(results):
    expect_rows(results, expected.bank_rows(False), expected.bank_rows(True))
    expect_mixed(results, 3, ["LR.W", "SC.W", "AMOADD.W", "AMOSWAP.W"])


def check_30(results):
    expect_rows(results, expected.merge_rows(False), expected.merge_rows(True))
    expect_mixed(results, 4, ["AMOOR.W", "AMOAND.W", "AMOADD.W"])


COHERENCE_CASES = {
    "11_read_shared": check_11,
    "12_private_write": check_12,
    "13_write_invalidate": check_13,
    "14_dirty_share": check_14,
    "15_ownership_handoff": check_15,
    "16_false_sharing": check_16,
    "17_invalidate_fanout": check_17,
    "18_dirty_eviction": check_18,
    "19_owner_upgrade": check_19,
    "20_token_ring": check_20,
    "21_parallel_histogram": check_21,
    "22_ticket_lock": check_22,
    "23_cas_work_queue": check_23,
    "24_graph_bitset": check_24,
    "25_producer_consumer": check_25,
    "26_tiled_matmul": check_26,
    "27_signed_unsigned_reduce": check_27,
    "28_double_buffer_stencil": check_28,
    "29_cas_bank_transfer": check_29,
    "30_parallel_merge_sort": check_30,
}


def run_coherence_case(case, config, args):
    require(config.system.num_cores >= 2, "coherence cases require at least two Harts")
    with (case / "build/compile.log").open("w", encoding="utf-8") as log:
        build_native(case, args.cc, log, threaded=True)
        build_risc(case, config, args, log)
    reference = case / "output/main.txt"
    with reference.open("wb") as output, (case / "build/main.stderr.log").open("wb") as error:
        subprocess.run(
            [case / "bin/main"],
            cwd=case,
            stdout=output,
            stderr=error,
            check=True,
            timeout=TIMEOUT,
        )
    results = collect_modes(case, config, OutputConsole)
    COHERENCE_CASES[case.name](results)
    require(reference.read_bytes() == results["msi"].output, "native reference differs from MSI")
    print(f"PASS {case.name}: four cache modes; ordered shared results; state checks passed")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", type=Path, help="folder containing both C files and config.yaml")
    parser.add_argument("--cc", default="gcc", help="native WSL/Linux GCC")
    parser.add_argument("--riscv-cc", default="riscv64-unknown-elf-gcc")
    parser.add_argument("--objdump", default="riscv64-unknown-elf-objdump")
    parser.add_argument(
        "--picolibc",
        type=Path,
        default=ROOT / ".toolchains/picolibc/usr/lib/picolibc/riscv64-unknown-elf",
    )
    try:
        run_case(parser.parse_args())
    except (OSError, ValueError, TypeError, RuntimeError, subprocess.SubprocessError) as error:
        parser.exit(1, f"error: {error}\nSee the case's build/ logs.\n")


if __name__ == "__main__":
    main()
