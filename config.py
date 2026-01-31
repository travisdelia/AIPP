"""
config.py — Constants and configuration for the LLM Game Agent.
"""

import os

# ── ROM ──────────────────────────────────────────────────────────────────────
ROM_PATH: str = os.environ.get("ROM_PATH", "Pokemon_yellow.gb")

# ── LLM API ──────────────────────────────────────────────────────────────────
def _load_api_key() -> str:
    """Load API key from env var first, then fall back to ./secret file."""
    key = os.environ.get("OPENAI_API_KEY", "")
    if key:
        return key.strip()
    secret_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "secret")
    if os.path.isfile(secret_path):
        with open(secret_path, "r", encoding="utf-8") as f:
            return f.read().strip()
    return ""

API_KEY: str = _load_api_key()
API_BASE_URL: str = os.environ.get("API_BASE_URL", "https://api.openai.com/v1")
MODEL: str = os.environ.get("LLM_MODEL", "gpt-4o")

# ── Emulator / Display ──────────────────────────────────────────────────────
GB_WIDTH: int = 160
GB_HEIGHT: int = 144
SCREEN_SCALE: int = 3
SCALED_WIDTH: int = GB_WIDTH * SCREEN_SCALE   # 480
SCALED_HEIGHT: int = GB_HEIGHT * SCREEN_SCALE  # 432

# ── Dashboard layout ────────────────────────────────────────────────────────
SIDEBAR_WIDTH: int = 400
WINDOW_WIDTH: int = SIDEBAR_WIDTH + SCALED_WIDTH   # 880
WINDOW_HEIGHT: int = SCALED_HEIGHT                  # 432 (minimum)
FPS: int = 60

# ── Action execution ────────────────────────────────────────────────────────
BUTTON_HOLD_FRAMES: int = 10        # frames to hold a button press
CHECKSUM_DIFF_THRESHOLD: float = 0.30  # 30 % pixel-change triggers re-think

# ── Agent history depth ─────────────────────────────────────────────────────
MAX_HISTORY: int = 10

# ── Color palette (dark theme) ──────────────────────────────────────────────
COLOR_BG: tuple = (18, 18, 24)
COLOR_SIDEBAR: tuple = (24, 24, 32)
COLOR_TEXT: tuple = (200, 200, 210)
COLOR_ACCENT: tuple = (80, 200, 120)
COLOR_WARN: tuple = (255, 180, 60)
COLOR_BTN: tuple = (50, 50, 65)
COLOR_BTN_HOVER: tuple = (70, 70, 90)
COLOR_BTN_TEXT: tuple = (220, 220, 230)
COLOR_HEADING: tuple = (120, 180, 255)
COLOR_QUEUE: tuple = (180, 140, 255)
COLOR_BORDER: tuple = (55, 55, 70)
