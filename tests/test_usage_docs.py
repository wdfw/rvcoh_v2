"""Keep the user guide's state reference complete without a graphical runtime."""

import re
from pathlib import Path

import pytest

from src.core.cache import BusTransaction, CacheState, CacheStatus
from src.core.event import EventComponent, EventOperation
from src.core.hart_stage import HartStage

ROOT = Path(__file__).resolve().parents[1]
GUIDE = ROOT / "docs/usage.md"


@pytest.mark.parametrize(
    "states", [CacheState, CacheStatus, HartStage, EventComponent, EventOperation, BusTransaction]
)
def test_usage_documents_all_displayed_state_values(states):
    markdown = GUIDE.read_text(encoding="utf-8")
    for state in states:
        label = state.value.upper()
        assert f"`{label}`" in markdown or f"`{state.value}`" in markdown, label


def test_usage_documents_panel_fields_and_additional_statuses():
    markdown = GUIDE.read_text(encoding="utf-8")
    for label in (
        "READY", "CHOOSING FILE", "COMPILING", "BUILD READY", "BUILD FAILED",
        "Running", "Paused", "Finished", "Cycle", "cycles/s", "[locked]",
        "way", "st", "Updated", "data", "V", "VD", "I!", "-!",
        "No Hart waiting", "No messages yet", "Invalid decimal set",
        "WAIT coherence line", "WAIT DMEM range lock",
        "no dwarf", "no source mapping", "source unavailable", "line out of range",
        "(unreadable)", "No executable ELF blocks",
    ):
        assert f"`{label}`" in markdown, label


def test_usage_links_and_formatting():
    markdown = GUIDE.read_text(encoding="utf-8")
    for link in re.findall(r"\[[^\]]*\]\(([^)]+)\)", markdown):
        if link.startswith(("https://", "http://")):
            continue
        if link.startswith("#"):
            headings = re.findall(r"^#+ (.+)$", markdown, flags=re.MULTILINE)
            anchors = {
                re.sub(r"[^\w -]", "", heading.lower()).replace(" ", "-")
                for heading in headings
            }
            assert link[1:] in anchors, link
        else:
            assert (GUIDE.parent / link.split("#", 1)[0]).is_file(), link
    prose = re.sub(r"```.*?```", "", markdown, flags=re.DOTALL)
    prose = re.sub(r"`[^`\n]*`", "", prose)
    assert not re.search(r"[\u4e00-\u9fff][ \t]+[A-Za-z0-9]", prose)
    assert not re.search(r"[A-Za-z0-9][ \t]+[\u4e00-\u9fff]", prose)
    assert not re.search(r"^> \[![A-Z]+\]", markdown, flags=re.MULTILINE)
    assert "紅框：" not in markdown
    assert "pip install" not in markdown
