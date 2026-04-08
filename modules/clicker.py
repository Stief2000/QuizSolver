"""Auto-clicker: clicks the correct answer button based on LLM response."""

import os
import time
import pyautogui

# Disable pyautogui's fail-safe corner detection interference with logging
pyautogui.FAILSAFE = True  # Keep enabled — move mouse to top-left to abort


# Map internal answer to Italian button label
ANSWER_TO_BUTTON = {
    "JA": "Vero",
    "NEIN": "Falso",
}


def _load_coords() -> dict[str, tuple[int, int]]:
    """Load YES and NO button coordinates from environment."""
    return {
        "JA": (
            int(os.environ.get("YES_X", 0)),
            int(os.environ.get("YES_Y", 0)),
        ),
        "NEIN": (
            int(os.environ.get("NO_X", 0)),
            int(os.environ.get("NO_Y", 0)),
        ),
    }


def click_answer(answer: str) -> str:
    """
    Click the button corresponding to the given answer.

    Args:
        answer: "JA" or "NEIN"

    Returns:
        The Italian button label that was clicked (e.g. "Vero", "Falso"),
        or "SKIPPED" if AUTO_CLICK is disabled or coordinates are unset.
    """
    auto_click = os.environ.get("AUTO_CLICK", "true").lower() in ("true", "1", "yes")
    if not auto_click:
        print("[Clicker] AUTO_CLICK is disabled — skipping click.")
        return "SKIPPED"

    coords = _load_coords()
    answer_upper = answer.upper()

    if answer_upper not in coords:
        print(f"[Clicker] Unknown answer: {answer!r} — skipping click.")
        return "SKIPPED"

    x, y = coords[answer_upper]
    if x == 0 and y == 0:
        print(f"[Clicker] Coordinates for {answer_upper} are (0, 0) — run setup_regions.py first.")
        return "SKIPPED"

    pause = float(os.environ.get("CLICK_PAUSE", 0.3))
    time.sleep(pause)

    try:
        pyautogui.moveTo(x, y, duration=0.05)
        time.sleep(0.05)
        pyautogui.click(x, y)
        button_label = ANSWER_TO_BUTTON.get(answer_upper, answer_upper)
        print(f"[Clicker] Clicked {button_label} at ({x}, {y})")
        return button_label
    except pyautogui.FailSafeException:
        print("[Clicker] Fail-safe triggered (mouse at corner) — stopping click.")
        raise
    except Exception as exc:
        print(f"[Clicker] Click failed: {exc}")
        return "ERROR"
