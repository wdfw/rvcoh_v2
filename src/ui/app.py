"""Main simulation window; controls advance System, panels only observe it."""

from dataclasses import replace
from pathlib import Path
from time import perf_counter

import pygame

from src.system import System
from src.ui.arrow_repeat import ArrowRepeat
from src.ui.bus_panel import BusPanel
from src.ui.cache_panel import CachePanel
from src.ui.edit_menu import EditMenu
from src.ui.hart_panel import draw_hart
from src.ui.imem_panel import ImemPanel
from src.ui.memory_panel import MemoryPanel
from src.ui.mode_selector import MODES, ModeSelector, current_mode
from src.ui.source_panel import SourceFiles, SourcePanel
from src.ui.speed_control import SpeedControl
from src.ui.storage_controls import (
    handle_code_key,
    home_focused,
    scroll_focused,
    visible_goto_controls,
)
from src.ui.terminal_panel import TerminalPanel
from src.ui.text_selection import TextSelection
from src.ui.theme import (
    BACKGROUND,
    DIM_TEXT,
    ERROR_TEXT,
    FRAMES_PER_SECOND,
    PADDING,
    WINDOW_SIZE,
    Fonts,
    draw_panel,
    draw_text,
)
from src.ui.window import run_window as run_window
from src.ui.workspace import Workspace

SPACE_HOLD_MS = 500  # Space 持續按住超過此時間後，以設定的 cycles/s 執行
KEY_HELP = "[Space]step/hold [Enter]run [R]reset [+/-]speed [Tab]hart [Esc]quit"


class App:
    def __init__(self, system, source_root: Path | None = None):
        self.text_selection = TextSelection()
        self.edit_menu = EditMenu()
        self.arrow_repeat = ArrowRepeat()
        self.workspace = Workspace(len(system.harts))
        self.workspace.layout.arrange(WINDOW_SIZE)
        self.system = system
        system.config = replace(
            system.config, system=replace(system.config.system, keeping_event=0)
        )
        system.events.clear()
        self.sources = SourceFiles(source_root or Path(__file__).resolve().parents[2])
        self.running = False
        self.space_pressed_at: int | None = None
        self.speed_control = SpeedControl()
        self.selected = 0
        self.message = ""
        self.mode_selector = ModeSelector()
        self.started = bool(
            system.cycle or system.events or system.active_transactions or system.finished
        )
        self._create_storage_panels()

    @property
    def speed(self):
        return self.speed_control.value

    @speed.setter
    def speed(self, value):
        self.speed_control.set_value(value)

    @property
    def can_change_mode(self) -> bool:
        return not self.started and not self.running and self.system.cycle == 0 and not self.message

    def change_mode(self, mode: str) -> None:
        if not self.can_change_mode or mode not in MODES:
            return
        self.mode_selector.opened = False
        if mode == current_mode(self.system.config.system):
            return
        self.blur_goto()
        settings = replace(
            self.system.config.system,
            use_cache=mode != "No cache",
            protocol="NONE" if mode in ("No cache", "Cache") else mode,
        )
        config = replace(self.system.config, system=settings)
        self.system = System(config, self.system.loader)
        self.speed_control.reset_clock()
        self._create_storage_panels()

    def handle_click(self, position) -> None:
        self.text_selection.clear()
        target = next(
            (
                control
                for group, control in visible_goto_controls(self)
                if group.content.collidepoint(position) and control.hit(position)
            ),
            None,
        )
        for control in self.goto_controls():
            if control is not target:
                control.blur()
        if target is not None:
            if self.speed_control.editing:
                self.speed_control.commit()
            self.terminal_panel.input.blur()
            self.mode_selector.opened = False
            page = self.workspace.mouse_down(position)
            if isinstance(page, int):
                self.selected = page
            target.click(position)
            return
        terminal = self.terminal_panel.input
        visible = any(
            g.active == "Terminal" and g.content.collidepoint(position)
            for g in self.workspace.layout.visible_groups()
        )
        if visible:
            if self.speed_control.editing:
                self.speed_control.commit()
            if terminal.click(position):
                self.workspace.mouse_down(position)
                return
        else:
            terminal.blur()
        if self.speed_control.rect.collidepoint(position):
            self.mode_selector.opened = False
            self.speed_control.begin_edit()
            self.speed_control.entry.select_all_on_click(position)
            return
        if self.speed_control.editing:
            self.speed_control.commit()
        selecting_mode = self.mode_selector.opened or self.mode_selector.button.collidepoint(
            position
        )
        mode = self.mode_selector.click(
            position, self.can_change_mode, current_mode(self.system.config.system)
        )
        if mode is not None:
            self.change_mode(mode)
        if not selecting_mode:
            page = self.workspace.mouse_down(position)
            if isinstance(page, int):
                self.selected = page
            if self.workspace.resizing is None and self.workspace.pressed_tab is None:
                self.text_selection.mouse_down(position)

    def mouse_move(self, position):
        for control in [*self.goto_controls(), self.terminal_panel.input, self.speed_control]:
            if control.editing and control.entry.drag_to(position):
                return
        if not self.text_selection.mouse_move(position):
            self.workspace.mouse_move(position)

    def mouse_up(self, position):
        self.mouse_move(position)
        for control in [*self.goto_controls(), self.terminal_panel.input, self.speed_control]:
            control.entry.dragging = False
        self.text_selection.mouse_up(position)
        self.workspace.mouse_up(position)

    def open_edit_menu(self, position):
        target = None
        for group, control in visible_goto_controls(self):
            if group.content.collidepoint(position) and control.field.collidepoint(position):
                if not control.editing:
                    self.handle_click(position)
                target = control.entry
                break
        terminal = self.terminal_panel.input
        terminal_visible = any(
            g.active == "Terminal" for g in self.workspace.layout.visible_groups()
        )
        if (
            terminal_visible
            and terminal.field.collidepoint(position)
            and terminal.target is not None
        ):
            if not terminal.editing:
                self.handle_click(position)
            target = terminal.entry
        if self.speed_control.rect.collidepoint(position):
            if not self.speed_control.editing:
                self.handle_click(position)
            target = self.speed_control.entry
        self.edit_menu.open(position, target or self.text_selection)

    def step(self) -> None:
        if self.message or self.system.finished:
            self.running = False
            self.space_pressed_at = None
            return
        self.started = True
        self.mode_selector.opened = False
        self._remember_state()
        self.memory_panel.record_accesses()
        for panel in self.source_panels:
            panel.remember_location()
        with self.system.dmem.track_changes() as changes:
            try:
                self.system.step()
            except Exception as error:  # 模擬錯誤顯示在視窗，保留現場供檢視或 reset
                self.message = f"{type(error).__name__}: {error}"
        self.memory_panel.record_changes(changes, self.system.cycle)
        self.memory_panel.record_accesses()
        self.terminal_panel.input.sync()
        for panel in self.cache_panels:
            panel.record_updates(self.system.cycle)
        for panel in self.source_panels:
            panel.remember_location()
        if self.message or self.system.finished:
            self.running = False
            self.space_pressed_at = None

    def reset(self) -> None:
        self.arrow_repeat.clear()
        self.text_selection.clear()
        self.edit_menu.close()
        self.running = False
        self.space_pressed_at = None
        self.speed_control.reset_clock()
        self.system.reset()
        self.terminal_panel.input.reset()
        self.terminal_panel.offset = 0
        self.bus_panel.offset = 0
        self.started = False
        self.mode_selector.opened = False
        self.message = ""
        for panel in self.cache_panels:
            panel.reset()
        for panel in self.source_panels:
            panel.reset()
        self.memory_panel.reset()
        self.imem_panel.reset()
        self._remember_state()

    def toggle_run(self) -> None:
        self.space_pressed_at = None
        self.running = not self.running and not self.message and not self.system.finished
        if self.running:
            self.started = True
            self.mode_selector.opened = False
        self.speed_control.reset_clock()

    def press_space(self) -> None:
        if self.space_pressed_at is not None:
            return
        self.running = False
        self.speed_control.reset_clock()
        self.space_pressed_at = pygame.time.get_ticks()
        self.step()

    def release_space(self) -> None:
        if self.space_pressed_at is not None:
            self.space_pressed_at = None
            self.running = False
            self.speed_control.reset_clock()

    def change_speed(self, delta: int) -> None:
        self.speed_control.change(delta)

    def select(self, hart_id: int) -> None:
        if 0 <= hart_id < len(self.system.harts):
            self.selected = hart_id
            self.workspace.select(hart_id)

    def handle_key(self, key: int, modifiers=0) -> bool:
        if self.edit_menu.handle(pygame.event.Event(pygame.KEYDOWN, key=key, mod=modifiers)):
            return True
        goto = self.focused_goto()
        if goto is not None and goto.handle_key(key, modifiers):
            return True
        if self.terminal_panel.input.handle_key(key, modifiers):
            return True
        if self.speed_control.handle_key(key, modifiers):
            return True
        if self.text_selection.key(key, modifiers):
            return True
        if self._handle_mode_key(key):
            return True
        if key in (pygame.K_ESCAPE, pygame.K_q):
            return False
        if key == pygame.K_SPACE:
            self.press_space()
        elif key in (pygame.K_RETURN, pygame.K_KP_ENTER):
            self.toggle_run()
        elif key == pygame.K_r:
            self.reset()
        elif key in (pygame.K_PLUS, pygame.K_EQUALS, pygame.K_KP_PLUS):
            self.change_speed(1)
        elif key in (pygame.K_MINUS, pygame.K_KP_MINUS):
            self.change_speed(-1)
        elif key == pygame.K_TAB:
            self.select((self.selected + 1) % len(self.system.harts))
        elif pygame.K_1 <= key <= pygame.K_4:
            self.select(key - pygame.K_1)
        else:
            self._handle_storage_key(key, modifiers)
        return True

    def update(self) -> None:
        self.terminal_panel.input.sync()
        now = pygame.time.get_ticks()
        repeated = self.arrow_repeat.poll(now)
        if repeated is not None:
            self.handle_key(repeated, pygame.key.get_mods())
        if self.space_pressed_at is not None:
            if now - self.space_pressed_at > SPACE_HOLD_MS and not self.running:
                self.running = True
                self.speed_control.reset_clock()
                self.speed_control.last_update = self.space_pressed_at + SPACE_HOLD_MS
        if not self.running:
            self.speed_control.reset_clock()
            return
        deadline = perf_counter() + 1 / FRAMES_PER_SECOND
        for _ in range(self.speed_control.cycles_due(now)):
            if not self.running or perf_counter() >= deadline:
                break
            self.step()

    def draw(self, surface, fonts: Fonts) -> None:
        with self.text_selection.capture(surface):
            self._draw(surface, fonts)
        self.edit_menu.draw(surface, fonts.small)

    def _draw(self, surface, fonts):
        self.focused_goto()  # Release editors whose tab was hidden or moved.
        surface.fill(BACKGROUND)
        layout = self.workspace.layout
        layout.arrange(surface.get_size())
        self._draw_header(surface, fonts, layout.header)
        active = {task.hart_id: task for task in self.system.active_transactions}
        for group in layout.visible_groups():
            if isinstance(group.active, int):
                self._draw_hart_page(surface, fonts, group, active.get(group.active))
            elif group.active == "BUS":
                self.bus_panel.draw(surface, fonts, group.content)
            elif group.active == "Terminal":
                self.terminal_panel.draw(surface, fonts, group.content)
            elif group.active == "IMEM":
                self.imem_panel.draw(surface, fonts, group.content, self.selected)
            else:
                self.memory_panel.draw(surface, fonts, group.content, self.selected)
        self.workspace.draw_tabs(surface, fonts)
        self.workspace.draw_overlay(surface, fonts)
        self.mode_selector.draw(
            surface, fonts, current_mode(self.system.config.system), self.can_change_mode
        )

    def _create_storage_panels(self):
        self.text_selection.clear()
        self.edit_menu.close()
        system = self.system
        self.cache_panels = [CachePanel(cache, system.image.symbols) for cache in system.caches]
        self.memory_panel = MemoryPanel(system)
        self.imem_panel = ImemPanel(system)
        self.bus_panel = BusPanel(system)
        self.terminal_panel = TerminalPanel(system.console)
        self.terminal_panel.input.sync()
        self.source_panels = [
            SourcePanel(system.image, hart, self.sources) for hart in system.harts
        ]
        self._remember_state()

    def scroll(self, position, delta):
        for group in self.workspace.layout.visible_groups():
            if group.active == "DMEM" and group.content.collidepoint(position):
                self.memory_panel.resize(group.content)
                self.memory_panel.sync(self.selected)
                self.memory_panel.scroll(-delta * 3)
                return
            if group.active == "IMEM" and group.content.collidepoint(position):
                self.imem_panel.resize(group.content)
                self.imem_panel.sync(self.selected)
                self.imem_panel.scroll(-delta * 3)
                return
            if group.active == "Terminal" and group.content.collidepoint(position):
                self.terminal_panel.scroll(delta * 3)
                return
        self.workspace.scroll_tabs(position, delta)

    def input_text(self, text):
        goto = self.focused_goto()
        if goto is not None:
            goto.input_text(text)
        elif self.speed_control.editing:
            self.speed_control.input_text(text)
        else:
            self.terminal_panel.input.input_text(text)

    def goto_controls(self):
        return [
            self.imem_panel.goto,
            self.memory_panel.goto,
            *(panel.goto for panel in self.cache_panels),
        ]

    def blur_goto(self):
        for control in self.goto_controls():
            control.blur()

    def focused_goto(self):
        visible = {control for _, control in visible_goto_controls(self)}
        focused = None
        for control in self.goto_controls():
            if control not in visible:
                control.blur()
            elif control.focused:
                focused = control
        return focused

    def _handle_mode_key(self, key: int) -> bool:
        if self.mode_selector.opened and key not in (pygame.K_r, pygame.K_q):
            mode = self.mode_selector.key(key)
            if mode is not None:
                self.change_mode(mode)
            return True
        return False

    def _remember_state(self) -> None:
        self.previous_regs = [list(hart.regs) for hart in self.system.harts]
        for panel in self.cache_panels:
            panel.remember()

    def _handle_storage_key(self, key, modifiers=0):
        if key in (pygame.K_UP, pygame.K_DOWN, pygame.K_LEFT, pygame.K_RIGHT):
            delta = -1 if key in (pygame.K_UP, pygame.K_LEFT) else 1
            scroll_focused(self, delta, by_page=key in (pygame.K_LEFT, pygame.K_RIGHT))
            return
        if handle_code_key(self, key, modifiers):
            return
        if self.workspace.layout.focused.active == "Terminal":
            self.terminal_panel.handle_key(key)
            return
        if key == pygame.K_HOME:
            home_focused(self)
        if not self.cache_panels:
            return
        panel = self.cache_panels[self.selected]
        if key in (pygame.K_PAGEUP, pygame.K_PAGEDOWN):
            group = next(g for g in self.workspace.layout.groups() if self.selected in g.pages)
            if group.active != self.selected:
                return
            rect = self.workspace.cells(group)[1]
            panel.scroll(-1 if key == pygame.K_PAGEUP else 1, panel.visible_rows(rect))
        elif key == pygame.K_v:
            valid_only = not panel.valid_only
            for cache_panel in self.cache_panels:
                cache_panel.valid_only = valid_only
                cache_panel.offset = 0
        elif key == pygame.K_t:
            panel.show_address = not panel.show_address

    def _draw_hart_page(self, surface, fonts, group, task):
        hart_id = group.active
        hart_rect, cache_rect, _ = self.workspace.cells(group)
        draw_hart(
            surface,
            fonts,
            hart_rect,
            self.system.harts[hart_id],
            self.previous_regs[hart_id],
            task,
            self.system.cycle,
        )
        self.source_panels[hart_id].draw(surface, fonts, self.workspace.code_cells(group)[1])
        if self.cache_panels:
            self.cache_panels[hart_id].draw(
                surface,
                fonts,
                cache_rect,
                task,
                False,
            )
        else:
            self._draw_placeholder(
                surface, fonts, cache_rect, f"H{hart_id} L1 D$: none", "Hart -> Bus -> DMEM"
            )

    def _draw_header(self, surface, fonts, rect) -> None:
        draw_panel(surface, rect)
        mode = "Finished" if self.system.finished else "Running" if self.running else "Paused"
        x, y = rect.left + PADDING, rect.top + PADDING
        draw_text(surface, fonts.title, f"Cycle {self.system.cycle}", (x, y), width=150)
        draw_text(surface, fonts.title, mode, (392, y), width=96)
        self.speed_control.draw(surface, fonts)
        draw_text(surface, fonts.small, "cycles/s", (588, y + 3), width=90)
        waiting = self.terminal_panel.input.candidates()
        detail = self.message or (
            "Input waiting (Terminal): " + ", ".join(f"H{hart}" for hart in waiting)
            if waiting
            else KEY_HELP
        )
        draw_text(
            surface,
            fonts.small,
            detail,
            (686, y + 3),
            ERROR_TEXT if self.message else DIM_TEXT,
            rect.right - 694,
        )

    def _draw_placeholder(self, surface, fonts, rect, title, text) -> None:
        draw_panel(surface, rect)
        clip = surface.get_clip()
        surface.set_clip(rect.inflate(-4, -4).clip(clip))
        x, y = rect.left + PADDING, rect.top + PADDING
        draw_text(surface, fonts.title, title, (x, y), width=rect.width - 2 * PADDING)
        draw_text(surface, fonts.small, text, (x, y + 30), DIM_TEXT, rect.width - 2 * PADDING)
        surface.set_clip(clip)
