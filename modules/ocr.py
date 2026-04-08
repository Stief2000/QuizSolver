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
    """Grayscale → sharpen → binary threshold for cleaner OCR on web UIs."""
    img = img.convert("L")
    img = img.filter(ImageFilter.SHARPEN)
    img = img.point(lambda x: 0 if x < 128 else 255, "1")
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
# These are OCR readings of flag or label icons: ab}, ab), ED}, "), Casi N)
_SEP_PATTERN = re.compile(
    r'(?:Casi\s*\d*\s*[)}\]\[]|ab\s*[)}\]\[]|ED\s*[)}\]\[]|LU\s*[)}\]\[]|"[)}\]\[])'
    r'\s*[^A-ZÄÖÜ]*'  # skip any junk between separator and German start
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


def extract_question(text: str) -> str:
    """
    Extract the clean German question from mixed Italian/German OCR output.

    The quiz page shows questions in both Italian (first) and German (second),
    separated by OCR artifacts of flag icons (ab}, ED}, Casi N), etc.).
    The German timer text "zer HH:MM" appears at the end and is stripped.

    Returns the clean German sentence, or the full cleaned text if extraction fails.
    """
    # Step 1: Strip timer and everything after it
    text = _TIMER_PATTERN.sub("", text)

    # Step 2: Try to find German text after a known separator
    sep_match = _SEP_PATTERN.search(text)
    if sep_match:
        after_sep = text[sep_match.end():]
        # Find the first capital letter that starts a German sentence
        cap_match = re.search(r'[A-ZÄÖÜ]', after_sep)
        if cap_match:
            german = after_sep[cap_match.start():]
            german = _TRAILING_JUNK.sub("", german)
            return clean_text(german)

    # Step 3: Fallback — find German sentence start by known starter words
    german_match = _GERMAN_STARTERS.search(text)
    if german_match:
        german = text[german_match.start():]
        german = _TRAILING_JUNK.sub("", german)
        return clean_text(german)

    # Step 4: Last resort — return full cleaned text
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
