"""
main.py — Entry point: orchestrates PyBoy, the AI agent, and the PyGame dashboard.

Threading model
───────────────
  Main thread   — PyGame event loop @ 60 FPS, renders dashboard, executes
                  button presses on the emulator.
  Worker thread — Fires when the action queue is empty (and not paused).
                  Captures the current screen, calls the LLM, and pushes
                  the result into a thread-safe queue.
"""

from __future__ import annotations

import logging
import queue
import sys
import threading
import time
from collections import deque
from typing import Optional

import numpy as np
import pygame
from pyboy import PyBoy

import config
from agent import GameAgent, ThoughtAction, NAME_SCREEN_REMINDER
from gui import Dashboard
from utils import (
    checksums_differ,
    detect_name_entry_screen,
    image_checksum,
    numpy_screen_to_pil,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
log = logging.getLogger(__name__)

# ── PyBoy button name → WindowEvent mapping ─────────────────────────────────
# PyBoy exposes button helpers directly on the instance.
BUTTON_MAP = {
    "UP":     "up",
    "DOWN":   "down",
    "LEFT":   "left",
    "RIGHT":  "right",
    "A":      "a",
    "B":      "b",
    "START":  "start",
    "SELECT": "select",
}


def _press_button(pyboy: PyBoy, name: str) -> None:
    """Press a button using PyBoy's built-in helpers."""
    attr = BUTTON_MAP.get(name)
    if attr is None:
        log.warning("Unknown button: %s", name)
        return
    getattr(pyboy, f"button_press")(attr)


def _release_button(pyboy: PyBoy, name: str) -> None:
    attr = BUTTON_MAP.get(name)
    if attr is None:
        return
    getattr(pyboy, f"button_release")(attr)


# ── Worker: runs LLM call off the main thread ───────────────────────────────

def _ai_worker(
    agent: GameAgent,
    screen_image,
    result_queue: queue.Queue,
    nudge: Optional[str] = None,
    skip_history: bool = False,
) -> None:
    """Called in a daemon thread.  Puts a ThoughtAction into *result_queue*."""
    try:
        thought = agent.get_plan(
            screen_image, nudge=nudge, skip_history=skip_history
        )
        result_queue.put(thought)
    except Exception as exc:
        log.exception("AI worker failed")
        # Push a safe fallback so the main loop doesn't stall
        result_queue.put(ThoughtAction(reasoning=f"[error] {exc}", plan=["A"]))


# ── Main loop ────────────────────────────────────────────────────────────────

def main() -> None:
    # -- Emulator ---------------------------------------------------------
    log.info("Loading ROM: %s", config.ROM_PATH)
    pyboy = PyBoy(config.ROM_PATH, window="null", cgb=True)
    pyboy.set_emulation_speed(0)  # uncapped — we control pacing

    # -- Agent ------------------------------------------------------------
    agent = GameAgent()

    # -- Dashboard --------------------------------------------------------
    dashboard = Dashboard()
    dashboard.set_status("Running")

    # -- State ------------------------------------------------------------
    action_queue: deque[str] = deque()
    current_button: Optional[str] = None
    hold_counter: int = 0
    plan_checksum: Optional[np.ndarray] = None
    name_screen_active: bool = False  # when True, cap plans to 1 action

    ai_result_queue: queue.Queue[ThoughtAction] = queue.Queue()
    ai_busy = threading.Event()  # set while the worker thread is active
    last_error_time: float = 0.0  # cooldown after API errors
    ERROR_COOLDOWN: float = 10.0  # seconds to wait before retrying after error

    running = True

    while running:
        # 1) PyGame events
        running = dashboard.process_events()
        if not running:
            break

        # 2) Check for AI results coming back
        try:
            thought: ThoughtAction = ai_result_queue.get_nowait()
            ai_busy.clear()

            # Detect error responses and apply cooldown
            if thought.reasoning.startswith("[error]"):
                last_error_time = time.monotonic()
                dashboard.set_reasoning(thought.reasoning)
                dashboard.set_status(
                    f"API error — retrying in {ERROR_COOLDOWN:.0f}s…"
                )
            else:
                action_queue.clear()
                action_queue.extend(thought.plan)
                dashboard.set_reasoning(thought.reasoning)
                dashboard.set_action_queue(list(action_queue))
                dashboard.set_status("Executing plan")
                # Update game state display
                gs = thought.game_state or agent.game_state
                dashboard.set_game_state(
                    f"Loc: {gs.current_location} | "
                    f"Goal: {gs.current_objective} | "
                    f"Party: {', '.join(gs.party_pokemon) if gs.party_pokemon else '?'}"
                )
                # Record checksum at the moment the plan was made
                screen_pil = numpy_screen_to_pil(pyboy.screen.ndarray)
                plan_checksum = image_checksum(screen_pil)
        except queue.Empty:
            pass

        # 3) Decide whether the agent should think
        cooled_down = (time.monotonic() - last_error_time) >= ERROR_COOLDOWN
        should_think = (
            len(action_queue) == 0
            and current_button is None
            and not ai_busy.is_set()
            and not dashboard.paused
            and cooled_down
        )
        # Also allow a STEP while paused to trigger one think cycle
        if dashboard.paused and dashboard.consume_step() and not ai_busy.is_set():
            should_think = True

        # Also force a re-think immediately when a nudge is pending
        nudge = dashboard.consume_nudge()
        if nudge and not ai_busy.is_set():
            should_think = True
            action_queue.clear()
            dashboard.set_action_queue([])

        if should_think:
            ai_busy.set()
            screen_pil = numpy_screen_to_pil(pyboy.screen.ndarray)

            # Auto-detect name entry keyboard and inject reminder
            if detect_name_entry_screen(screen_pil):
                name_screen_active = True
                auto_hint = NAME_SCREEN_REMINDER
                if nudge:
                    nudge = f"{nudge}\n\n{auto_hint}"
                else:
                    nudge = auto_hint
                dashboard.set_status("Thinking (name screen)…")
            else:
                name_screen_active = False
                status_msg = "Thinking (with nudge)…" if nudge else "Thinking…"
                dashboard.set_status(status_msg)
            t = threading.Thread(
                target=_ai_worker,
                args=(agent, screen_pil, ai_result_queue, nudge,
                      name_screen_active),
                daemon=True,
            )
            t.start()

        # 4) Execute actions (only when not paused, or on step)
        can_act = not dashboard.paused or dashboard.consume_step()

        if can_act:
            # --- Currently holding a button ---
            if current_button is not None:
                hold_counter -= 1
                if hold_counter <= 0:
                    _release_button(pyboy, current_button)
                    current_button = None
            # --- Pop next action from queue ---
            elif action_queue:
                # Visual interrupt: screen changed drastically → re-think
                screen_pil = numpy_screen_to_pil(pyboy.screen.ndarray)
                current_checksum = image_checksum(screen_pil)
                if checksums_differ(
                    plan_checksum,
                    current_checksum,
                    config.CHECKSUM_DIFF_THRESHOLD,
                ):
                    log.info("Screen changed significantly — clearing queue, re-thinking.")
                    action_queue.clear()
                    dashboard.set_action_queue([])
                    dashboard.set_status("Screen changed — re-thinking…")
                else:
                    next_action = action_queue.popleft()
                    _press_button(pyboy, next_action)
                    current_button = next_action
                    hold_counter = config.BUTTON_HOLD_FRAMES
                    dashboard.set_action_queue(list(action_queue))

            # Tick emulator
            pyboy.tick()

        # 5) Render dashboard
        gb_array = pyboy.screen.ndarray
        # Convert numpy (H, W, 4-or-3) → PyGame surface
        if gb_array.shape[2] == 4:
            gb_array = gb_array[:, :, :3]
        gb_surface = pygame.surfarray.make_surface(
            np.transpose(gb_array, (1, 0, 2))
        )
        dashboard.render(gb_surface)

    # -- Cleanup ----------------------------------------------------------
    pyboy.stop()
    pygame.quit()
    log.info("Bye.")


if __name__ == "__main__":
    main()
