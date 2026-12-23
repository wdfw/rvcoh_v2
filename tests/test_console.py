"""Line buffering preserves bytes and separates Hart output."""

from src.io.console import Console


def test_split_writes_and_independent_hart_buffers():
    console = Console()
    console.write_output(0, b"hel")
    console.write_output(1, b"other\n")
    console.write_output(0, b"lo\n\n\xff\x00")
    assert console.take_output_lines() == [(1, b"other"), (0, b"hello"), (0, b"")]
    console.flush_output(0)
    console.flush_output(1)
    assert console.take_output_lines() == [(0, b"\xff\x00")]
    console.flush_output(0)
    assert console.take_output_lines() == []


def test_newline_prints_immediately_without_reprinting_on_drain(capsys):
    console = Console()
    console.write_output(0, b"Hel")
    assert capsys.readouterr().out == ""
    console.write_output(1, b"other\n")
    assert capsys.readouterr().out == "[hart 1] other\n"
    console.write_output(0, b"lo\n\ntail")
    assert capsys.readouterr().out == "[hart 0] Hello\n[hart 0] \n"
    assert console.output_buffers[0] == b"tail"
    assert console.take_output_lines() == [(1, b"other"), (0, b"Hello"), (0, b"")]
    assert capsys.readouterr().out == ""
    console.flush_output(0)
    assert capsys.readouterr().out == "[hart 0] tail\n"
    console.flush_output(0)
    assert capsys.readouterr().out == ""


def test_console_flushes_host_stream(monkeypatch):
    calls = []
    monkeypatch.setattr("builtins.print", lambda *args, **kwargs: calls.append((args, kwargs)))
    console = Console()
    console.write_output(0, b"ready\n")
    assert calls == [(("[hart 0] ready",), {"flush": True})]


def test_enter_echo_starts_new_rows_without_changing_guest_stdout(capsys):
    console = Console()
    console.write_output(0, b"Number: ")
    console.write_output(1, b"Number: ")
    console.current_cycle = 10
    console.submit_input_line(1, "42")
    console.write_output(1, b"Name: ")
    console.current_cycle = 20
    console.submit_input_line(1, "Alice")
    console.write_output(0, b"still waiting\n")
    console.write_output(1, b"Hello Alice\n")
    assert [(r.hart_id, r.data, r.is_input) for r in console.display_lines] == [
        (0, b"Number: ", False),
        (1, b"Number: ", False),
        (1, b"42", True),
        (1, b"Name: ", False),
        (1, b"Alice", True),
        (0, b"still waiting", False),
        (1, b"Hello Alice", False),
    ]
    assert console.display_lines[2].cycle == 10
    assert console.display_lines[4].cycle == 20
    assert bytes(console.input_buffers[1]) == b"42\nAlice\n"
    assert console.take_output_lines() == [
        (0, b"Number: still waiting"),
        (1, b"Number: Name: Hello Alice"),
    ]
    assert "42" not in capsys.readouterr().out
    assert len(console.display_lines) == 7  # Draining stdout does not clear history.


def test_transcript_bytewise_output_empty_input_and_reset():
    console = Console()
    for byte in "中文".encode():
        console.write_output(0, bytes([byte]))
    console.write_output(0, b"\n\n")
    console.submit_input_line(0, "")
    console.write_output(1, b"other")
    assert [row.data for row in console.display_lines] == ["中文".encode(), b"", b"", b"other"]
    assert console.display_lines[2].is_input
    assert bytes(console.input_buffers[0]) == b"\n"
    console.reset_hart(0)
    console.write_output(1, b" tail")
    console.flush_output(1)
    assert [(row.hart_id, row.data) for row in console.display_lines] == [(1, b"other tail")]
    console.reset_hart(1)
    assert not console.display_lines
