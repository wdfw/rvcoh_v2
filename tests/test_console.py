"""Line buffering preserves bytes and separates Hart output."""

from src.cpu.console import Console


def test_split_writes_and_independent_hart_buffers():
    console = Console()
    console.write(0, b"hel")
    console.write(1, b"other\n")
    console.write(0, b"lo\n\n\xff\x00")
    assert console.drain_lines() == [(1, b"other"), (0, b"hello"), (0, b"")]
    console.flush(0)
    console.flush(1)
    assert console.drain_lines() == [(0, b"\xff\x00")]
    console.flush(0)
    assert console.drain_lines() == []


def test_newline_prints_immediately_without_reprinting_on_drain(capsys):
    console = Console()
    console.write(0, b"Hel")
    assert capsys.readouterr().out == ""
    console.write(1, b"other\n")
    assert capsys.readouterr().out == "[hart 1] other\n"
    console.write(0, b"lo\n\ntail")
    assert capsys.readouterr().out == "[hart 0] Hello\n[hart 0] \n"
    assert console.pending[0] == b"tail"
    assert console.drain_lines() == [(1, b"other"), (0, b"Hello"), (0, b"")]
    assert capsys.readouterr().out == ""
    console.flush(0)
    assert capsys.readouterr().out == "[hart 0] tail\n"
    console.flush(0)
    assert capsys.readouterr().out == ""


def test_console_flushes_host_stream(monkeypatch):
    calls = []
    monkeypatch.setattr("builtins.print", lambda *args, **kwargs: calls.append((args, kwargs)))
    console = Console()
    console.write(0, b"ready\n")
    assert calls == [(("[hart 0] ready",), {"flush": True})]
