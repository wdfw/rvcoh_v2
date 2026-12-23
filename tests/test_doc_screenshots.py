"""Documentation links resolve to current PNG screenshots."""

import re
from pathlib import Path

import pygame
import pytest

from src.config.instruction import DEFAULT_INSTRUCTION_LATENCIES
from tools.capture_docs import HIGHLIGHT_COLOR, USAGE_HIGHLIGHTS, usage_image_name


def test_usage_screenshots_have_visible_highlight_frames():
    docs = Path(__file__).resolve().parents[1] / "docs"
    markdown = (docs / "usage.md").read_text(encoding="utf-8")
    references = re.findall(r"!\[[^\]]*\]\(images/([^)]+)\)", markdown)
    assert set(references) == {usage_image_name(name) for name in USAGE_HIGHLIGHTS}
    assert "紅框：" not in markdown
    for name, rectangles in USAGE_HIGHLIGHTS.items():
        assert len(rectangles) <= 2, f"Keep each screenshot focused: {name}"
        surface = pygame.image.load(docs / "images" / usage_image_name(name))
        for x, y, width, height in rectangles:
            assert surface.get_rect().contains(pygame.Rect(x, y, width, height))
            assert surface.get_at((x + width // 2, y))[:3] == HIGHLIGHT_COLOR
            assert surface.get_at((x + width // 2, y + height - 1))[:3] == HIGHLIGHT_COLOR

def test_docs_contains_user_and_development_guides_and_images():
    docs = Path(__file__).resolve().parents[1] / "docs"
    assert {path.name for path in docs.iterdir()} - {"architecture.md"} == {
        "usage.md", "instructions.md", "images",
        "development-ui.md", "development-emulator.md",
        "diagrams",
    }


def test_instruction_table_covers_all_supported_instructions_once():
    root = Path(__file__).resolve().parents[1]
    markdown = (root / "docs/instructions.md").read_text(encoding="utf-8")
    header = "| 種類 | 指令 | 格式 | 語法 | 功能與行為 |"
    assert markdown.count(header) == 1
    assert markdown.index("R／I／S／B／U／J編碼格式") < markdown.index(header)
    rows = re.findall(
        r"^\| ([^|]+) \| `([A-Z][A-Z0-9.]*)` \| ([RISBUJ]) \| `([^`]+)` \| (.+) \|$",
        markdown,
        flags=re.MULTILINE,
    )
    operations = [row[1] for row in rows]
    assert len(operations) == len(set(operations)) == 58
    assert set(operations) == set(DEFAULT_INSTRUCTION_LATENCIES)
    assert {row[2] for row in rows} == set("RISBUJ")
    for category, operation, _, syntax, description in rows:
        assert category.strip() and description.strip()
        assert syntax.split()[0] == operation.lower()


@pytest.mark.parametrize("document,expected", [("README.md", 3), ("docs/usage.md", 11)])
def test_document_links_resolve_to_png_files(document, expected):
    root = Path(__file__).resolve().parents[1]
    path = root / document
    markdown = path.read_text(encoding="utf-8")
    assert "data:image/" not in markdown
    assert "[screenshot-" not in markdown
    references = re.findall(r"!\[[^\]]*\]\(((?:docs/)?images/[^)]+)\)", markdown)
    assert len(references) == expected
    for relative in references:
        image = pygame.image.load(path.parent / relative)
        assert image.get_width() >= 820 and image.get_height() >= 620


def test_image_folder_contains_only_referenced_screenshots():
    root = Path(__file__).resolve().parents[1]
    referenced = set()
    for document in ("README.md", "docs/usage.md"):
        path = root / document
        markdown = path.read_text(encoding="utf-8")
        referenced.update(
            (path.parent / relative).resolve()
            for relative in re.findall(r"!\[[^\]]*\]\(((?:docs/)?images/[^)]+)\)", markdown)
        )
    assert set((root / "docs/images").iterdir()) == referenced


@pytest.mark.parametrize(
    "document", ["README.md", "docs/usage.md", "docs/instructions.md", "example/README.md"]
)
def test_user_document_links_and_chinese_english_spacing(document):
    root = Path(__file__).resolve().parents[1]
    path = root / document
    markdown = path.read_text(encoding="utf-8")
    assert not re.search(r"^> \[![A-Z]+\]", markdown, flags=re.MULTILINE)
    for link in re.findall(r"\[[^\]]*\]\(([^)]+)\)", markdown):
        if link.startswith(("https://", "http://", "#")):
            continue
        assert (path.parent / link.split("#", 1)[0]).is_file(), link
    prose = re.sub(r"```.*?```", "", markdown, flags=re.DOTALL)
    prose = re.sub(r"`[^`\n]*`", "", prose)
    assert not re.search(r"[\u4e00-\u9fff][ \t]+[A-Za-z0-9]", prose)
    assert not re.search(r"[A-Za-z0-9][ \t]+[\u4e00-\u9fff]", prose)
