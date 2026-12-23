"""Validate agent-facing manuals without importing the graphical runtime."""

import re
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
MANUALS = ("development-ui.md", "development-emulator.md")


@pytest.mark.parametrize("name", MANUALS)
def test_development_manual_links_and_formatting(name):
    path = ROOT / "docs" / name
    markdown = path.read_text(encoding="utf-8")
    assert f"docs/{name}" in (ROOT / "README.md").read_text(encoding="utf-8")
    for link in re.findall(r"\[[^\]]*\]\(([^)]+)\)", markdown):
        if link.startswith(("https://", "http://", "#")):
            continue
        assert (path.parent / link.split("#", 1)[0]).is_file(), link
    for test_file in re.findall(r"`(test_[a-z_]+\.py)`", markdown):
        assert (ROOT / "tests" / test_file).is_file(), test_file
    prose = re.sub(r"```.*?```", "", markdown, flags=re.DOTALL)
    prose = re.sub(r"`[^`\n]*`", "", prose)
    # Section numbering is Markdown structure, not Chinese/English prose spacing.
    prose = re.sub(r"^#+ \d+(?:\.\d+)*\.?\s+", "", prose, flags=re.MULTILINE)
    assert not re.search(r"[\u4e00-\u9fff][ \t]+[A-Za-z0-9]", prose)
    assert not re.search(r"[A-Za-z0-9][ \t]+[\u4e00-\u9fff]", prose)
    assert not re.search(r"^> \[![A-Z]+\]", markdown, flags=re.MULTILINE)


def test_emulator_manual_covers_timing_extension_contract():
    markdown = (ROOT / "docs/development-emulator.md").read_text(encoding="utf-8")
    for subject in (
        "Transication", "required_cycles", "start_cycle", "completed_cycle",
        "writer_hart_id", "keeping_event", "try/finally", "run(0)",
        "零延遲", "同cycle", "fetch latency", "Bus頻寬", "stdin搬運",
        "最低測試矩陣", "改良項目", "預設值", "提交邊界",
    ):
        assert subject in markdown, subject


def test_ui_manual_covers_observation_and_interaction_contract():
    markdown = (ROOT / "docs/development-ui.md").read_text(encoding="utf-8")
    for subject in (
        "Compile與Run", "last_settings.yaml", "keeping_event", "track_changes()",
        "before_line_update()", "waiting_for_input", "TEXTINPUT", "Reset",
        "錯誤覆蓋列", "隱藏分頁", "效能", "剪下／複製／貼上", "--launcher-only",
    ):
        assert subject in markdown, subject
