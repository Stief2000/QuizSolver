"""OCR text extraction using pytesseract with preprocessing for web UI screenshots."""

import os
import re
import pytesseract
from PIL import Image, ImageFilter


def _configure_tesseract():
    path = os.environ.get("TESSERACT_CMD")
    if path:
        pytesseract.pytesseract.tesseract_cmd = path


def preprocess(img: Image.Image) -> Image.Image:
    """Grayscale → upscale → sharpen → binary threshold for cleaner OCR on web UIs."""
    img = img.convert("L")
    # Upscale so small text becomes readable for Tesseract (target: ~2400px wide)
    w, h = img.size
    target_w = 2400
    if w < target_w:
        scale = target_w / w
        img = img.resize((int(w * scale), int(h * scale)), Image.LANCZOS)
    img = img.filter(ImageFilter.SHARPEN)
    img = img.filter(ImageFilter.SHARPEN)  # double-sharpen after upscale
    img = img.point(lambda x: 0 if x < 140 else 255, "1")
    img = img.convert("L")
    return img


def clean_text(raw: str) -> str:
    """Normalize whitespace and remove common OCR artifacts."""
    text = raw
    text = text.replace("|", " ")
    text = text.replace("\u201c", '"').replace("\u201d", '"')
    text = text.replace("\u2018", "'").replace("\u2019", "'")
    text = text.replace("\u2013", "-").replace("\u2014", "-")
    text = re.sub(r"[\r\n\t]+", " ", text)
    text = re.sub(r" {2,}", " ", text)
    text = text.strip()
    return text


# Regex that matches OCR artifacts used as separators between
# Italian and German text on the page2000quiz.com layout.
# These are OCR readings of the speaker (🔊) icon: ab}, ab), ED}, "), 4), 4}
_SEP_PATTERN = re.compile(
    r'(?:Casi\s*\d*\s*[)}\]\[]'
    r'|ab\s*[)}\]\[]'
    r'|ED\s*[)}\]\[]'
    r'|LU\s*[)}\]\[]'
    r'|"[)}\]\[]'
    r'|\b4\s*[)}\]\[]'   # 🔊 often reads as "4)" or "4}" at higher resolution
    r'|«[)}\]\[]'
    r')'
    r'\s*[^A-ZÄÖÜ0-9(]*'  # skip junk between separator and sentence start
)

# Timer shown on the quiz page: "zer 02:30" or "zer 04:06"
_TIMER_PATTERN = re.compile(r'\s*zer\s+\d+:\d+.*$', re.DOTALL)

# Trailing underscores, dashes, letter artifacts after question ends
_TRAILING_JUNK = re.compile(r'[\s_\-xX=\.]+$')

# German sentence starters (used as fallback detection)
_GERMAN_STARTERS = re.compile(
    r'\b(Das\b|Die\b|Der\b|Den\b|Dem\b|Des\b|Ein\b|Eine\b|Einen\b|'
    r'Wenn\b|Auf\b|Bei\b|Um\b|Während\b|Gemäß\b|Damit\b|Nach\b|'
    r'Durch\b|Mit\b|Für\b|An\b|Über\b|Unter\b|Vor\b|'
    r'Aquaplaning\b|Falls\b|Wer\b|Wird\b|Ist\b|Hat\b|Kann\b|Soll\b|'
    r'Wenn\b|Laut\b|Im\b|Am\b|Se\b)',
    re.UNICODE
)


def extract_both(text: str) -> tuple[str, str]:
    """
    Split OCR output into (italian_text, german_text).

    Page layout: [question-number junk] [sep] [Italian] [sep] [German] [timer]
    The separator is an OCR artifact of the 🔊 speaker icon.
    We use the LAST separator match as the Italian/German split point.
    """
    # Strip timer
    text = _TIMER_PATTERN.sub("", text)

    # Find ALL separator matches; use the last one as Italian/German boundary
    sep_matches = list(_SEP_PATTERN.finditer(text))
    if sep_matches:
        # Last separator = boundary between Italian and German
        last_sep = sep_matches[-1]
        after_sep = text[last_sep.end():]
        cap_match = re.search(r"[A-ZÄÖÜ]", after_sep)
        if cap_match:
            german = clean_text(_TRAILING_JUNK.sub("", after_sep[cap_match.start():]))
            # Italian = everything between first and last separator
            if len(sep_matches) >= 2:
                first_sep = sep_matches[0]
                italian_raw = text[first_sep.end(): last_sep.start()]
            else:
                italian_raw = text[: last_sep.start()]
            # Strip leading question-number junk from Italian (e.g. "(10716) ")
            italian_raw = re.sub(r"^\s*[\(\d\)°\s]+", "", italian_raw)
            italian = clean_text(_TRAILING_JUNK.sub("", italian_raw))
            return italian, german

    # No separator — try German-starter fallback
    german_match = _GERMAN_STARTERS.search(text)
    if german_match:
        german = clean_text(_TRAILING_JUNK.sub("", text[german_match.start():]))
        italian_raw = re.sub(r"^\s*[\(\d\)°\s]+", "", text[: german_match.start()])
        italian = clean_text(italian_raw)
        return italian, german

    return "", clean_text(_TRAILING_JUNK.sub("", text))


def extract_question(text: str) -> str:
    """
    Extract the clean German question from mixed Italian/German OCR output.

    The quiz page shows questions in both Italian (first) and German (second),
    separated by OCR artifacts of flag icons (ab}, ED}, Casi N), etc.).
    The German timer text "zer HH:MM" appears at the end and is stripped.

    Returns the clean German sentence, or the full cleaned text if extraction fails.
    """
    _, german = extract_both(text)
    if german:
        return german
    # Last resort — return full cleaned text (original behaviour)
    text = _TIMER_PATTERN.sub("", text)
    return clean_text(_TRAILING_JUNK.sub("", text))


def extract_text(img: Image.Image, lang: str | None = None) -> str:
    """
    Run OCR on a PIL Image and return raw cleaned text (before German extraction).
    Use extract_question() on the result to get the clean German question.
    """
    _configure_tesseract()

    if lang is None:
        lang = os.environ.get("OCR_LANG", "deu+ita")

    try:
        processed = preprocess(img)
        raw = pytesseract.image_to_string(processed, lang=lang, config="--psm 6")
        return clean_text(raw)
    except Exception as exc:
        print(f"[OCR] Error: {exc}")
        return ""
