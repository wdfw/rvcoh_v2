"""Responsive pygame rendering and event routing for Launcher."""

import pygame

from src.ui.config_form import CHOICES, FIELD_INFO, SECTIONS
from src.ui.launcher import PATH_FIELDS
from src.ui.launcher_widgets import ACCENT, BG, BORDER, MUTED, FormUI, wrapped_lines


class LauncherView:
    def __init__(self, app):
        self.app = app
        self.tab = "Compiler"
        self.section = "system"
        self.scroll = 0
        self.log_scroll = 0
        self.drag = None
        self.log_cache = None
        self.log_height = None
        self.reset_fonts()

    def reset_fonts(self):
        self.ui = FormUI()
        self.ui.commit = self.commit
        self.modal_ui = FormUI()

    def commit(self, variable):
        if variable is self.app.variables["config"]:
            self.app.apply_config_path()

    def switch(self, tab=None, section=None):
        self.ui.select(None)
        self.ui.dropdown = None
        if tab:
            self.tab = tab
        if section:
            self.section = section
        self.scroll = 0

    def path_row(self, key, label, directory, y, width):
        ui = self.ui
        ui.text(label, (40, y + 8), width=190)
        ui.field(self.app.variables[key], (238, y, width - 386, 34))
        ui.button("Browse", (width - 136, y, 96, 34), lambda: self.app._browse(key, directory))

    def draw(self, surface):
        ui, app = self.ui, self.app
        width, height = surface.get_size()
        compact = height < 700
        header = 48 if compact else 56
        path_top = header + 36
        tabs_y = header + 164
        surface.fill(BG)
        ui.begin(surface)
        ui.text("RVCOH", (24, 8), font=ui.title)
        ui.text("RISC-V simulator  /  Program setup", (180, 20), MUTED)
        ui.text(app.status.get(), (width - 180, 21), ACCENT, ui.small)
        ui.card(pygame.Rect(20, header, width - 40, 152))
        ui.text("Program & output", (40, header + 8), font=ui.heading)
        for index, (key, label, directory) in enumerate(
            (
                ("program", "Program  .c / .elf", False),
                ("config", "Config  (optional YAML)", False),
                ("output", "Output folder", True),
            )
        ):
            self.path_row(key, label, directory, path_top + index * 36, width)
        content_top = tabs_y + 36
        if self.tab == "Config":
            content_top += 34
        log_height = self.log_height or (66 if compact else 82)
        log_height = min(log_height, max(66, height - content_top - 176))
        log_top = height - 64 - log_height
        self.content = pygame.Rect(20, content_top, width - 40, log_top - 12 - content_top)
        self.page_rect = pygame.Rect(20, tabs_y + 36, width - 40, self.content.bottom - tabs_y - 36)
        pygame.draw.rect(surface, "white", self.page_rect)
        self.page_tabs = ui.tabs(
            ((tab, tab) for tab in ("Compiler", "Config")),
            self.tab,
            (20, tabs_y, width - 40, 36),
            lambda tab: self.switch(tab=tab),
        )
        self.section_tabs = {}
        if self.tab == "Config":
            self.section_tabs = ui.tabs(
                ((key, title) for key, (title, _, _) in SECTIONS.items()),
                self.section,
                (20, self.page_rect.y, width - 40, 34),
                lambda section: self.switch(section=section),
            )
        if self.tab == "Compiler":
            total = 500
        else:
            count = sum(s == self.section for s, _ in app.form.variables)
            rows = (count + 2) // 3 if self.section == "instruction" else count
            total = 90 + rows * 44
        self.max_scroll = max(0, total - self.content.h)
        self.scroll = max(0, min(self.scroll, self.max_scroll))
        surface.set_clip(self.content.inflate(-2, -2))
        if self.tab == "Compiler":
            self.draw_compiler(width)
        else:
            self.draw_config(width)
        surface.set_clip(None)
        self.scrollbar(self.content, self.scroll, total, "form")
        divider = pygame.Rect(20, self.content.bottom, width - 40, 12)
        pygame.draw.line(
            surface,
            BORDER,
            (width // 2 - 20, divider.centery),
            (width // 2 + 20, divider.centery),
            2,
        )

        def resize_log():
            self.drag = ("split", ui.pointer[1], log_height, 1)

        ui.hit(divider, resize_log)
        self.log_rect = pygame.Rect(20, log_top, width - 40, log_height)
        ui.card(self.log_rect)
        ui.text("Build log", (36, self.log_rect.y + 10), font=ui.heading)
        cache_key = (app.log.get(), width)
        if self.log_cache is None or self.log_cache[0] != cache_key:
            self.log_cache = (cache_key, wrapped_lines(app.log.get(), ui.small, width - 90))
        lines = self.log_cache[1]
        self.log_rows = max(1, (log_height - 42) // 19)
        self.max_log_scroll = max(0, len(lines) - self.log_rows)
        self.log_scroll = max(0, min(self.log_scroll, self.max_log_scroll))
        for index, line in enumerate(lines[self.log_scroll : self.log_scroll + self.log_rows]):
            ui.text(line, (36, self.log_rect.y + 38 + index * 19), MUTED, ui.small)
        self.scrollbar(
            self.log_rect, self.log_scroll * 19, self.log_rect.h + self.max_log_scroll * 19, "log"
        )
        for index, (label, callback) in enumerate(
            (
                ("Load YAML", app.load_yaml),
                ("Save YAML", app.save_yaml),
                ("Defaults", app.reset_config),
            )
        ):
            ui.button(
                label, (20 + index * 118, height - 48, 110, 34), callback, enabled=not app.busy
            )
        ui.button("Compile", (width - 246, height - 48, 108, 34), app.compile, enabled=not app.busy)
        ui.button(
            "Run", (width - 128, height - 48, 108, 34), app.run, primary=True, enabled=not app.busy
        )
        ui.draw_choices()
        if app.dialog:
            app.dialog.draw(surface)
        if app.message:
            self.draw_message(surface)

    def draw_compiler(self, width):
        ui = self.ui
        top = self.content.y + 18 - self.scroll
        ui.text("Toolchain", (40, top), font=ui.heading)
        ui.text(
            "Python, GCC and libraries use the same OS / WSL environment.",
            (40, top + 30),
            MUTED,
            ui.small,
        )
        for index, (key, label, directory) in enumerate(PATH_FIELDS[:5]):
            self.path_row(key, label, directory, top + 62 + index * 40, width)
        ui.text("Runtime files  /  optional", (40, top + 278), font=ui.heading)
        ui.text(
            "Blank linker / startup: generate in output. Set base addresses in Config.",
            (40, top + 309),
            MUTED,
            ui.small,
        )
        for index, (key, label, directory) in enumerate(PATH_FIELDS[5:]):
            self.path_row(key, label, directory, top + 340 + index * 40, width)

    def draw_config(self, width):
        ui = self.ui
        _, title, description = SECTIONS[self.section]
        top = self.content.y + 18 - self.scroll
        ui.text(title, (40, top), font=ui.heading)
        ui.text(description, (40, top + 30), MUTED, ui.small)
        fields = [
            (key, v)
            for (section, key), v in self.app.form.variables.items()
            if section == self.section
        ]
        label_width = max(ui.font.size(key)[0] for key, _ in fields) + 16
        for index, (key, variable) in enumerate(fields):
            if self.section == "instruction":
                column, row = index % 3, index // 3
                col_width = (width - 100) // 3
                x, y = 40 + column * col_width, top + 68 + row * 44
                ui.text(key, (x, y + 8))
                ui.field(variable, (x + label_width, y, col_width - label_width - 20, 34))
            else:
                label, hint = FIELD_INFO.get(key, (key, ""))
                y = top + 68 + index * 44
                ui.text(label, (40, y + 8))
                ui.field(variable, (238, y, 180, 34), CHOICES.get((self.section, key), ()))
                ui.text(hint, (440, y + 9), MUTED, ui.small, width=width - 484)

    def scrollbar(self, area, offset, total, kind):
        if total <= area.h:
            return
        track = pygame.Rect(area.right - 10, area.y + 6, 5, area.h - 12)
        pygame.draw.rect(self.ui.surface, BG, track, border_radius=2)
        thumb_height = max(24, int(track.h * area.h / total))
        travel = track.h - thumb_height
        thumb = pygame.Rect(
            track.x, track.y + int(travel * offset / (total - area.h)), 5, thumb_height
        )
        pygame.draw.rect(self.ui.surface, BORDER, thumb, border_radius=2)

        def start_drag():
            self.drag = (kind, pygame.mouse.get_pos()[1], offset, (total - area.h) / max(1, travel))

        self.ui.hit(thumb.inflate(10, 0), start_drag)

    def draw_message(self, surface):
        ui = self.modal_ui
        ui.begin(surface)
        shade = pygame.Surface(surface.get_size(), pygame.SRCALPHA)
        shade.fill((20, 30, 45, 170))
        surface.blit(shade, (0, 0))
        box = pygame.Rect(60, 100, surface.get_width() - 120, surface.get_height() - 200)
        ui.card(box)
        title, message = self.app.message
        ui.text(title, (box.x + 24, box.y + 20), "#a53640", ui.heading)
        lines = wrapped_lines(message, ui.font, box.w - 48)
        for index, line in enumerate(lines[: max(1, (box.h - 120) // 23)]):
            ui.text(line, (box.x + 24, box.y + 65 + index * 23))
        ui.text(
            "Full diagnostics are in Build log.", (box.x + 24, box.bottom - 42), MUTED, ui.small
        )
        ui.button(
            "OK", (box.right - 120, box.bottom - 54, 96, 34), self.dismiss_message, primary=True
        )

    def dismiss_message(self):
        self.app.message = None

    def handle(self, event):
        if self.app.message:
            if event.type == pygame.KEYDOWN and event.key in (pygame.K_RETURN, pygame.K_ESCAPE):
                self.dismiss_message()
            else:
                self.modal_ui.handle(event)
            return
        if self.app.dialog:
            self.app.dialog.handle(event)
            if self.app.dialog.done:
                self.app.dialog = None
                self.ui.select(None)
            return
        if event.type == pygame.MOUSEBUTTONUP:
            self.drag = None
        if event.type == pygame.MOUSEMOTION and self.drag:
            kind, start, offset, scale = self.drag
            if kind == "split":
                self.log_height = max(66, offset - (event.pos[1] - start))
                return
            value = offset + (event.pos[1] - start) * scale
            if kind == "form":
                self.scroll = int(value)
            else:
                self.log_scroll = int(value / 19)
            return
        if event.type == pygame.MOUSEWHEEL:
            pos = pygame.mouse.get_pos()
            if self.content.collidepoint(pos):
                self.scroll -= event.y * 44
                self.ui.dropdown = None
                self.ui.select(None)
            elif self.log_rect.collidepoint(pos):
                self.log_scroll -= event.y * 3
            return
        if self.app.busy:
            return
        if event.type == pygame.KEYDOWN and event.key in (pygame.K_PAGEUP, pygame.K_PAGEDOWN):
            self.scroll += self.content.h * (-1 if event.key == pygame.K_PAGEUP else 1)
            self.ui.select(None)
            return
        self.ui.handle(event)
        if event.type == pygame.KEYDOWN and event.key == pygame.K_TAB and self.ui.focus:
            entry = self.ui.focus
            if entry.variable not in [
                self.app.variables[key] for key in ("program", "config", "output")
            ]:
                if entry.rect.top < self.content.top:
                    self.scroll += entry.rect.top - self.content.top - 6
                elif entry.rect.bottom > self.content.bottom:
                    self.scroll += entry.rect.bottom - self.content.bottom + 6
