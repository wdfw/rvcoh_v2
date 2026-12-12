"""Ordered shared results and case-specific cache-coherence evidence."""

import json
from dataclasses import replace
from pathlib import Path

import pytest

from experiment.rq6_correctness.coherence import MODES, simulate
from experiment.rq6_correctness.run import COHERENCE_CASES, OutputConsole
from src.config import load_config

DATASET = Path(__file__).resolve().parents[1] / "experiment/rq6_correctness"


@pytest.fixture(scope="module", params=COHERENCE_CASES)
def observations(request):
    case = DATASET / request.param
    config = load_config(case / "config.yaml")
    results = {mode: simulate(case, config, mode, OutputConsole)[0] for mode in MODES}
    return case, config, results


def test_four_modes_match_case_rules(observations):
    case, config, results = observations
    assert config.system.num_cores >= 2
    assert config.system.keeping_event == 0
    COHERENCE_CASES[case.name](results)
    for result in results.values():
        assert 0 < result.cycles < config.system.max_cycles
        assert result.stdout_harts == {0}
        assert len(result.output.splitlines()) == config.system.num_cores


def test_artifacts_are_actual_execution_results(observations):
    case, _, results = observations
    assert {path.name for path in (case / "output").iterdir()} == {
        "main.txt",
        *(f"{mode}.txt" for mode in MODES),
    }
    for mode, result in results.items():
        assert (case / f"output/{mode}.txt").read_bytes() == result.output
        assert json.loads((case / f"build/{mode}.trace.json").read_text()) == result.trace
    assert (case / "output/main.txt").read_bytes() == results["msi"].output
    assert not (case / "build/native.reference.txt").exists()
    assert (case / "bin/main").is_file()
    assert (case / "bin/main_risc.elf").is_file()


def test_coherent_ownership_invariants(observations):
    _, _, results = observations
    for mode in ("msi", "mesi", "moesi"):
        for point in results[mode].trace:
            for field in ("states", "private_states"):
                states = point[field]
                assert states.count("O") <= 1
                if "M" in states or "E" in states:
                    assert sum(state != "I" for state in states) == 1
                if "O" in states:
                    assert mode == "moesi"
                    assert set(states) <= {"O", "S", "I"}
                if mode == "msi":
                    assert set(states) <= {"M", "S", "I"}


def test_checkers_reject_wrong_results_or_missing_evidence(observations):
    case, _, results = observations
    check = COHERENCE_CASES[case.name]
    for mode in MODES:
        changed = {**results, mode: replace(results[mode], output=b"incorrect\n")}
        with pytest.raises(RuntimeError, match="expected"):
            check(changed)
    changed = {**results, "msi": replace(results["msi"], trace=[])}
    with pytest.raises(RuntimeError):
        check(changed)
    changed = {**results, "msi": replace(results["msi"], stdout_harts={0, 1})}
    with pytest.raises(RuntimeError, match="only Hart 0"):
        check(changed)


def test_native_and_risc_share_worker_and_result_collection(observations):
    case, _, _ = observations
    native = (case / "main.c").read_text()
    risc = (case / "main_risc.c").read_text()
    common = risc.split("\nint main(")[0]
    assert common in native
    if int(case.name[:2]) <= 20:
        assert "int result[HARTS][2]" in common
        assert "__atomic_exchange_n(&shared.result[id][0]" in common
    else:
        assert "int result[HARTS][RESULT_COLUMNS]" in common
        assert "atomic_store(&result[id][column]" in common
        assert "volatile int private_data[HARTS][64]" in common
    assert "if (id != 0)" in common
    assert common.count("printf(") == 1
    assembly = (case / "build/main_risc.s").read_text()
    assert "amoadd.w" in assembly
    assert "amoswap.w" in assembly


def test_mixed_cases_require_executed_atomics(observations):
    case, config, results = observations
    if int(case.name[:2]) <= 20:
        pytest.skip("mixed atomic workloads start at case 21")
    assert config.system.num_cores == (3 if int(case.name[:2]) % 2 else 4)
    assert len(results["msi"].output.splitlines()[0].split(b": ")[1].split()) == 8
    changed = {**results, "msi": replace(results["msi"], atomic_ops=set())}
    with pytest.raises(RuntimeError, match="missing atomic operations"):
        COHERENCE_CASES[case.name](changed)


def test_queue_checker_rejects_duplicate_claims(observations):
    case, _, results = observations
    if case.name != "23_cas_work_queue":
        pytest.skip("only the dynamic queue has schedule-dependent private ownership")
    lines = []
    for hart in range(3):
        lines.append(f"h{hart}: {2080 * (hart + 1)} 1544 16 16 1544 65535 65535 0\n")
    changed = {**results, "cache": replace(results["cache"], output="".join(lines).encode())}
    with pytest.raises(RuntimeError, match="disjoint private job ownership"):
        COHERENCE_CASES[case.name](changed)
