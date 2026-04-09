"""
QuizSolver — Live Screen-Watching Quiz Assistant
Main entry point with tkinter GUI.

Usage:
  1. python setup_regions.py   (first-time setup)
  2. python main.py            (run the assistant)
"""

import os
import sys
import time
import threading
import tkinter as tk
from tkinter import scrolledtext, ttk
from pathlib import Path
from datetime import datetime

from dotenv import load_dotenv

# Load .env before importing any module that reads env vars
load_dotenv(override=True)

from modules.capture import capture_region, get_region_from_env
from modules.ocr import extract_text, extract_question, extract_both
from modules.change_detector import ChangeDetector
from modules.llm_client import LLMClient
from modules.clicker import click_answer, ANSWER_TO_BUTTON
from modules.logger import Logger
from modules.db_lookup import DBLookup
from modules.overrides import lookup as override_lookup


# ---------------------------------------------------------------------------
# Colours and fonts
# ---------------------------------------------------------------------------
BG = "#1e1e2e"
FG = "#cdd6f4"
GREEN = "#a6e3a1"
RED = "#f38ba8"
YELLOW = "#f9e2af"
BLUE = "#89b4fa"
GRAY = "#585b70"
FONT_MONO = ("Courier New", 10)
FONT_UI = ("Segoe UI", 11)
FONT_TITLE = ("Segoe UI", 13, "bold")
FONT_ANSWER = ("Segoe UI", 22, "bold")


# ---------------------------------------------------------------------------
# Main application
# ---------------------------------------------------------------------------

class QuizSolverApp:

    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("QuizSolver — Driving Theory Assistant")
        self.root.configure(bg=BG)
        self.root.resizable(True, True)
        self.root.minsize(700, 550)

        self._running = False
        self._thread: threading.Thread | None = None
        self._stop_event = threading.Event()

        self._detector = ChangeDetector()
        self._logger = Logger()
        self._llm: LLMClient | None = None
        self._db = DBLookup()

        self._question_count = 0
        self._last_question_id: str = ""   # OCR question number e.g. "10716"
        self._last_click_time: float = 0.0  # for watchdog
        self._last_answer: str = "NEIN"    # for watchdog re-click

        self._build_ui()
        self._check_config()

    # ------------------------------------------------------------------
    # UI construction
    # ------------------------------------------------------------------

    def _build_ui(self):
        # Title bar
        title_frame = tk.Frame(self.root, bg=BG)
        title_frame.pack(fill=tk.X, padx=10, pady=(10, 0))
        tk.Label(
            title_frame, text="QuizSolver", font=FONT_TITLE,
            bg=BG, fg=BLUE
        ).pack(side=tk.LEFT)
        tk.Label(
            title_frame, text="Driving Theory Assistant",
            font=("Segoe UI", 10), bg=BG, fg=GRAY
        ).pack(side=tk.LEFT, padx=10)

        # Status bar
        status_frame = tk.Frame(self.root, bg=BG)
        status_frame.pack(fill=tk.X, padx=10, pady=5)

        self._status_var = tk.StringVar(value="Idle — press Start")
        tk.Label(
            status_frame, textvariable=self._status_var,
            font=FONT_UI, bg=BG, fg=YELLOW, anchor="w"
        ).pack(side=tk.LEFT, fill=tk.X, expand=True)

        self._count_var = tk.StringVar(value="Questions: 0")
        tk.Label(
            status_frame, textvariable=self._count_var,
            font=FONT_UI, bg=BG, fg=GRAY
        ).pack(side=tk.RIGHT)

        # Answer display
        answer_frame = tk.Frame(self.root, bg=BG, bd=1, relief=tk.SOLID)
        answer_frame.pack(fill=tk.X, padx=10, pady=5)

        self._answer_var = tk.StringVar(value="—")
        self._answer_label = tk.Label(
            answer_frame, textvariable=self._answer_var,
            font=FONT_ANSWER, bg=BG, fg=FG, width=8
        )
        self._answer_label.pack(side=tk.LEFT, padx=15, pady=8)

        self._confidence_var = tk.StringVar(value="")
        tk.Label(
            answer_frame, textvariable=self._confidence_var,
            font=("Segoe UI", 13), bg=BG, fg=GRAY
        ).pack(side=tk.LEFT)

        self._button_var = tk.StringVar(value="")
        tk.Label(
            answer_frame, textvariable=self._button_var,
            font=("Segoe UI", 11), bg=BG, fg=GRAY
        ).pack(side=tk.RIGHT, padx=15)

        # Question display
        q_frame = tk.Frame(self.root, bg=BG)
        q_frame.pack(fill=tk.X, padx=10, pady=(0, 5))
        tk.Label(q_frame, text="Last question:", font=("Segoe UI", 9), bg=BG, fg=GRAY).pack(anchor="w")
        self._question_var = tk.StringVar(value="(none yet)")
        tk.Label(
            q_frame, textvariable=self._question_var,
            font=FONT_UI, bg=BG, fg=FG, wraplength=680, justify="left", anchor="w"
        ).pack(fill=tk.X)

        # Separator
        ttk.Separator(self.root, orient="horizontal").pack(fill=tk.X, padx=10, pady=5)

        # Log area
        log_frame = tk.Frame(self.root, bg=BG)
        log_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=(0, 5))
        tk.Label(log_frame, text="Log:", font=("Segoe UI", 9), bg=BG, fg=GRAY).pack(anchor="w")

        self._log_text = scrolledtext.ScrolledText(
            log_frame, font=FONT_MONO, bg="#11111b", fg=FG,
            insertbackground=FG, wrap=tk.WORD, state=tk.DISABLED, height=12
        )
        self._log_text.pack(fill=tk.BOTH, expand=True)

        # Button row
        btn_frame = tk.Frame(self.root, bg=BG)
        btn_frame.pack(fill=tk.X, padx=10, pady=10)

        self._start_btn = tk.Button(
            btn_frame, text="▶  Start", font=FONT_UI,
            bg=GREEN, fg="#1e1e2e", activebackground="#89dceb",
            relief=tk.FLAT, padx=20, pady=6, command=self._start
        )
        self._start_btn.pack(side=tk.LEFT, padx=5)

        self._stop_btn = tk.Button(
            btn_frame, text="■  Stop", font=FONT_UI,
            bg=RED, fg="#1e1e2e", activebackground="#f5c2e7",
            relief=tk.FLAT, padx=20, pady=6, command=self._stop,
            state=tk.DISABLED
        )
        self._stop_btn.pack(side=tk.LEFT, padx=5)

        tk.Button(
            btn_frame, text="Open Log File", font=FONT_UI,
            bg=GRAY, fg=FG, activebackground=BLUE,
            relief=tk.FLAT, padx=12, pady=6, command=self._open_log
        ).pack(side=tk.LEFT, padx=5)

        tk.Button(
            btn_frame, text="Run Setup", font=FONT_UI,
            bg=GRAY, fg=FG, activebackground=YELLOW,
            relief=tk.FLAT, padx=12, pady=6, command=self._run_setup
        ).pack(side=tk.RIGHT, padx=5)

        # Auto-click toggle indicator
        auto_click = os.environ.get("AUTO_CLICK", "true").lower() in ("true", "1", "yes")
        ac_color = GREEN if auto_click else RED
        ac_text = "Auto-click: ON" if auto_click else "Auto-click: OFF"
        tk.Label(
            btn_frame, text=ac_text, font=("Segoe UI", 9),
            bg=BG, fg=ac_color
        ).pack(side=tk.RIGHT, padx=10)

    # ------------------------------------------------------------------
    # Config validation
    # ------------------------------------------------------------------

    def _check_config(self):
        warnings = []
        if not os.environ.get("ANTHROPIC_API_KEY"):
            warnings.append("ANTHROPIC_API_KEY is not set in .env")

        region = get_region_from_env()
        if region["left"] == 0 and region["top"] == 0 and region["width"] == 0:
            warnings.append("Screen region not configured — run Setup first")

        yes_x = int(os.environ.get("YES_X", 0))
        no_x = int(os.environ.get("NO_X", 0))
        if yes_x == 0 and no_x == 0:
            warnings.append("Button positions not configured — run Setup first")

        if warnings:
            self._log("\n".join(f"⚠  {w}" for w in warnings), color=YELLOW)
            self._status_var.set("Configuration incomplete — see log")

    # ------------------------------------------------------------------
    # Start / Stop
    # ------------------------------------------------------------------

    def _start(self):
        if self._running:
            return

        # Initialise LLM client (validates API key)
        try:
            self._llm = LLMClient()
        except ValueError as e:
            self._log(f"ERROR: {e}", color=RED)
            self._status_var.set(f"Error: {e}")
            return

        self._running = True
        self._stop_event.clear()
        self._detector.reset()

        self._start_btn.config(state=tk.DISABLED)
        self._stop_btn.config(state=tk.NORMAL)
        self._status_var.set("Running…")
        self._log("─" * 50)
        self._log("Session started — window minimized to avoid screenshot overlap", color=GREEN)

        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

        # Minimize after a short delay so the user sees the "running" state briefly
        self.root.after(1500, self.root.iconify)

    def _stop(self):
        if not self._running:
            return
        self._stop_event.set()
        self._running = False
        self._start_btn.config(state=tk.NORMAL)
        self._stop_btn.config(state=tk.DISABLED)
        self._status_var.set("Stopped")
        self._log("Session stopped", color=RED)
        # Restore window when stopped
        self.root.deiconify()
        self.root.lift()

    # ------------------------------------------------------------------
    # Main loop (runs in background thread)
    # ------------------------------------------------------------------

    def _loop(self):
        poll_interval = float(os.environ.get("POLL_INTERVAL", 1.0))
        watchdog_secs = float(os.environ.get("WATCHDOG_SECS", 12.0))

        while not self._stop_event.is_set():
            try:
                self._tick(watchdog_secs)
            except Exception as exc:
                self._log(f"Loop error: {exc}", color=RED)

            self._stop_event.wait(timeout=poll_interval)

    @staticmethod
    def _extract_question_id(raw_text: str) -> str:
        """Extract the quiz question number e.g. '(10716)' → '10716'."""
        import re
        m = re.search(r'\((\d{4,6})\)', raw_text)
        return m.group(1) if m else ""

    def _tick(self, watchdog_secs: float = 12.0):
        import time as _time

        # 1. Capture screen region
        try:
            img = capture_region()
        except Exception as exc:
            self._log(f"Capture error: {exc}", color=RED)
            return

        # 2. OCR — extract Italian and German portions
        raw_text = extract_text(img)
        if not raw_text:
            return
        italian_text, question = extract_both(raw_text)
        if not question:
            question = italian_text  # fallback: use whatever we got
        if not question:
            return

        # 3a. ID-based change detection (primary — reliable even with garbled OCR)
        question_id = self._extract_question_id(raw_text)
        if question_id:
            if question_id == self._last_question_id:
                # Same question — check watchdog: if stuck too long, force-click to advance
                if (self._last_click_time > 0 and
                        _time.monotonic() - self._last_click_time > watchdog_secs):
                    self._log("  [watchdog] stuck — re-clicking last answer to advance", color=YELLOW)
                    try:
                        click_answer(self._last_answer)
                    except Exception:
                        pass
                    self._last_click_time = _time.monotonic()
                return
            self._last_question_id = question_id
        else:
            # 3b. Fallback: text-similarity change detection
            if not self._detector.is_new_question(question):
                return

        # New question detected
        self._question_count += 1

        # Auto-stop when MAX_QUESTIONS limit is reached
        max_q = int(os.environ.get("MAX_QUESTIONS", 0))
        if max_q > 0 and self._question_count > max_q:
            self._log(f"Reached {max_q} questions — stopping.", color=YELLOW)
            self.root.after(0, self._stop)  # _stop() also restores window
            return

        self._log(f"\n[Q{self._question_count}] {question}", color=BLUE)
        self._update_question_display(question)

        # 4a. Manual override (highest priority — known corrections)
        override = override_lookup(question)
        if override:
            answer, confidence = override
            raw_response = f"[OVERRIDE] {answer} {confidence}"
            source = "OVERRIDE"
        else:
            # 4b. DB lookup on OCR Italian text (fast, no API call)
            db_result = self._db.lookup(italian_text) if italian_text else None

            if not db_result:
                # 4c. LLM extracts clean Italian text → DB lookup
                self._status_var_set("Reading question…")
                clean_italian = self._llm.extract_italian(img)
                if clean_italian:
                    db_result = self._db.lookup(clean_italian)
                    if db_result:
                        self._log(f"  [DB+LLM] {clean_italian[:80]}", color=GRAY)

            if db_result:
                answer, confidence = db_result
                raw_response = f"[DB] {answer} {confidence}"
                source = "DB"
            else:
                # 4d. Last resort: ask LLM directly for T/F
                self._status_var_set("Asking LLM…")
                llm_answer = self._llm.ask(question, screenshot=img)
                answer = llm_answer.answer
                confidence = llm_answer.confidence
                raw_response = llm_answer.raw_response
                source = "LLM"

        # 5. Click
        import time as _time
        self._last_answer = answer
        try:
            button_clicked = click_answer(answer)
            self._last_click_time = _time.monotonic()
        except Exception as exc:
            self._log(f"Click error: {exc}", color=RED)
            button_clicked = "ERROR"

        # 6. Log
        record = self._logger.log(
            question=question,
            answer=answer,
            confidence=confidence,
            button_clicked=button_clicked,
            raw_llm_response=raw_response,
        )

        # 7. Update UI
        self._update_answer_display(answer, confidence, button_clicked)
        conf_color = {"HIGH": GREEN, "MEDIUM": YELLOW, "LOW": RED}.get(confidence, FG)
        self._log(
            f"  → {answer} ({confidence}) [{source}] → clicked: {button_clicked}",
            color=conf_color
        )
        if source == "LLM":
            self._log(f"  [raw] {raw_response!r}", color=GRAY)
        self._count_var_set(f"Questions: {self._question_count}")
        self._status_var_set("Running…")

    # ------------------------------------------------------------------
    # Thread-safe UI helpers
    # ------------------------------------------------------------------

    def _log(self, msg: str, color: str | None = None):
        def _do():
            self._log_text.config(state=tk.NORMAL)
            timestamp = datetime.now().strftime("%H:%M:%S")
            line = f"[{timestamp}] {msg}\n"
            tag = color or FG
            self._log_text.tag_configure(tag, foreground=tag)
            self._log_text.insert(tk.END, line, tag)
            self._log_text.see(tk.END)
            self._log_text.config(state=tk.DISABLED)
        self.root.after(0, _do)

    def _status_var_set(self, val: str):
        self.root.after(0, lambda: self._status_var.set(val))

    def _count_var_set(self, val: str):
        self.root.after(0, lambda: self._count_var.set(val))

    def _update_question_display(self, text: str):
        truncated = text[:120] + ("…" if len(text) > 120 else "")
        self.root.after(0, lambda: self._question_var.set(truncated))

    def _update_answer_display(self, answer: str, confidence: str, button: str):
        color = GREEN if answer == "JA" else RED
        conf_color = {"HIGH": GREEN, "MEDIUM": YELLOW, "LOW": RED}.get(confidence, FG)

        def _do():
            self._answer_var.set(answer)
            self._answer_label.config(fg=color)
            self._confidence_var.set(f"  {confidence}")
            self._button_var.set(f"→ {button}")
        self.root.after(0, _do)

    # ------------------------------------------------------------------
    # Utility actions
    # ------------------------------------------------------------------

    def _open_log(self):
        log_path = os.path.abspath(os.environ.get("LOG_FILE", "quiz_log.jsonl"))
        if not Path(log_path).exists():
            self._log("No log file yet.", color=YELLOW)
            return
        import subprocess
        subprocess.Popen(["notepad.exe", log_path])

    def _run_setup(self):
        import subprocess
        self._log("Launching setup_regions.py…", color=YELLOW)
        subprocess.Popen([sys.executable, "setup_regions.py"])


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main():
    root = tk.Tk()
    app = QuizSolverApp(root)

    def on_close():
        if app._running:
            app._stop()
        root.destroy()

    root.protocol("WM_DELETE_WINDOW", on_close)
    root.mainloop()


if __name__ == "__main__":
    main()
