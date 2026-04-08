"""SQLite-based lookup for Italian driving theory questions.

Loads the reference database once at startup and provides fuzzy-text
matching so the main loop can answer known questions without an LLM call.
"""

import re
import sqlite3
from difflib import SequenceMatcher
from pathlib import Path

_DB_PATH = Path(__file__).parent.parent / "domande_AB_italiano_reference.sqlite"

# Stop-words that add noise to similarity comparisons
_STOP = {
    "il", "lo", "la", "i", "gli", "le", "un", "uno", "una",
    "di", "a", "da", "in", "con", "su", "per", "tra", "fra",
    "del", "dello", "della", "dei", "degli", "delle",
    "al", "allo", "alla", "ai", "agli", "alle",
    "e", "ed", "o", "ma", "che", "non", "si", "e", "sono",
    "ci", "vi", "ne", "se", "lo", "li", "le", "mi", "ti",
}

_PREFIX_LEN = 6  # compare word stems to handle OCR truncation ("raffigura" ≈ "raffigurato")


def _normalize(text: str) -> str:
    """Lowercase, strip punctuation/accents-insensitive, collapse spaces."""
    text = text.lower()
    text = text.replace("à", "a").replace("è", "e").replace("é", "e")
    text = text.replace("ì", "i").replace("ò", "o").replace("ù", "u")
    text = re.sub(r"[^\w\s]", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def _word_set(norm: str) -> set[str]:
    return {w for w in norm.split() if w not in _STOP and len(w) > 2}


def _prefix_set(norm: str) -> set[str]:
    """6-char prefix set — lets garbled OCR ('raffigura') match full words ('raffigurato')."""
    return {w[:_PREFIX_LEN] for w in norm.split() if w not in _STOP and len(w) > 3}


class DBLookup:
    """Preloads all questions and answers from the reference SQLite for fast lookup."""

    def __init__(self, db_path: Path = _DB_PATH, threshold: float = 0.70):
        self._threshold = threshold
        # (original, is_true, norm, words, prefixes)
        self._entries: list[tuple[str, bool, str, set[str], set[str]]] = []
        self._load(db_path)

    def _load(self, db_path: Path) -> None:
        if not db_path.exists():
            print(f"[DBLookup] DB not found at {db_path} -- lookup disabled.")
            return
        conn = sqlite3.connect(str(db_path))
        conn.text_factory = lambda b: b.decode("utf-8", errors="replace")
        cur = conn.cursor()
        cur.execute("SELECT testo_domanda, risposta_bool FROM domande WHERE testo_domanda IS NOT NULL")
        rows = cur.fetchall()
        conn.close()
        for testo, risposta_bool in rows:
            if testo and testo.strip():
                norm = _normalize(testo)
                words = _word_set(norm)
                prefixes = _prefix_set(norm)
                self._entries.append((testo, bool(risposta_bool), norm, words, prefixes))
        print(f"[DBLookup] Loaded {len(self._entries)} questions from reference DB.")

    def lookup(self, italian_text: str) -> tuple[str, str] | None:
        """
        Fuzzy-match *italian_text* against the reference DB using prefix-Jaccard scoring.
        Handles OCR truncation: 'raffigura' matches 'raffigurato', 'barriere' matches 'barriere'.

        Returns (answer, confidence) or None if no match above threshold.
        """
        if not self._entries or not italian_text or not italian_text.strip():
            return None

        norm_q = _normalize(italian_text)
        query_words = _word_set(norm_q)
        query_prefixes = _prefix_set(norm_q)

        if not query_prefixes:
            return None

        # Pre-filter: entries sharing at least 2 prefix-stems with query
        candidates = [
            e for e in self._entries
            if len(e[4] & query_prefixes) >= 2
        ]
        if not candidates:
            return None  # no candidates at all — don't guess

        best_score = 0.0
        best_answer = None

        for _orig, is_true, norm_db, _words, db_prefixes in candidates:
            # Primary: prefix-Jaccard (handles OCR truncation)
            union_p = query_prefixes | db_prefixes
            jaccard_p = len(query_prefixes & db_prefixes) / len(union_p) if union_p else 0.0

            # Secondary: character-level similarity (penalises completely wrong text)
            char_ratio = SequenceMatcher(None, norm_q, norm_db, autojunk=False).ratio()

            # Combined: 55% prefix-jaccard + 45% char similarity
            score = 0.55 * jaccard_p + 0.45 * char_ratio

            if score > best_score:
                best_score = score
                best_answer = is_true

        if best_score < self._threshold:
            return None

        answer = "JA" if best_answer else "NEIN"
        confidence = "HIGH" if best_score >= 0.70 else "MEDIUM"
        print(f"[DBLookup] Match score={best_score:.3f} -> {answer} {confidence}")
        return answer, confidence
