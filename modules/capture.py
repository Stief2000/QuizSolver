"""Screen region capture using mss (fast, Windows-compatible)."""

import mss
import mss.tools
from PIL import Image
import io
import os


def get_region_from_env() -> dict:
    """Load region coordinates from environment variables."""
    return {
        "left": int(os.environ.get("REGION_X", 0)),
        "top": int(os.environ.get("REGION_Y", 0)),
        "width": int(os.environ.get("REGION_W", 800)),
        "height": int(os.environ.get("REGION_H", 200)),
    }


def capture_region(region: dict | None = None) -> Image.Image:
    """
    Capture a screen region and return a PIL Image.

    Args:
        region: dict with keys left, top, width, height.
                If None, reads from environment variables.

    Returns:
        PIL Image of the captured region.
    """
    if region is None:
        region = get_region_from_env()

    with mss.mss() as sct:
        # mss uses 'left', 'top', 'width', 'height'
        screenshot = sct.grab(region)
        # Convert mss screenshot to PIL Image via raw bytes
        img = Image.frombytes("RGB", screenshot.size, screenshot.bgra, "raw", "BGRX")
    return img
