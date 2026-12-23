"""Tabbed groups and a split tree for the simulation workspace."""

from dataclasses import dataclass, field

from pygame import Rect

GAP = 6
TAB_HEIGHT = 30
HEADER_HEIGHT = 40


@dataclass(eq=False)
class PageGroup:
    pages: list[int | str]
    active: int | str
    tab_offset: int = 0
    rect: Rect = field(default_factory=lambda: Rect(0, 0, 0, 0))

    @property
    def content(self):
        return Rect(
            self.rect.x, self.rect.y + TAB_HEIGHT, self.rect.w, max(0, self.rect.h - TAB_HEIGHT)
        )


@dataclass(eq=False)
class Split:
    first: "PageGroup | Split"
    second: "PageGroup | Split"
    axis: str = "x"
    ratio: float = 0.5
    rect: Rect = field(default_factory=lambda: Rect(0, 0, 0, 0))
    divider: Rect = field(default_factory=lambda: Rect(0, 0, 0, 0))


class DockLayout:
    def __init__(self, count):
        harts = PageGroup(list(range(count)), 0)
        self.root = Split(harts, PageGroup(["BUS", "IMEM", "DMEM", "Terminal"], "BUS"), ratio=0.7)
        self.focused = harts
        self.maximized = None
        self.header = Rect(0, 0, 0, 0)

    def groups(self, node=None):
        node = self.root if node is None else node
        if isinstance(node, PageGroup):
            return [node]
        return self.groups(node.first) + self.groups(node.second)

    def splits(self, node=None):
        node = self.root if node is None else node
        if isinstance(node, PageGroup):
            return []
        return [node, *self.splits(node.first), *self.splits(node.second)]

    def arrange(self, size):
        width, height = size
        self.header = Rect(GAP, GAP, max(0, width - 2 * GAP), HEADER_HEIGHT)
        top = self.header.bottom + GAP
        area = Rect(GAP, top, max(0, width - 2 * GAP), max(0, height - top - GAP))
        self._arrange(self.maximized or self.root, area)

    def visible_groups(self):
        return [self.maximized] if self.maximized else self.groups()

    def activate(self, page):
        group = next(group for group in self.groups() if page in group.pages)
        group.active = page
        self.focused = group
        if self.maximized:
            self.maximized = group
        return group

    def move_page(self, page, target, edge="center", index=None):
        source = next(group for group in self.groups() if page in group.pages)
        if source is target and len(source.pages) == 1:
            return
        source.pages.remove(page)
        if source.active == page and source.pages:
            source.active = source.pages[0]
        if edge == "center":
            target.pages.insert(len(target.pages) if index is None else index, page)
            target.active = page
            self.focused = target
        else:
            added = PageGroup([page], page)
            first, second = (added, target) if edge in ("left", "top") else (target, added)
            split = Split(first, second, "x" if edge in ("left", "right") else "y")
            self.root = self._replace(self.root, target, split)
            self.focused = added
        self.root = self._prune(self.root)
        self.maximized = None

    def resize(self, split, position):
        origin, length, value = (
            (split.rect.x, split.rect.w, position[0])
            if split.axis == "x"
            else (split.rect.y, split.rect.h, position[1])
        )
        split.ratio = min(0.95, max(0.05, (value - origin) / max(1, length - GAP)))

    def _arrange(self, node, rect):
        node.rect = rect
        if isinstance(node, PageGroup):
            return
        first, second = rect.copy(), rect.copy()
        if node.axis == "x":
            first.w = int(max(0, rect.w - GAP) * node.ratio)
            second.x, second.w = first.right + GAP, max(0, rect.w - first.w - GAP)
            node.divider = Rect(first.right, rect.y, min(GAP, rect.w), rect.h)
        else:
            first.h = int(max(0, rect.h - GAP) * node.ratio)
            second.y, second.h = first.bottom + GAP, max(0, rect.h - first.h - GAP)
            node.divider = Rect(rect.x, first.bottom, rect.w, min(GAP, rect.h))
        self._arrange(node.first, first)
        self._arrange(node.second, second)

    def _replace(self, node, target, replacement):
        if node is target:
            return replacement
        if isinstance(node, Split):
            node.first = self._replace(node.first, target, replacement)
            node.second = self._replace(node.second, target, replacement)
        return node

    def _prune(self, node):
        if isinstance(node, PageGroup):
            return node if node.pages else None
        node.first, node.second = self._prune(node.first), self._prune(node.second)
        return node if node.first and node.second else node.first or node.second


def page_label(page):
    return f"Hart {page} / Cache" if isinstance(page, int) else page


def hart_cells(rect, ratio=0.58):
    height = int(max(0, rect.h - GAP) * ratio)
    hart = Rect(rect.x, rect.y, rect.w, height)
    divider = Rect(rect.x, hart.bottom, rect.w, min(GAP, rect.h))
    cache = Rect(rect.x, divider.bottom, rect.w, max(0, rect.bottom - divider.bottom))
    return hart, cache, divider
