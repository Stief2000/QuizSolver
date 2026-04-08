"""Detect when a new question has appeared based on text hash and similarity."""

import hashlib
import time
from difflib import SequenceMatcher
import os


class ChangeDetector:
    """
    Tracks the last seen question text and determines if a new question has appeared.

    Logic:
    1. Ignore empty text or text shorter than MIN_QUESTION_LEN.
    2. Debounce: ignore triggers within DEBOUNCE_SECS of the last accepted question.
    3. Hash comparison: if SHA256 differs, compute similarity.
    4. Similarity below SIMILARITY_THRESHOLD → new question.
    """

    def __init__(self):
        self._last_hash: str = ""
        self._last_text: str = ""
        self._last_trigger_time: float = 0.0

        self.min_len: int = int(os.environ.get("MIN_QUESTION_LEN", 10))
        self.debounce_secs: float = float(os.environ.get("DEBOUNCE_SECS", 3.0))
        self.similarity_threshold: float = float(
            os.environ.get("SIMILARITY_THRESHOLD", 0.80)
        )

    def _hash(self, text: str) -> str:
        return hashlib.sha256(text.encode("utf-8")).hexdigest()

    def _similarity(self, a: str, b: str) -> float:
        return SequenceMatcher(None, a, b).ratio()

    def is_new_question(self, text: str) -> bool:
        """
        Returns True if `text` represents a new question not seen before.
        Updates internal state when a new question is detected.
        """
        if not text or len(text) < self.min_len:
            return False

        now = time.monotonic()
        if now - self._last_trigger_time < self.debounce_secs:
            return False

        current_hash = self._hash(text)

        # Identical hash → same question for certain
        if current_hash == self._last_hash:
            return False

        # Different hash → check similarity to handle OCR noise
        if self._last_text:
            sim = self._similarity(text, self._last_text)
            if sim >= self.similarity_threshold:
                # Very similar — treat as same question (OCR flicker)
                return False

        # Confirmed new question — update state
        self._last_hash = current_hash
        self._last_text = text
        self._last_trigger_time = now
        return True

    def reset(self):
        """Reset detector state (e.g. when starting a new session)."""
        self._last_hash = ""
        self._last_text = ""
        self._last_trigger_time = 0.0
