"""Documentation links resolve to current PNG screenshots."""

import re
from pathlib import Path

import pygame
import pytest

from docs.screenshot_files import external_images


def test_external_images_removes_embedded_data_idempotently():
    source = (
        "# Example\n\n![Caption][screenshot-test]\n\n"
        "<!-- Embedded PNG screenshots; refreshed by docs.capture_* -->\n\n"
        "[screenshot-test]: data:image/png;base64,b2xk\n"
    )
    result = external_images(source, "images")
    assert result == "# Example\n\n![Caption](images/test.png)\n"
    assert external_images(result, "images") == result
    assert "![Caption](docs/images/test.png)" in external_images(source, "docs/images")


@pytest.mark.parametrize("document,expected", [("README.md", 7), ("docs/usage.md", 10)])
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
