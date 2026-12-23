"""Exact stdout capture and ten progressively harder one-Hart dataset cases."""

import subprocess
import sys
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace

import pytest

from experiment.rq6_correctness.run import OutputConsole, run_case
from src.config import load_config
from src.memory.loader import ELFLoader
from src.system import System

CASE = Path(__file__).resolve().parents[1] / "experiment/rq6_correctness/01_hello_world"
EXPECTED = {
    "01_hello_world": b"Hello, world!\n",
    "02_arithmetic": (
        b"add=-23 sub=-35 mul=-174 div=-4 rem=-5\nand=5 or=63 xor=58 left=212 right=26\n"
    ),
    "03_branch_loop": b"sum=210 even=10 odd=10 multiples3=63\n",
    "04_array_stats": b"sum=26 min=-8 max=12\nprefix=7 4 16 16 21 13 17 26\n",
    "05_string_ops": (
        b"text=cache simulator\nlength=15 equal=1 count_a=2\nreverse=rotalumis ehcac\n"
    ),
    "06_bubble_sort": b"sorted=-12 -4 0 1 3 7 7 9\n",
    "07_matrix_multiply": b"30 24 18\n84 69 54\n138 114 90\nchecksum=621\n",
    "08_recursive_fibonacci": b"fib(10)=55 calls=177\n",
    "09_shortest_path": b"distance=0 7 9 20 20 11\n",
    "10_sudoku": (
        b"Sudoku solved\n"
        b"5 3 4 6 7 8 9 1 2\n"
        b"6 7 2 1 9 5 3 4 8\n"
        b"1 9 8 3 4 2 5 6 7\n"
        b"8 5 9 7 6 1 4 2 3\n"
        b"4 2 6 8 5 3 7 9 1\n"
        b"7 1 3 9 2 4 8 5 6\n"
        b"9 6 1 5 3 7 2 8 4\n"
        b"2 8 7 4 1 9 6 3 5\n"
        b"3 4 5 2 8 6 1 7 9\n"
        b"calls=4209 backtracks=4157\n"
    ),
}


@pytest.mark.parametrize("arguments,code", [(["--help"], 0), (["missing_case"], 1)])
def test_direct_script_from_dataset_directory(arguments, code):
    result = subprocess.run(
        [sys.executable, "-B", "run.py", *arguments],
        cwd=CASE.parent,
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert result.returncode == code
    assert "ModuleNotFoundError" not in result.stderr
    if code:
        assert "missing experiment input" in result.stderr
    else:
        assert "usage:" in result.stdout


@pytest.mark.parametrize("data", [b"Hello, world!\n", b"tail", b"\n\n", b"\xff\x00"])
def test_capture_preserves_exact_bytes(data, capsys):
    stream = BytesIO()
    console = OutputConsole(stream)
    for byte in data:
        console.write_output(0, bytes([byte]))
    console.flush_output(0)
    assert stream.getvalue() == data


def test_missing_input_does_not_create_outputs(tmp_path):
    with pytest.raises(ValueError, match="missing experiment input"):
        run_case(SimpleNamespace(case=tmp_path))
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("name,expected", EXPECTED.items())
def test_dataset_executes_one_hart_and_matches_expected_output(name, expected, capsys):
    case = CASE.parent / name
    config = load_config(case / "config.yaml")
    assert config.system.num_cores == 1
    system = System(config, ELFLoader(case / "bin/main_risc.elf"))
    output = BytesIO()
    system.console = OutputConsole(output)
    system.harts[0].console = system.console
    system.run()
    assert system.finished and not system.failed
    assert system.harts[0].exit_code == 0
    assert output.getvalue() == expected
    for filename in ("main.txt", "main_risc.txt"):
        assert (case / "output" / filename).read_bytes() == expected
    assert (case / "bin/main").is_file()
    assert (case / "build/main_risc.disasm").is_file()
    assert (case / "build/main.s").is_file()
    assert not system.events


@pytest.mark.parametrize("name", list(EXPECTED)[1:])
def test_native_and_risc_sources_only_differ_in_entry_signature(name):
    case = CASE.parent / name
    native = (case / "main.c").read_text(encoding="utf-8")
    risc = (case / "main_risc.c").read_text(encoding="utf-8")
    normalized = risc.replace(
        "int main(int hartid, int num_cores)\n{\n    (void)hartid;\n    (void)num_cores;",
        "int main(void)\n{",
    )
    assert native == normalized


def test_sudoku_output_obeys_constraints_and_preserves_clues():
    lines = (CASE.parent / "10_sudoku/output/main_risc.txt").read_text().splitlines()
    rows = [[int(value) for value in line.split()] for line in lines[1:10]]
    digits = set(range(1, 10))
    assert len(rows) == 9 and all(len(row) == 9 for row in rows)
    assert all(set(row) == digits for row in rows)
    assert all({rows[row][col] for row in range(9)} == digits for col in range(9))
    for row in range(0, 9, 3):
        for col in range(0, 9, 3):
            assert {rows[row + dr][col + dc] for dr in range(3) for dc in range(3)} == digits
    clues = "530070000600195000098000060800060003400803001700020006060000280000419005000080079"
    for index, clue in enumerate(clues):
        if clue != "0":
            assert rows[index // 9][index % 9] == int(clue)
    counts = dict(part.split("=") for part in lines[10].split())
    assert int(counts["calls"]) > 1000 and int(counts["backtracks"]) > 1000
