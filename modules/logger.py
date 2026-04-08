"""JSONL logger for processed quiz questions and answers."""

import json
import os
from datetime import datetime, timezone


class Logger:
    """
    Appends one JSON record per line to a .jsonl log file.

    Each record contains:
      - timestamp (ISO 8601 UTC)
      - question (OCR-extracted text)
      - answer ("JA" or "NEIN")
      - confidence ("HIGH", "MEDIUM", "LOW")
      - button_clicked (Italian label: "Vero", "Falso", or "SKIPPED")
      - raw_llm_response (raw model output for debugging)
    """

    def __init__(self, path: str | None = None):
        self.path = path or os.environ.get("LOG_FILE", "quiz_log.jsonl")

    def log(
        self,
        question: str,
        answer: str,
        confidence: str,
        button_clicked: str,
        raw_llm_response: str = "",
    ) -> dict:
        """
        Append a log entry and return the record dict.
        Creates the file if it doesn't exist.
        """
        record = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "question": question,
            "answer": answer,
            "confidence": confidence,
            "button_clicked": button_clicked,
            "raw_llm_response": raw_llm_response,
        }
        try:
            with open(self.path, "a", encoding="utf-8") as f:
                f.write(json.dumps(record, ensure_ascii=False) + "\n")
        except OSError as exc:
            print(f"[Logger] Failed to write log: {exc}")
        return record

    def recent_entries(self, n: int = 50) -> list[dict]:
        """Return the last n log entries (for display in GUI)."""
        if not os.path.exists(self.path):
            return []
        entries = []
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if line:
                        try:
                            entries.append(json.loads(line))
                        except json.JSONDecodeError:
                            pass
        except OSError:
            pass
        return entries[-n:]
