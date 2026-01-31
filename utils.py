"""
utils.py — Helper functions: image encoding, checksums, misc.
"""

from __future__ import annotations

import base64
import io
import random
from typing import List, Optional, Tuple

import numpy as np
from PIL import Image


def pil_to_base64(image: Image.Image, fmt: str = "PNG") -> str:
    """Encode a PIL Image to a base-64 string (no data-URI prefix)."""
    buf = io.BytesIO()
    image.save(buf, format=fmt)
    return base64.b64encode(buf.getvalue()).decode("utf-8")


def pil_to_data_uri(
    image: Image.Image, fmt: str = "PNG", upscale: int = 4
) -> str:
    """Encode a PIL Image to a full data-URI suitable for the OpenAI API.

    *upscale* multiplies the resolution (nearest-neighbor) so the vision
    model can read small pixel-art text more easily.  The Game Boy native
    resolution is only 160×144; at 4× it becomes 640×576.
    """
    if upscale > 1:
        w, h = image.size
        image = image.resize(
            (w * upscale, h * upscale), Image.NEAREST
        )
    b64 = pil_to_base64(image, fmt)
    mime = "image/png" if fmt.upper() == "PNG" else "image/jpeg"
    return f"data:{mime};base64,{b64}"


def image_checksum(image: Image.Image) -> np.ndarray:
    """
    Return a small fingerprint of the image: a down-sampled 16×16 grayscale
    array.  Used for fast screen-change detection.
    """
    small = image.resize((16, 16)).convert("L")
    return np.asarray(small, dtype=np.float32) / 255.0


def checksums_differ(
    a: Optional[np.ndarray],
    b: Optional[np.ndarray],
    threshold: float = 0.30,
) -> bool:
    """
    Compare two fingerprint arrays.  Returns True when more than *threshold*
    fraction of the pixels changed significantly (> 0.15 per-pixel delta).
    """
    if a is None or b is None:
        return False
    diff = np.abs(a - b)
    changed_fraction = float(np.mean(diff > 0.15))
    return changed_fraction > threshold


def numpy_screen_to_pil(screen_array: np.ndarray) -> Image.Image:
    """Convert a (H, W, 3|4) uint8 numpy array from PyBoy to a PIL Image."""
    if screen_array.ndim == 3 and screen_array.shape[2] == 4:
        # RGBA → RGB
        screen_array = screen_array[:, :, :3]
    return Image.fromarray(screen_array, "RGB")


def detect_name_entry_screen(image: Image.Image) -> bool:
    """
    Detect the Pokémon name entry keyboard screen.

    The name screen has a very distinctive thick-bordered rectangle containing
    a grid of letters.  We detect it by looking for:
      1. Two nearly-full-width dark horizontal lines (top & bottom borders of
         the grid box) in the middle/lower portion of the screen.
      2. Two dark vertical lines (left & right borders) spanning that region.
      3. High column periodicity inside the box (evenly spaced letters).

    This is much more specific than dialogue boxes, which have no such border.
    """
    img = image.resize((160, 144)).convert("L")
    arr = np.asarray(img, dtype=np.float32)

    # -- Step 1: find dark horizontal border lines in y=30..130 -----------
    # A border line is a row where most pixels (across x=5..155) are dark.
    scan = arr[30:130, 5:155]  # region where the grid box lives
    row_means = np.mean(scan, axis=1)  # mean brightness per row
    dark_threshold = 80.0  # border lines are very dark
    dark_rows = np.where(row_means < dark_threshold)[0]

    if len(dark_rows) < 2:
        return False  # need at least a top and bottom border line

    # The top border and bottom border should be separated by 50-90 px
    border_top = dark_rows[0]
    border_bot = dark_rows[-1]
    span = border_bot - border_top
    if span < 45 or span > 95:
        return False

    # -- Step 2: column periodicity inside the grid -----------------------
    grid_y_start = 30 + border_top
    grid_y_end = 30 + border_bot
    inner = arr[grid_y_start + 4:grid_y_end - 4, 12:148]
    col_means = np.mean(inner, axis=0)
    col_diff = np.abs(np.diff(col_means))
    transitions = int(np.sum(col_diff > 8))

    # The letter grid creates many column transitions; dialogue boxes do not
    return transitions >= 15
