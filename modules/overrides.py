"""Manual answer overrides for questions the LLM consistently gets wrong.

Loads answer_overrides.json at startup. On each lookup, fuzzy-matches the
incoming question text against all keys and returns the override if the best
match score is above THRESHOLD.

To add a new override after a quiz:
  1. Click "Quiz anschauen" to find the wrong question.
  2. Copy ~50 chars of its German text into answer_overrides.json as a new key.
  3. Set the value to "JA" or "NEIN".
  4. Restart the solver (no code change needed).
"""

import json
from difflib import SequenceMatcher
from pathlib import Path

_OVERRIDES_PATH = Path(__file__).parent.parent / "answer_overrides.json"
_THRESHOLD = 0.82  # minimum similarity to accept a match


def _load() -> dict[str, str]:
    if not _OVERRIDES_PATH.exists():
        return {}
    try:
        data = json.loads(_OVERRIDES_PATH.read_text(encoding="utf-8"))
        # Skip comment keys
        return {k: v for k, v in data.items() if not k.startswith("_")}
    except Exception as exc:
        print(f"[Override] Failed to load {_OVERRIDES_PATH}: {exc}")
        return {}


_OVERRIDES: dict[str, str] = _load()


def lookup(question_text: str) -> tuple[str, str] | None:
    """
    Fuzzy-match question_text against all override keys.

    Returns (answer, "HIGH") if a match is found above THRESHOLD, else None.
    """
    if not _OVERRIDES or not question_text:
        return None

    best_score = 0.0
    best_answer = None
    q = question_text.lower().strip()

    for key, answer in _OVERRIDES.items():
        score = SequenceMatcher(None, q, key.lower(), autojunk=False).ratio()
        if score > best_score:
            best_score = score
            best_answer = answer

    if best_score >= _THRESHOLD and best_answer in ("JA", "NEIN"):
        print(f"[Override] Match score={best_score:.2f} → {best_answer} HIGH")
        return best_answer, "HIGH"

    return None
