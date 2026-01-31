"""
gui.py — PyGame dashboard: Game Boy viewport + Neural Log sidebar + buttons.
"""

from __future__ import annotations

import textwrap
from dataclasses import dataclass, field
from typing import Callable, List, Optional, Tuple

import numpy as np
import pygame

import config

# ── Tiny Button widget ───────────────────────────────────────────────────────

@dataclass
class Button:
    """A clickable rectangle with a label."""

    rect: pygame.Rect
    label: str
    on_click: Callable[[], None]
    _hovered: bool = False

    def draw(self, surface: pygame.Surface, font: pygame.font.Font) -> None:
        color = config.COLOR_BTN_HOVER if self._hovered else config.COLOR_BTN
        pygame.draw.rect(surface, color, self.rect, border_radius=6)
        pygame.draw.rect(surface, config.COLOR_BORDER, self.rect, width=1, border_radius=6)
        text_surf = font.render(self.label, True, config.COLOR_BTN_TEXT)
        text_rect = text_surf.get_rect(center=self.rect.center)
        surface.blit(text_surf, text_rect)

    def handle_event(self, event: pygame.event.Event) -> None:
        if event.type == pygame.MOUSEMOTION:
            self._hovered = self.rect.collidepoint(event.pos)
        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            if self.rect.collidepoint(event.pos):
                self.on_click()


# ── Dashboard ────────────────────────────────────────────────────────────────

class Dashboard:
    """
    Manages the full PyGame window:
      - Left sidebar (SIDEBAR_WIDTH px): reasoning log, action queue, buttons.
      - Right area: scaled Game Boy screen.
    """

    def __init__(self) -> None:
        pygame.init()
        pygame.display.set_caption("LLM Pokémon Red Agent")

        self.width = config.WINDOW_WIDTH
        self.height = max(config.WINDOW_HEIGHT, 650)  # give sidebar room for game state
        self.surface = pygame.display.set_mode((self.width, self.height))

        # Fonts
        self.font_sm = pygame.font.SysFont("Consolas", 14)
        self.font_md = pygame.font.SysFont("Consolas", 16)
        self.font_lg = pygame.font.SysFont("Consolas", 20, bold=True)

        # State
        self.paused: bool = False
        self.step_requested: bool = False
        self.reasoning: str = ""
        self.action_queue: List[str] = []
        self.status: str = "Initialising…"
        self.game_state_text: str = ""  # formatted game state string

        # Nudge input
        self.nudge_text: str = ""
        self.nudge_active: bool = False      # True while the text box is focused
        self.nudge_pending: Optional[str] = None  # set when user hits Enter
        self._nudge_cursor_visible: bool = True
        self._nudge_cursor_timer: int = 0

        # Buttons
        btn_y = self.height - 55
        self.btn_pause = Button(
            rect=pygame.Rect(15, btn_y, 120, 40),
            label="PAUSE",
            on_click=self._toggle_pause,
        )
        self.btn_step = Button(
            rect=pygame.Rect(150, btn_y, 100, 40),
            label="STEP",
            on_click=self._request_step,
        )
        self.btn_send = Button(
            rect=pygame.Rect(265, btn_y, 110, 40),
            label="SEND",
            on_click=self._send_nudge,
        )
        self.buttons: List[Button] = [self.btn_pause, self.btn_step, self.btn_send]

        self.clock = pygame.time.Clock()

    # ── public helpers ───────────────────────────────────────────────────
    def set_reasoning(self, text: str) -> None:
        self.reasoning = text

    def set_action_queue(self, queue: List[str]) -> None:
        self.action_queue = list(queue)

    def set_status(self, text: str) -> None:
        self.status = text

    def set_game_state(self, text: str) -> None:
        self.game_state_text = text

    def consume_step(self) -> bool:
        """Return True once if a step was requested, then reset the flag."""
        if self.step_requested:
            self.step_requested = False
            return True
        return False

    def consume_nudge(self) -> Optional[str]:
        """Return the pending nudge string (once), or None."""
        if self.nudge_pending is not None:
            nudge = self.nudge_pending
            self.nudge_pending = None
            return nudge
        return None

    # ── event handling ───────────────────────────────────────────────────
    def process_events(self) -> bool:
        """
        Pump PyGame events.  Returns False when the user wants to quit.
        """
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                return False
            if event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
                if self.nudge_active:
                    self.nudge_active = False
                else:
                    return False

            # Text input for nudge box
            if self.nudge_active and event.type == pygame.KEYDOWN:
                if event.key == pygame.K_RETURN:
                    self._send_nudge()
                elif event.key == pygame.K_BACKSPACE:
                    self.nudge_text = self.nudge_text[:-1]
                elif event.key not in (pygame.K_TAB, pygame.K_ESCAPE):
                    self.nudge_text += event.unicode if event.unicode else ""

            # Click to focus / unfocus the nudge box
            if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                if hasattr(self, "_nudge_rect") and self._nudge_rect.collidepoint(event.pos):
                    self.nudge_active = True
                else:
                    self.nudge_active = False

            for btn in self.buttons:
                btn.handle_event(event)
        return True

    # ── rendering ────────────────────────────────────────────────────────
    def render(self, screen_surface: Optional[pygame.Surface] = None) -> None:
        """Draw the full dashboard and flip the display."""
        self.surface.fill(config.COLOR_BG)

        self._draw_sidebar()

        if screen_surface is not None:
            self._draw_game_screen(screen_surface)

        pygame.display.flip()
        self.clock.tick(config.FPS)

    # ── private drawing helpers ──────────────────────────────────────────
    def _draw_sidebar(self) -> None:
        sidebar = pygame.Rect(0, 0, config.SIDEBAR_WIDTH, self.height)
        pygame.draw.rect(self.surface, config.COLOR_SIDEBAR, sidebar)
        pygame.draw.line(
            self.surface,
            config.COLOR_BORDER,
            (config.SIDEBAR_WIDTH - 1, 0),
            (config.SIDEBAR_WIDTH - 1, self.height),
        )

        x, y = 15, 12

        # Title
        title = self.font_lg.render("NEURAL LOG", True, config.COLOR_HEADING)
        self.surface.blit(title, (x, y))
        y += 30

        # Status
        status_surf = self.font_md.render(f"Status: {self.status}", True, config.COLOR_ACCENT)
        self.surface.blit(status_surf, (x, y))
        y += 28

        # Separator
        pygame.draw.line(self.surface, config.COLOR_BORDER, (x, y), (config.SIDEBAR_WIDTH - 15, y))
        y += 8

        # Game State
        if self.game_state_text:
            gs_heading = self.font_md.render("Game State", True, config.COLOR_HEADING)
            self.surface.blit(gs_heading, (x, y))
            y += 20
            y = self._draw_wrapped_text(
                self.game_state_text, x, y,
                config.SIDEBAR_WIDTH - 30, 80, config.COLOR_ACCENT,
            )
            y += 6
            pygame.draw.line(self.surface, config.COLOR_BORDER, (x, y), (config.SIDEBAR_WIDTH - 15, y))
            y += 8

        # Reasoning
        heading = self.font_md.render("Reasoning", True, config.COLOR_HEADING)
        self.surface.blit(heading, (x, y))
        y += 22

        max_reasoning_height = 200
        y = self._draw_wrapped_text(
            self.reasoning or "(waiting for AI…)",
            x, y,
            config.SIDEBAR_WIDTH - 30,
            max_reasoning_height,
            config.COLOR_TEXT,
        )
        y += 12

        # Action queue
        heading2 = self.font_md.render("Action Queue", True, config.COLOR_HEADING)
        self.surface.blit(heading2, (x, y))
        y += 22

        if self.action_queue:
            queue_str = " → ".join(self.action_queue[:15])
            if len(self.action_queue) > 15:
                queue_str += " …"
        else:
            queue_str = "(empty)"
        queue_surf = self.font_sm.render(queue_str, True, config.COLOR_QUEUE)
        self.surface.blit(queue_surf, (x, y))
        y += 22

        # Nudge input box
        y += 10
        pygame.draw.line(self.surface, config.COLOR_BORDER, (x, y), (config.SIDEBAR_WIDTH - 15, y))
        y += 8
        nudge_label = self.font_md.render("Nudge (advice for AI)", True, config.COLOR_HEADING)
        self.surface.blit(nudge_label, (x, y))
        y += 22

        # Text input rectangle
        self._nudge_rect = pygame.Rect(x, y, config.SIDEBAR_WIDTH - 30, 26)
        box_color = config.COLOR_ACCENT if self.nudge_active else config.COLOR_BORDER
        pygame.draw.rect(self.surface, config.COLOR_BG, self._nudge_rect)
        pygame.draw.rect(self.surface, box_color, self._nudge_rect, width=1, border_radius=3)

        # Render text + blinking cursor
        display_text = self.nudge_text
        if self.nudge_active:
            self._nudge_cursor_timer = (self._nudge_cursor_timer + 1) % 60
            if self._nudge_cursor_timer < 35:
                display_text += "|"
        input_surf = self.font_sm.render(display_text, True, config.COLOR_TEXT)
        self.surface.blit(input_surf, (self._nudge_rect.x + 4, self._nudge_rect.y + 5))

        # Show pending nudge status
        if self.nudge_pending:
            pending_surf = self.font_sm.render(">> nudge queued, will send next think", True, config.COLOR_WARN)
            self.surface.blit(pending_surf, (x, self._nudge_rect.bottom + 4))

        # Pause label
        self.btn_pause.label = "RESUME" if self.paused else "PAUSE"
        self.btn_send.label = "SEND" if not self.nudge_pending else "QUEUED"
        for btn in self.buttons:
            btn.draw(self.surface, self.font_md)

    def _draw_game_screen(self, screen_surface: pygame.Surface) -> None:
        scaled = pygame.transform.scale(
            screen_surface, (config.SCALED_WIDTH, config.SCALED_HEIGHT)
        )
        dest_x = config.SIDEBAR_WIDTH
        dest_y = (self.height - config.SCALED_HEIGHT) // 2
        self.surface.blit(scaled, (dest_x, dest_y))

    def _draw_wrapped_text(
        self,
        text: str,
        x: int,
        y: int,
        max_width: int,
        max_height: int,
        color: Tuple[int, int, int],
    ) -> int:
        """Word-wrap *text* inside *max_width* px. Returns the new y."""
        chars_per_line = max(max_width // 8, 20)
        lines = textwrap.wrap(text, width=chars_per_line)
        for line in lines:
            if y > self.height - 80:
                break
            surf = self.font_sm.render(line, True, color)
            self.surface.blit(surf, (x, y))
            y += 18
        return y

    # ── button callbacks ─────────────────────────────────────────────────
    def _toggle_pause(self) -> None:
        self.paused = not self.paused

    def _request_step(self) -> None:
        if self.paused:
            self.step_requested = True

    def _send_nudge(self) -> None:
        text = self.nudge_text.strip()
        if text:
            self.nudge_pending = text
            self.nudge_text = ""
            self.nudge_active = False
