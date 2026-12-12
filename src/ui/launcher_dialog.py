"""In-window file selection, with no native GUI toolkit dependency."""

from pathlib import Path

import pygame

from src.ui.launcher_widgets import ACCENT, BG, MUTED, FormUI, Value


class FileDialog:
    def __init__(self, initial, callback, *, directory=False, save=False, suffixes=()):
        self.ui = FormUI()
        self.callback = callback
        self.directory = directory
        self.save = save
        self.suffixes = suffixes
        path = Path(initial).expanduser() if initial else Path.cwd()
        self.name = Value(path.name if not path.is_dir() else "")
        parent = path if path.is_dir() else path.parent
        while not parent.is_dir() and parent != parent.parent:
            parent = parent.parent
        self.path = Value(str(parent.resolve()))
        self.items = []
        self.scroll = 0
        self.error = ""
        self.done = False
        self.overwrite = None
        self.last_click = (None, 0)
        self.refresh()

    def refresh(self):
        try:
            folder = Path(self.path.get()).expanduser().resolve()
            items = sorted(folder.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))
            self.items = [
                p
                for p in items
                if p.is_dir()
                or (not self.directory and (not self.suffixes or p.suffix.lower() in self.suffixes))
            ]
            self.path.set(folder)
            self.scroll = 0
            self.error = ""
            self.overwrite = None
        except OSError as error:
            self.error = str(error)

    def up(self):
        self.path.set(Path(self.path.get()).parent)
        self.name.set("")
        self.refresh()

    def choose_item(self, path):
        now = pygame.time.get_ticks()
        double = self.last_click[0] == path and now - self.last_click[1] < 450
        self.last_click = (path, now)
        self.name.set(path.name)
        self.overwrite = None
        if double:
            if path.is_dir():
                self.path.set(path)
                self.name.set("")
                self.refresh()
            else:
                self.accept()

    def accept(self):
        try:
            name = self.name.get().strip()
            target = Path(self.path.get()).expanduser() / name
            target = target.resolve()
            if self.directory:
                if target.exists() and not target.is_dir():
                    raise ValueError("Choose a folder.")
            elif target.is_dir():
                self.path.set(target)
                self.name.set("")
                self.refresh()
                return
            elif self.save:
                if not target.suffix:
                    target = target.with_suffix(".yaml")
                if target.exists() and self.overwrite != target:
                    self.overwrite = target
                    self.error = "File exists. Click Replace to overwrite it."
                    return
            elif not target.is_file():
                raise ValueError("Choose an existing file.")
            elif self.suffixes and target.suffix.lower() not in self.suffixes:
                raise ValueError("Expected " + " / ".join(self.suffixes))
            if self.callback(str(target)) is not False:
                self.done = True
            else:
                self.error = "Could not load this file. See Build log."
        except (OSError, ValueError, TypeError) as error:
            self.error = str(error)

    def draw(self, surface):
        ui = self.ui
        ui.begin(surface)
        shade = pygame.Surface(surface.get_size(), pygame.SRCALPHA)
        shade.fill((20, 30, 45, 160))
        surface.blit(shade, (0, 0))
        box = pygame.Rect(30, 40, surface.get_width() - 60, surface.get_height() - 80)
        ui.card(box)
        x, y, width = box.x + 22, box.y + 20, box.w - 44
        title = "Save YAML" if self.save else "Choose folder" if self.directory else "Choose file"
        ui.text(title, (x, y), font=ui.heading)
        ui.button("Up", (x, y + 36, 56, 34), self.up)
        ui.field(self.path, (x + 66, y + 36, width - 132, 34))
        ui.button("Go", (x + width - 56, y + 36, 56, 34), self.refresh)
        ui.text(
            "Double-click a folder to open it. You can also type a full path.",
            (x, y + 80),
            MUTED,
            ui.small,
        )
        self.list_rect = pygame.Rect(x, y + 108, width, box.h - 278)
        pygame.draw.rect(surface, BG, self.list_rect, border_radius=4)
        self.rows = max(1, self.list_rect.h // 30)
        self.scroll = max(0, min(self.scroll, max(0, len(self.items) - self.rows)))
        for row, path in enumerate(self.items[self.scroll : self.scroll + self.rows]):
            rect = pygame.Rect(x + 4, self.list_rect.y + row * 30, width - 8, 30)
            selected = path.name == self.name.get()
            if selected:
                pygame.draw.rect(surface, "#cee9ed", rect)
            ui.text(
                "DIR" if path.is_dir() else "FILE",
                (rect.x + 8, rect.y + 6),
                ACCENT if path.is_dir() else MUTED,
                ui.small,
            )
            ui.text(path.name, (rect.x + 60, rect.y + 5), width=rect.w - 70)
            ui.hit(rect, lambda p=path: self.choose_item(p))
        ui.text(
            f"{len(self.items)} items  /  scroll to browse",
            (x, self.list_rect.bottom + 6),
            MUTED,
            ui.small,
        )
        bottom = box.bottom - 118
        ui.text("Folder" if self.directory else "File name", (x, bottom + 8))
        ui.field(self.name, (x + 100, bottom, width - 100, 34))
        ui.text(self.error, (x, bottom + 40), "#a53640", ui.small, width=width)
        ui.button("Cancel", (box.right - 238, box.bottom - 50, 100, 34), self.cancel)
        label = "Replace" if self.overwrite else "Save" if self.save else "Select"
        ui.button(label, (box.right - 128, box.bottom - 50, 106, 34), self.accept, primary=True)

    def cancel(self):
        self.done = True

    def handle(self, event):
        if event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
            self.cancel()
        elif event.type == pygame.KEYDOWN and event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
            if self.ui.focus and self.ui.focus.variable is self.path:
                self.refresh()
            else:
                self.accept()
        elif event.type == pygame.MOUSEWHEEL:
            self.scroll -= event.y * 3
        else:
            self.ui.handle(event)
