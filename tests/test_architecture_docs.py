"""Architecture diagrams remain self-contained and linked from the model guide."""

import re
from pathlib import Path
from xml.etree import ElementTree

import pytest


ROOT = Path(__file__).resolve().parents[1]
GUIDE = ROOT / "docs/architecture.md"
DIAGRAMS = ("system", "cpu", "cache", "memory", "snoopbus")
SVG = "{http://www.w3.org/2000/svg}"


@pytest.mark.skipif(not GUIDE.exists(), reason="Architecture guide is a local draft")
def test_architecture_links_and_component_coverage():
    markdown = GUIDE.read_text(encoding="utf-8")
    assert "docs/architecture.md" not in (ROOT / "README.md").read_text(encoding="utf-8")
    for link in re.findall(r"\[[^\]]*\]\(([^)]+)\)", markdown):
        assert (GUIDE.parent / link).is_file(), link
    images = re.findall(r"!\[[^\]]+\]\(diagrams/([^)]+)\)", markdown)
    assert set(images) == {f"{name}.svg" for name in DIAGRAMS}
    assert {path.name for path in (GUIDE.parent / "diagrams").iterdir()} == set(images)
    for section in ("系統模型", "CPU模型", "Cache模型", "Memory模型", "Bus與SnoopBus模型", "系統時序"):
        assert f"## {section}" in markdown
    for behavior in ("不是五級重疊管線", "Way不是位址欄位", "BusRdX", "BusUpgr", "reservation不是長期鎖"):
        assert behavior in markdown
    prose = re.sub(r"`[^`\n]*`", "", markdown)
    assert not re.search(r"[\u4e00-\u9fff][ \t]+[A-Za-z0-9]|[A-Za-z0-9][ \t]+[\u4e00-\u9fff]", prose)


@pytest.mark.parametrize("name", DIAGRAMS)
def test_svg_is_accessible_and_has_no_external_dependencies(name):
    root = ElementTree.parse(GUIDE.parent / "diagrams" / f"{name}.svg").getroot()
    assert root.tag == SVG + "svg"
    assert root.find(SVG + "title").text
    assert root.find(SVG + "desc").text
    assert root.attrib["role"] == "img"
    assert root.attrib["viewBox"].startswith("0 0 ")
    assert len(list(root.iter(SVG + "rect"))) >= 5
    ids = {element.attrib["id"] for element in root.iter() if "id" in element.attrib}
    for element in root.iter():
        assert element.tag not in {SVG + "script", SVG + "image", SVG + "foreignObject"}
        if element.tag == SVG + "path" and "link" in element.attrib.get("class", "").split():
            # SVG start/end markers belong to the entire path, not every subpath.
            assert len(re.findall(r"[Mm]", element.attrib["d"])) == 1
        for attribute, value in element.attrib.items():
            if attribute.endswith("href"):
                assert value.startswith("#")
            for reference in re.findall(r"url\(#([^)]+)\)", value):
                assert reference in ids
