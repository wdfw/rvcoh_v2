"""Launcher entry point and external matrix/coherence regression fixtures."""

from dataclasses import replace

import pytest

from src import main as entry
from src.config import load_config
from src.core.cache import CacheStatus
from src.memory.loader import ELFLoader
from src.system import System
from tests.program_paths import MATMUL, PROGRAMS, fixture_config


def test_main_opens_launcher_from_any_directory(tmp_path, monkeypatch):
    from src.ui import launcher

    monkeypatch.chdir(tmp_path)
    seen = []
    monkeypatch.setattr(launcher, "main", lambda: seen.append(True))
    assert entry.main([]) == 0
    assert seen == [True]


def test_example_option_is_removed():
    with pytest.raises(SystemExit) as error:
        entry.main(["--example"])
    assert error.value.code == 2


def test_main_matmul_case_finishes():
    system = System(load_config(fixture_config(MATMUL)), ELFLoader(MATMUL / "main.elf"))
    system.run()
    assert system.finished and not system.failed
    assert system.cycle == 1590
    assert [hart.exit_code for hart in system.harts] == [0, 0]
    address = system.image.symbols["matrix_c"]
    expected = [
        sum((row * 5 + k + 1) * (25 - k * 5 - col) for k in range(5))
        for row in range(5)
        for col in range(5)
    ]
    assert [coherent_word(system, address + i * 4) for i in range(25)] == expected


def test_ping_pong_case_exposes_upgrade():
    case = PROGRAMS / "scenarios/coherence_ping_pong"
    system = System(load_config(fixture_config(case)), ELFLoader(case / "main.elf"))
    while system.cycle < 200:
        system.step()
        if any(cache.status is CacheStatus.UPGRADE for cache in system.caches):
            break
    assert any(cache.status is CacheStatus.UPGRADE for cache in system.caches)
    assert system.cycle == 129
    system.reset()
    assert all(cache.status is CacheStatus.IDLE for cache in system.caches)


@pytest.mark.parametrize("cores", [1, 2, 3, 4])
@pytest.mark.parametrize("use_cache", [False, True])
def test_matmul_finishes_with_correct_matrix(cores, use_cache):
    config = load_config(fixture_config(MATMUL))
    config = replace(config, system=replace(config.system, num_cores=cores, use_cache=use_cache))
    system = System(config, ELFLoader(MATMUL / "main.elf"))
    system.run()
    assert system.finished and not system.failed
    for name, expected in (
        ("matrix_a", list(range(1, 26))),
        ("matrix_b", list(range(25, 0, -1))),
        (
            "matrix_c",
            [
                sum((row * 5 + k + 1) * (25 - k * 5 - col) for k in range(5))
                for row in range(5)
                for col in range(5)
            ],
        ),
    ):
        address = system.image.symbols[name]
        actual = [coherent_word(system, address + i * 4) for i in range(25)]
        assert actual == expected
    assert (
        system.image.source_at(system.image.symbols["main"]).path
        == "programs/scenarios/matmul/main.c"
    )


def coherent_word(system, address):
    for cache in system.caches:
        tag, index, offset = cache.decode_address(address)
        for line in cache.sets[index]:
            if line.valid and line.tag == tag:
                return int.from_bytes(line.data[offset : offset + 4], "little")
    return system.dmem.peek(address, 4)
