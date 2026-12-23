"""System architecture diagram with cycle costs on nodes and directed edges."""

import pygame

from src.config.instruction import DEFAULT_INSTRUCTION_LATENCIES
from src.ui.cache_layout_view import CacheLayoutDiagram
from src.ui.config_form import size_text
from src.ui.launcher_widgets import ACCENT, BG, BORDER, MUTED, TEXT, FormUI
from src.ui.system_layout import mode_name
from src.ui.text_selection import ScaledFont
from src.ui.theme import hart_color

REQUEST = "#008697"
RESPONSE = "#3266a5"
SNOOP = "#8260ae"


class SystemLayoutView:
    def __init__(self, config):
        config.validate()
        self.config = config
        self.ui = FormUI()
        self.scroll = 0
        self.max_scroll = 0
        self.nodes = {}
        self.edge_labels = []

    def arrow(self, points, color, *, dashed=False):
        """Draw an orthogonal routed edge with an arrow at its destination."""
        surface = self.ui.surface
        for start, end in zip(points, points[1:], strict=False):
            direction = pygame.Vector2(end) - start
            length = direction.length()
            if not length:
                continue
            if dashed:
                unit = direction.normalize()
                for offset in range(0, int(length), 12):
                    pygame.draw.line(
                        surface,
                        color,
                        pygame.Vector2(start) + unit * offset,
                        pygame.Vector2(start) + unit * min(offset + 7, length),
                        2,
                    )
            else:
                pygame.draw.line(surface, color, start, end, 2)
        direction = pygame.Vector2(points[-1]) - points[-2]
        if direction.length_squared():
            direction = direction.normalize()
            normal = pygame.Vector2(-direction.y, direction.x)
            tip = pygame.Vector2(points[-1])
            pygame.draw.polygon(
                surface,
                color,
                (
                    tip,
                    tip - direction * 9 + normal * 4,
                    tip - direction * 9 - normal * 4,
                ),
            )

    def edge_label(self, text, center, color):
        """Keep a cycle label physically attached to its edge."""
        font = self.ui.small
        rect = pygame.Rect(0, 0, font.size(text)[0] + 14, 24)
        rect.center = center
        pygame.draw.rect(self.ui.surface, BG, rect, border_radius=4)
        self.ui.text(text, (rect.x + 7, rect.y + 3), color, font)
        self.edge_labels.append((text, rect.copy()))

    def node(self, key, rect, title, lines, color=ACCENT):
        rect = pygame.Rect(rect)
        self.nodes[key] = rect.copy()
        surface, ui = self.ui.surface, self.ui
        pygame.draw.rect(surface, "white", rect, border_radius=6)
        pygame.draw.rect(surface, color, rect, 2, border_radius=6)
        pygame.draw.line(surface, color, (rect.x + 1, rect.y + 33), (rect.right - 2, rect.y + 33))
        ui.text(title, (rect.x + 12, rect.y + 6), TEXT, ui.heading, rect.w - 24)
        for index, line in enumerate(lines):
            ui.text(line, (rect.x + 12, rect.y + 43 + index * 20), MUTED, ui.small, rect.w - 24)
        return rect

    def render(self, width):
        c, ui = self.config, self.ui
        surface = pygame.Surface((width, 970 + CacheLayoutDiagram.height))
        surface.fill(BG)
        ui.begin(surface)
        self.nodes, self.edge_labels = {}, []
        ui.text("System architecture", (24, 12), font=ui.title)
        ui.text(
            f"{c.system.num_cores} Hart(s)  |  {mode_name(c)}  |  seed: {c.system.seed}",
            (24, 54),
            MUTED,
        )
        n = c.system.num_cores
        node_width, gap = 238, 26
        span = n * node_width + (n - 1) * gap
        left = (width - span) // 2
        centers = [left + i * (node_width + gap) + node_width // 2 for i in range(n)]
        coherent = c.system.use_cache and c.system.protocol != "NONE"
        bus_width = max(620, span)
        bus = pygame.Rect((width - bus_width) // 2, 666, bus_width, 90)
        imem = pygame.Rect(width // 2 - 190, 96, 380, 86)

        # Shared instruction fan-out does not traverse the data bus.
        for center in centers:
            self.arrow(
                [(imem.centerx, imem.bottom), (imem.centerx, 204), (center, 204), (center, 248)],
                MUTED,
            )
            self.edge_label("fetch: 0c", (center, 225), MUTED)

        latencies = [c.instruction.latency(op) for op in DEFAULT_INSTRUCTION_LATENCIES]
        execute = (
            f"Execute: {latencies[0]}c"
            if len(set(latencies)) == 1
            else f"Execute: {min(latencies)}..{max(latencies)}c / op"
        )
        for hart_id, center in enumerate(centers):
            x = center - node_width // 2
            color = hart_color(hart_id)
            self.node(
                f"hart{hart_id}",
                (x, 248, node_width, 126),
                f"Hart {hart_id} / RV32",
                [
                    execute,
                    f"LW: {c.instruction.latency('LW')}c  |  SW: {c.instruction.latency('SW')}c",
                    "Decode / Write-back: 0c",
                    f"Stack: {size_text(c.dmem.stack_size)}",
                ],
                color,
            )
            source_y = 374
            if c.system.use_cache:
                self.arrow([(center - 24, source_y), (center - 24, 438)], color)
                self.arrow([(center + 24, 438), (center + 24, source_y)], color)
                self.edge_label("load / store", (center, 405), TEXT)
                self.node(
                    f"cache{hart_id}",
                    (x, 438, node_width, 126),
                    f"L1 D$ / Hart {hart_id}",
                    [
                        f"Lookup: {c.cache.lookup_latency}c  |  Snoop: {c.cache.snoop_latency}c",
                        f"{c.cache.num_sets} sets x {c.cache.associativity} ways",
                        f"Line: {size_text(c.cache.line_size_bytes)}  |  "
                        f"Total: {size_text(c.cache.capacity_bytes)}",
                        f"{c.cache.replacement} / write-back",
                    ],
                    color,
                )
                source_y = 564
            self.arrow([(center - 48, source_y), (center - 48, bus.top)], REQUEST)
            self.arrow([(center + 48, bus.top), (center + 48, source_y)], RESPONSE)
            self.edge_label(f"request: {c.bus.request_latency}c", (center - 48, 613), REQUEST)
            self.edge_label(f"response: {c.bus.response_latency}c", (center + 48, 645), RESPONSE)

        # Dashed snoop fan-out is separate from returning data.
        if coherent and n > 1:
            rail_right = bus.right + 16
            for center in centers:
                self.arrow(
                    [
                        (bus.right, bus.centery),
                        (rail_right, bus.centery),
                        (rail_right, 588),
                        (center + 98, 588),
                        (center + 98, 564),
                    ],
                    SNOOP,
                    dashed=True,
                )
            self.edge_label(f"parallel snoop: {c.cache.snoop_latency}c", (width // 2, 588), SNOOP)

        self.node(
            "imem",
            imem,
            "IMEM / shared",
            [
                f"{size_text(c.imem.size)}  |  0x{c.imem.base_address:08x}",
                "Instruction fetch -> all Harts",
            ],
        )
        snoop = (
            f"Peer snoop barrier: {c.cache.snoop_latency if n > 1 else 0}c"
            if coherent
            else "No coherence snoops"
        )
        self.node(
            "bus",
            bus,
            "Shared bus / " + mode_name(c),
            [
                snoop + "  |  line conflict: 1c / retry" if coherent else snoop,
                "Request down / response up; cache-to-cache data travels through this bus."
                if coherent
                else "Concurrent requests; cache bypassed."
                if not c.system.use_cache
                else "Concurrent requests; private noncoherent caches.",
            ],
        )
        memory = pygame.Rect(width // 2 - 220, 816, 440, 108)
        self.arrow([(width // 2 - 100, bus.bottom), (width // 2 - 100, memory.top)], REQUEST)
        self.arrow([(width // 2 + 100, memory.top), (width // 2 + 100, bus.bottom)], RESPONSE)
        self.edge_label("read / write", (width // 2 - 100, 785), REQUEST)
        self.edge_label("data / ack", (width // 2 + 100, 785), RESPONSE)
        self.node(
            "dmem",
            memory,
            "DMEM / shared",
            [
                f"{size_text(c.dmem.size)}  |  0x{c.dmem.base_address:08x}",
                f"Read: {c.dmem.read_latency}c  |  Write: {c.dmem.write_latency}c",
                f"AMO: {c.dmem.read_latency + c.dmem.write_latency}c  |  byte lock: 1c / retry",
            ],
        )
        self.cache_diagram = CacheLayoutDiagram(c, ui)
        self.cache_diagram.draw(width, 970)
        return surface

    def draw(self, surface):
        width, height = surface.get_size()
        logical_width = max(1100, width - 16)
        if getattr(self, "document_width", None) != logical_width:
            self.document = self.render(logical_width)
            self.document_runs = list(self.ui.selection.pending)
            self.document_width = logical_width
        scale = min(1, (width - 16) / logical_width)
        document = self.document
        if scale != 1:
            document = pygame.transform.smoothscale(
                document, (width - 16, round(document.get_height() * scale))
            )
        view_height = max(1, height - 30)
        self.max_scroll = max(0, document.get_height() - view_height)
        self.scroll = max(0, min(self.scroll, self.max_scroll))
        surface.fill(BG)
        surface.blit(document, (0, 0), (0, self.scroll, document.get_width(), view_height))
        if self.max_scroll:
            track = pygame.Rect(width - 10, 4, 6, view_height - 8)
            pygame.draw.rect(surface, BORDER, track, border_radius=3)
            thumb_h = max(24, track.h * view_height // document.get_height())
            top = track.y + (track.h - thumb_h) * self.scroll // self.max_scroll
            pygame.draw.rect(surface, ACCENT, (track.x, top, track.w, thumb_h), border_radius=3)
        self.ui.begin(surface)
        surface.set_clip((0, 0, width, view_height))
        for run in self.document_runs:
            font = run.font if scale == 1 else ScaledFont(run.font, scale)
            pos = (round(run.pos[0] * scale), round(run.pos[1] * scale) - self.scroll)
            self.ui.selection.record(surface, font, run.text, pos)
        surface.set_clip(None)
        pygame.draw.rect(surface, BG, (0, view_height, width, 30))
        self.ui.text(
            "Cycles on nodes / edges  |  Scroll: move  |  Esc: close  |  "
            "Show layout again to refresh",
            (16, view_height + 6),
            MUTED,
            self.ui.small,
            width - 32,
        )
        self.ui.finish()

    def handle(self, event, height):
        if event.type == pygame.QUIT:
            return False
        if event.type != pygame.KEYDOWN or event.key != pygame.K_ESCAPE or self.ui.edit_menu.opened:
            if self.ui.handle(event):
                return True
        if event.type == pygame.MOUSEWHEEL:
            self.scroll -= event.y * 60
        if event.type == pygame.KEYDOWN:
            if event.key == pygame.K_ESCAPE:
                return False
            if event.key in (pygame.K_DOWN, pygame.K_UP):
                self.scroll += 40 if event.key == pygame.K_DOWN else -40
            elif event.key in (pygame.K_PAGEDOWN, pygame.K_PAGEUP):
                self.scroll += (height - 60) * (1 if event.key == pygame.K_PAGEDOWN else -1)
            elif event.key == pygame.K_HOME:
                self.scroll = 0
            elif event.key == pygame.K_END:
                self.scroll = self.max_scroll
        self.scroll = max(0, min(self.scroll, self.max_scroll))
        return True
