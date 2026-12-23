"""Responsive pygame rendering and event routing for Launcher."""

import pygame

from src.ui.config_form import CHOICES, SECTIONS, field_info
from src.ui.launcher import PATH_FIELDS
from src.ui.launcher_widgets import ACCENT, BG, BORDER, MUTED, FormUI, wrapped_lines

MIN_PANEL_WIDTH = 380
MIN_PROGRAM_HEIGHT = 178
MIN_COMPILER_HEIGHT = 190
MIN_LOG_HEIGHT = 66


class LauncherView:
    def __init__(self, app):
        self.app = app
        self.section = "system"
        self.scroll = 0
        self.compiler_scroll = 0
        self.log_scroll = 0
        self.drag = None
        self.log_cache = None
        self.log_height = None
        self.column_ratio = 0.5
        self.program_height = MIN_PROGRAM_HEIGHT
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
        if tab == "Compiler":
            self.compiler_scroll = 0
        if section:
            self.section = section
        self.scroll = 0

    def path_row(self, key, label, directory, y, area):
        ui = self.ui
        x, width = area.x + 16, area.w - 32
        ui.text(label, (x, y), width=width)
        ui.field(self.app.variables[key], (x, y + 24, width - 88, 34))
        ui.button(
            "Browse",
            (x + width - 80, y + 24, 80, 34),
            lambda: self.app._browse(key, directory),
        )

    def draw(self, surface):
        ui, app = self.ui, self.app
        width, height = surface.get_size()
        surface.fill(BG)
        ui.begin(surface)
        ui.text("RVCOH", (24, 8), font=ui.title)
        ui.text("RISC-V simulator  /  Program setup", (180, 20), MUTED)
        status = "CHOOSING FILE" if app.dialog else app.status.get()
        ui.text(status, (width - 180, 21), ACCENT, ui.small)
        available_width = width - 56
        panel_width = max(
            MIN_PANEL_WIDTH,
            min(round(available_width * self.column_ratio), available_width - MIN_PANEL_WIDTH),
        )
        self.config_panel = pygame.Rect(20, 56, panel_width, height - 120)
        self.build_panel = pygame.Rect(
            self.config_panel.right + 16,
            56,
            width - self.config_panel.right - 36,
            height - 120,
        )
        ui.card((self.config_panel.x, self.config_panel.y, self.config_panel.w, 110))
        ui.text("Config", (self.config_panel.x + 16, 68), font=ui.heading)
        self.path_row("config", "Config file", False, 100, self.config_panel)
        self.generator_rect = pygame.Rect(
            self.config_panel.x, 174, self.config_panel.w, self.config_panel.bottom - 174
        )
        ui.card(self.generator_rect)
        ui.text("Config generator", (self.config_panel.x + 16, 186), font=ui.heading)
        self.show_layout_rect = pygame.Rect(self.config_panel.right - 138, 180, 122, 32)
        ui.button(
            "Show layout",
            self.show_layout_rect,
            app.show_layout,
            enabled=not app.busy and app.dialog is None,
        )
        self.section_tabs = ui.tabs(
            ((key, title) for key, (title, _, _) in SECTIONS.items()),
            self.section,
            (self.config_panel.x, 220, self.config_panel.w, 34),
            lambda section: self.switch(section=section),
        )
        self.content = pygame.Rect(
            self.config_panel.x, 254, self.config_panel.w, self.config_panel.bottom - 254
        )
        program_height = min(
            max(MIN_PROGRAM_HEIGHT, self.program_height),
            self.build_panel.h - 24 - MIN_COMPILER_HEIGHT - MIN_LOG_HEIGHT,
        )
        self.program_rect = pygame.Rect(
            self.build_panel.x, self.build_panel.y, self.build_panel.w, program_height
        )
        ui.card(self.program_rect)
        ui.text("Program & output", (self.build_panel.x + 16, 68), font=ui.heading)
        self.path_row("program", "Program  .c / .s / .elf", False, 100, self.build_panel)
        self.path_row("output", "Build folder", True, 166, self.build_panel)
        self.draw_config()
        self.draw_build()
        self.column_divider = pygame.Rect(
            self.config_panel.right, self.config_panel.y, 16, self.config_panel.h
        )
        self.draw_divider(self.column_divider, "columns", self.config_panel.w, vertical=True)
        self.draw_actions(height)
        ui.draw_choices()
        ui.finish()
        if app.message:
            ui.selection.clear()
            self.draw_message(surface)

    def draw_build(self):
        ui = self.ui
        area = self.build_panel
        default_log_height = MIN_LOG_HEIGHT if ui.surface.get_height() < 700 else 100
        max_log_height = area.h - self.program_rect.h - 24 - MIN_COMPILER_HEIGHT
        log_height = min(max(MIN_LOG_HEIGHT, self.log_height or default_log_height), max_log_height)
        log_top = area.bottom - log_height
        self.program_divider = pygame.Rect(area.x, self.program_rect.bottom, area.w, 12)
        self.draw_divider(self.program_divider, "program", self.program_rect.h)
        compiler_top = self.program_divider.bottom
        compiler = pygame.Rect(area.x, compiler_top, area.w, log_top - 12 - compiler_top)
        self.compiler_rect = compiler
        ui.card(compiler)
        ui.text("Compiler", (area.x + 16, compiler.y + 10), font=ui.heading)
        self.compiler_content = pygame.Rect(area.x, compiler.y + 42, area.w, compiler.h - 42)
        self.draw_compiler()
        self.log_divider = pygame.Rect(area.x, compiler.bottom, area.w, 12)
        self.draw_divider(self.log_divider, "split", log_height)
        self.log_rect = pygame.Rect(area.x, log_top, area.w, log_height)
        self.draw_log()

    def draw_divider(self, rect, kind, offset, *, vertical=False):
        if vertical:
            start, end = (rect.centerx, rect.centery - 20), (rect.centerx, rect.centery + 20)
        else:
            start, end = (rect.centerx - 20, rect.centery), (rect.centerx + 20, rect.centery)
        pygame.draw.line(self.ui.surface, BORDER, start, end, 2)

        def start_drag():
            self.ui.dropdown = None
            self.drag = (kind, self.ui.pointer[0 if vertical else 1], offset, 1)

        self.ui.hit(rect, start_drag)

    def draw_log(self):
        ui, area = self.ui, self.log_rect
        ui.card(area)
        ui.text("Build log", (area.x + 16, area.y + 10), font=ui.heading)
        cache_key = (self.app.log.get(), area.w)
        if self.log_cache is None or self.log_cache[0] != cache_key:
            self.log_cache = (cache_key, wrapped_lines(self.app.log.get(), ui.small, area.w - 42))
        lines = self.log_cache[1]
        self.log_rows = max(1, (area.h - 42) // 19)
        self.max_log_scroll = max(0, len(lines) - self.log_rows)
        self.log_scroll = max(0, min(self.log_scroll, self.max_log_scroll))
        ui.surface.set_clip(area)
        for index, line in enumerate(lines[self.log_scroll : self.log_scroll + self.log_rows]):
            ui.text(line, (area.x + 16, area.y + 38 + index * 19), MUTED, ui.small)
        ui.surface.set_clip(None)
        self.scrollbar(area, self.log_scroll * 19, area.h + self.max_log_scroll * 19, "log")

    def draw_actions(self, height):
        ui, app = self.ui, self.app
        enabled = not app.busy and app.dialog is None
        button_width = (self.config_panel.w - 16) // 3
        self.action_rects = {}
        for index, (label, callback) in enumerate(
            (
                ("Load Config", app.load_yaml),
                ("Save Config", app.save_yaml),
                ("Defaults", app.reset_config),
            )
        ):
            rect = pygame.Rect(20 + index * (button_width + 8), height - 48, button_width, 34)
            self.action_rects[label] = rect
            ui.button(label, rect, callback, enabled=enabled)
        for index, (label, callback) in enumerate((("Compile", app.compile), ("Run", app.run))):
            rect = pygame.Rect(self.build_panel.right - 226 + index * 118, height - 48, 108, 34)
            self.action_rects[label] = rect
            ui.button(label, rect, callback, primary=label == "Run", enabled=enabled)

    def draw_compiler(self):
        ui, area = self.ui, self.compiler_content
        intro = wrapped_lines(
            (
                "Assembly: define _start. C headers and libc are not used."
                if self.app.variables["program"].get().strip().endswith(".s")
                else "Python, GCC and libraries use the same OS / WSL environment."
            ),
            ui.small,
            area.w - 36,
        )
        runtime = wrapped_lines(
            "Optional copyright notice for the linked C library.",
            ui.small,
            area.w - 36,
        )
        fields_top = 50 + len(intro) * 19
        runtime_top = fields_top + 5 * 66 + 6
        optional_top = runtime_top + 34 + len(runtime) * 19
        total = optional_top + len(PATH_FIELDS[5:]) * 66 + 8
        self.max_compiler_scroll = max(0, total - area.h)
        self.compiler_scroll = max(0, min(self.compiler_scroll, self.max_compiler_scroll))
        top = area.y - self.compiler_scroll
        ui.surface.set_clip(area.inflate(-2, -2))
        ui.text("Toolchain", (area.x + 16, top + 12), font=ui.heading)
        for index, line in enumerate(intro):
            ui.text(line, (area.x + 16, top + 42 + index * 19), MUTED, ui.small)
        for index, (key, label, directory) in enumerate(PATH_FIELDS[:5]):
            self.path_row(key, label, directory, top + fields_top + index * 66, area)
        ui.text("Optional files", (area.x + 16, top + runtime_top), font=ui.heading)
        for index, line in enumerate(runtime):
            ui.text(line, (area.x + 16, top + runtime_top + 28 + index * 19), MUTED, ui.small)
        for index, (key, label, directory) in enumerate(PATH_FIELDS[5:]):
            self.path_row(key, label, directory, top + optional_top + index * 66, area)
        ui.surface.set_clip(None)
        self.scrollbar(area, self.compiler_scroll, total, "compiler")

    def draw_config(self):
        ui, area = self.ui, self.content
        if self.section == "cache":
            self.app.form.update_cache_capacity()
        _, title, description = SECTIONS[self.section]
        description_lines = wrapped_lines(description, ui.small, area.w - 36)
        fields_top = 64 + len(description_lines) * 19
        fields = [
            (key, variable)
            for (section, key), variable in self.app.form.variables.items()
            if section == self.section
        ]
        self.instruction_columns = 2 if area.w >= 460 else 1
        columns = self.instruction_columns if self.section == "instruction" else 1
        hints = {
            key: wrapped_lines(field_info(self.section, key)[1], ui.small, area.w - 36)
            for key, _ in fields
        }
        row_height = (
            44 if self.section == "instruction"
            else max(78, 42 + 18 * max((len(lines) for lines in hints.values()), default=0))
        )
        total = fields_top + ((len(fields) + columns - 1) // columns) * row_height + 8
        self.max_scroll = max(0, total - area.h)
        self.scroll = max(0, min(self.scroll, self.max_scroll))
        top = area.y - self.scroll
        ui.surface.set_clip(area.inflate(-2, -2))
        ui.text(title, (area.x + 16, top + 16), font=ui.heading)
        for index, line in enumerate(description_lines):
            ui.text(line, (area.x + 16, top + 46 + index * 19), MUTED, ui.small)
        label_width = max(ui.font.size(key)[0] for key, _ in fields) + 16
        column_width = (area.w - 32) // columns
        for index, (key, variable) in enumerate(fields):
            x = area.x + 16 + (index % columns) * column_width
            y = top + fields_top + (index // columns) * row_height
            if self.section == "instruction":
                ui.text(key, (x, y + 8))
                ui.field(variable, (x + label_width, y, column_width - label_width - 12, 34))
            else:
                label, _ = field_info(self.section, key)
                field_x = x + 164
                ui.text(label, (x, y + 8), width=156)
                ui.field(
                    variable,
                    (field_x, y, area.right - field_x - 20, 34),
                    CHOICES.get((self.section, key), ()),
                    readonly=(self.section, key) == ("cache", "capacity_bytes"),
                )
                for line_index, line in enumerate(hints[key]):
                    ui.text(line, (x, y + 38 + line_index * 18), MUTED, ui.small)
        ui.surface.set_clip(None)
        self.scrollbar(area, self.scroll, total, "config")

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
            self.drag = (kind, self.ui.pointer[1], offset, (total - area.h) / max(1, travel))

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
        ui.finish()

    def dismiss_message(self):
        self.app.message = None

    def handle(self, event):
        if self.app.dialog:
            if event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
                self.app.cancel_dialog()
            return
        if self.app.message:
            if self.modal_ui.edit_menu.opened:
                self.modal_ui.handle(event)
                return
            if event.type == pygame.KEYDOWN and event.key in (pygame.K_RETURN, pygame.K_ESCAPE):
                self.dismiss_message()
            else:
                self.modal_ui.handle(event)
            return
        if event.type == pygame.MOUSEBUTTONUP:
            self.drag = None
        if event.type == pygame.MOUSEMOTION and self.drag:
            kind, start, offset, scale = self.drag
            if kind == "columns":
                available = self.ui.surface.get_width() - 56
                width = max(
                    MIN_PANEL_WIDTH,
                    min(offset + event.pos[0] - start, available - MIN_PANEL_WIDTH),
                )
                self.column_ratio = width / available
                return
            if kind == "program":
                limit = self.build_panel.h - 24 - MIN_COMPILER_HEIGHT - self.log_rect.h
                self.program_height = max(
                    MIN_PROGRAM_HEIGHT, min(offset + event.pos[1] - start, limit)
                )
                return
            if kind == "split":
                limit = self.build_panel.h - self.program_rect.h - 24 - MIN_COMPILER_HEIGHT
                self.log_height = max(MIN_LOG_HEIGHT, min(offset - (event.pos[1] - start), limit))
                return
            value = offset + (event.pos[1] - start) * scale
            if kind == "config":
                self.scroll = int(value)
            elif kind == "compiler":
                self.compiler_scroll = int(value)
            else:
                self.log_scroll = int(value / 19)
            return
        if event.type == pygame.MOUSEWHEEL:
            pos = pygame.mouse.get_pos()
            if self.content.collidepoint(pos):
                self.scroll -= event.y * 44
            elif self.compiler_content.collidepoint(pos):
                self.compiler_scroll -= event.y * 44
            elif self.log_rect.collidepoint(pos):
                self.log_scroll -= event.y * 3
                return
            else:
                return
            self.ui.dropdown = None
            self.ui.select(None)
            return
        if self.app.busy:
            if self.ui.edit_menu.handle(event):
                return
            if event.type == pygame.MOUSEBUTTONDOWN and event.button == 3:
                self.ui.edit_menu.open(event.pos, self.ui.selection)
            else:
                self.ui.selection.handle(event)
            return
        if event.type == pygame.KEYDOWN and event.key in (pygame.K_PAGEUP, pygame.K_PAGEDOWN):
            pos = pygame.mouse.get_pos()
            focused = self.ui.focus.variable if self.ui.focus else None
            compiler_variables = [self.app.variables[key] for key, _, _ in PATH_FIELDS]
            direction = -1 if event.key == pygame.K_PAGEUP else 1
            if self.compiler_content.collidepoint(pos) or focused in compiler_variables:
                self.compiler_scroll += self.compiler_content.h * direction
            elif self.log_rect.collidepoint(pos):
                self.log_scroll += self.log_rows * direction
            else:
                self.scroll += self.content.h * direction
            self.ui.select(None)
            self.ui.dropdown = None
            return
        self.ui.handle(event)
        if event.type == pygame.KEYDOWN and event.key == pygame.K_TAB and self.ui.focus:
            entry = self.ui.focus
            if entry.variable in self.app.form.variables.values():
                area, attribute = self.content, "scroll"
            elif entry.variable in [self.app.variables[key] for key, _, _ in PATH_FIELDS]:
                area, attribute = self.compiler_content, "compiler_scroll"
            else:
                return
            adjustment = 0
            if entry.rect.top < area.top:
                adjustment = entry.rect.top - area.top - 6
            elif entry.rect.bottom > area.bottom:
                adjustment = entry.rect.bottom - area.bottom + 6
            if attribute == "scroll":
                self.scroll += adjustment
            else:
                self.compiler_scroll += adjustment
