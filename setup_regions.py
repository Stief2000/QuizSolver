"""
Interactive setup wizard for QuizSolver.

Run this script ONCE before running main.py.
It will guide you through:
  1. Selecting the question text region on screen (drag to draw a rectangle)
  2. Clicking on the "Vero" (True/JA) button
  3. Clicking on the "Falso" (False/NEIN) button

Results are saved to .env.
"""

import os
import sys
import tkinter as tk
from tkinter import messagebox
import threading
import time
from pathlib import Path
from pynput import mouse as pynput_mouse

ENV_FILE = Path(".env")


# ---------------------------------------------------------------------------
# .env helpers
# ---------------------------------------------------------------------------

def load_env_lines() -> list[str]:
    if ENV_FILE.exists():
        return ENV_FILE.read_text(encoding="utf-8").splitlines()
    return []


def save_env_values(updates: dict[str, str]):
    """Update or add key=value pairs in .env without clobbering unrelated keys."""
    lines = load_env_lines()
    existing_keys = {}
    for i, line in enumerate(lines):
        stripped = line.strip()
        if stripped and not stripped.startswith("#") and "=" in stripped:
            key = stripped.split("=", 1)[0].strip()
            existing_keys[key] = i

    for key, value in updates.items():
        new_line = f"{key}={value}"
        if key in existing_keys:
            lines[existing_keys[key]] = new_line
        else:
            lines.append(new_line)

    ENV_FILE.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"[Setup] Saved to {ENV_FILE}: {updates}")


# ---------------------------------------------------------------------------
# Region selector (drag overlay)
# ---------------------------------------------------------------------------

class RegionSelector:
    """
    Full-screen transparent overlay window.
    User drags to select a rectangle.
    Returns (x, y, width, height) in screen coordinates.
    """

    def __init__(self):
        self.result: tuple[int, int, int, int] | None = None
        self._start_x = 0
        self._start_y = 0
        self._rect_id = None

    def select(self) -> tuple[int, int, int, int] | None:
        root = tk.Tk()
        root.title("QuizSolver Region Selector")
        root.attributes("-fullscreen", True)
        root.attributes("-alpha", 0.25)
        root.attributes("-topmost", True)
        root.configure(bg="blue")
        root.config(cursor="crosshair")

        canvas = tk.Canvas(root, bg="blue", highlightthickness=0)
        canvas.pack(fill=tk.BOTH, expand=True)

        label = tk.Label(
            root,
            text="Drag to select the QUESTION TEXT region, then release.",
            font=("Arial", 18, "bold"),
            bg="blue",
            fg="white",
        )
        label.place(relx=0.5, rely=0.05, anchor="center")

        def on_press(event):
            self._start_x = event.x_root
            self._start_y = event.y_root
            if self._rect_id:
                canvas.delete(self._rect_id)

        def on_drag(event):
            if self._rect_id:
                canvas.delete(self._rect_id)
            # Convert root coords to canvas coords
            cx = event.x_root - root.winfo_x()
            cy = event.y_root - root.winfo_y()
            sx = self._start_x - root.winfo_x()
            sy = self._start_y - root.winfo_y()
            self._rect_id = canvas.create_rectangle(
                sx, sy, cx, cy, outline="red", width=3, fill="yellow", stipple="gray25"
            )

        def on_release(event):
            x1 = min(self._start_x, event.x_root)
            y1 = min(self._start_y, event.y_root)
            x2 = max(self._start_x, event.x_root)
            y2 = max(self._start_y, event.y_root)
            w = x2 - x1
            h = y2 - y1
            if w > 10 and h > 10:
                self.result = (x1, y1, w, h)
                root.destroy()
            else:
                label.config(text="Too small — drag a larger area!")

        canvas.bind("<ButtonPress-1>", on_press)
        canvas.bind("<B1-Motion>", on_drag)
        canvas.bind("<ButtonRelease-1>", on_release)

        root.mainloop()
        return self.result


# ---------------------------------------------------------------------------
# Single-click capture (for button positions)
# ---------------------------------------------------------------------------

class ClickCapture:
    """
    Shows an instruction window and waits for the user to click
    anywhere on the screen (captured via pynput).
    Returns (x, y) in screen coordinates.
    """

    def __init__(self, instruction: str):
        self.instruction = instruction
        self.result: tuple[int, int] | None = None
        self._done = threading.Event()

    def _show_instruction(self):
        root = tk.Tk()
        root.title("QuizSolver Setup")
        root.attributes("-topmost", True)
        root.resizable(False, False)

        tk.Label(
            root,
            text=self.instruction,
            font=("Arial", 14),
            wraplength=500,
            padx=20,
            pady=20,
        ).pack()

        tk.Label(
            root,
            text="(Click the button on the quiz page — this window will close automatically)",
            font=("Arial", 10),
            fg="gray",
            padx=20,
            pady=5,
        ).pack()

        def check_done():
            if self._done.is_set():
                root.destroy()
            else:
                root.after(100, check_done)

        root.after(100, check_done)
        root.mainloop()

    def capture(self) -> tuple[int, int] | None:
        # Start instruction window in a thread
        t = threading.Thread(target=self._show_instruction, daemon=True)
        t.start()

        # Wait for click via pynput
        captured = []

        def on_click(x, y, button, pressed):
            if pressed and button == pynput_mouse.Button.left:
                captured.append((x, y))
                self._done.set()
                return False  # Stop listener

        with pynput_mouse.Listener(on_click=on_click) as listener:
            listener.join(timeout=60)  # 60s timeout

        t.join(timeout=2)

        if captured:
            self.result = captured[0]
        return self.result


# ---------------------------------------------------------------------------
# Main setup flow
# ---------------------------------------------------------------------------

def run_setup():
    print("=" * 60)
    print("  QuizSolver — Region & Button Setup")
    print("=" * 60)
    print()
    print("STEP 1: Select the question text region.")
    print("  → A blue overlay will appear. Drag over the question area.")
    print()
    input("  Press ENTER when the quiz page is visible and ready...")

    # Step 1: Select question region
    selector = RegionSelector()
    region = selector.select()

    if not region:
        print("ERROR: No region selected. Exiting.")
        sys.exit(1)

    x, y, w, h = region
    print(f"  Region captured: x={x}, y={y}, w={w}, h={h}")
    save_env_values({
        "REGION_X": str(x),
        "REGION_Y": str(y),
        "REGION_W": str(w),
        "REGION_H": str(h),
    })

    time.sleep(0.5)

    # Step 2: Capture Vero (YES) button position
    print()
    print("STEP 2: Click on the 'Vero' (True / JA) button on the quiz page.")
    capturer = ClickCapture(
        "Click on the 'Vero' (True / JA) button on the quiz page.\n\n"
        "Make sure the quiz is open and you can see the Vero button."
    )
    yes_pos = capturer.capture()

    if not yes_pos:
        print("ERROR: Timed out waiting for Vero click. Exiting.")
        sys.exit(1)

    print(f"  Vero button: x={yes_pos[0]}, y={yes_pos[1]}")
    save_env_values({
        "YES_X": str(yes_pos[0]),
        "YES_Y": str(yes_pos[1]),
    })

    time.sleep(0.5)

    # Step 3: Capture Falso (NO) button position
    print()
    print("STEP 3: Click on the 'Falso' (False / NEIN) button on the quiz page.")
    capturer2 = ClickCapture(
        "Click on the 'Falso' (False / NEIN) button on the quiz page.\n\n"
        "Make sure the quiz is open and you can see the Falso button."
    )
    no_pos = capturer2.capture()

    if not no_pos:
        print("ERROR: Timed out waiting for Falso click. Exiting.")
        sys.exit(1)

    print(f"  Falso button: x={no_pos[0]}, y={no_pos[1]}")
    save_env_values({
        "NO_X": str(no_pos[0]),
        "NO_Y": str(no_pos[1]),
    })

    print()
    print("=" * 60)
    print("  Setup complete! .env has been updated.")
    print("  You can now run: python main.py")
    print("=" * 60)

    # Show summary
    root = tk.Tk()
    root.title("Setup Complete")
    root.attributes("-topmost", True)
    msg = (
        f"Setup complete!\n\n"
        f"Question region: x={x}, y={y}, w={w}, h={h}\n"
        f"Vero button:     ({yes_pos[0]}, {yes_pos[1]})\n"
        f"Falso button:    ({no_pos[0]}, {no_pos[1]})\n\n"
        "You can now run: python main.py"
    )
    tk.Label(root, text=msg, font=("Arial", 12), padx=20, pady=20, justify="left").pack()
    tk.Button(root, text="Close", command=root.destroy, font=("Arial", 12), padx=10).pack(pady=10)
    root.mainloop()


if __name__ == "__main__":
    # Load .env if it exists (for any pre-existing config)
    from dotenv import load_dotenv
    load_dotenv(override=False)
    run_setup()
