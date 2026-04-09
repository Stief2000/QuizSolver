"""Anthropic Claude client for answering driving theory true/false questions.

Uses vision: the captured screen region is sent alongside the question text
so Claude can see traffic sign images and diagrams for image-dependent questions.
Uses a knowledge base file (knowledge/teoria_guida.md) as authoritative reference.
"""

import os
import re
import io
import base64
from pathlib import Path
from dataclasses import dataclass
from PIL import Image
import anthropic


def _load_knowledge_base() -> str:
    """Load the driving theory knowledge base from file."""
    # Look relative to this file's location
    base_dir = Path(__file__).parent.parent
    kb_path = base_dir / "knowledge" / "teoria_guida.md"
    if kb_path.exists():
        return kb_path.read_text(encoding="utf-8")
    print(f"[LLM] Warning: knowledge base not found at {kb_path}")
    return ""


_KNOWLEDGE_BASE = _load_knowledge_base()


_SYSTEM_PROMPT_TEMPLATE = """\
You are an expert on the Italian driving theory test (Codice della Strada).

━━━ KNOWLEDGE BASE ━━━
{knowledge_base}
━━━ END OF KNOWLEDGE BASE ━━━

You will see a screenshot of an Italian driving theory quiz question.
The question appears twice: first in Italian (bold), then in German (bold).
A traffic sign image may appear on the left.

Your task: decide if the statement is TRUE (T) or FALSE (F).

━━━ CRITICAL RULES — apply these before answering ━━━

RULE 1 — READ THE COMPLETE STATEMENT:
Many questions have a correct first clause but a wrong second clause.
Example: "X is allowed, IF [wrong condition]" — the whole statement is FALSE.
Always evaluate the ENTIRE sentence, not just the first part.

RULE 2 — ABSOLUTE WORDS ARE ALMOST ALWAYS FALSE:
Statements containing absolute words like:
  German: "immer" (always), "nie/niemals" (never), "nur" (only/just),
          "ausschließlich" (exclusively), "auf jeden Fall" (in any case),
          "grundsätzlich" (always/fundamentally), "keinerlei" (no whatsoever)
  Italian: "sempre" (always), "mai" (never), "solo/soltanto" (only),
           "esclusivamente" (exclusively), "in ogni caso" (in any case)
are ~90% FALSE in this exam. Real traffic rules almost always have exceptions.
→ Default to F (false) for absolute-language statements UNLESS the knowledge base
  explicitly confirms that statement as an absolute rule.

KNOWN EXCEPTIONS — these absolute-sounding statements are genuinely TRUE (→ T):
- "Halten in zweiter Reihe ist immer verboten" → T
- "Bei rotem Licht am Bahnübergang muss man immer halten" → T
- "Den Sicherheitsgurt muss man immer anlegen / cintura sempre obbligatoria" → T
- "Nebelscheinwerfer dürfen nur bei Nebel / starkem Regen benutzt werden" → T
- "Bei roter Ampel darf man die Kreuzung nicht überqueren" → T
- "Halten in der zweiten Reihe / seconda fila ist verboten" → T
- "Der Fahrer muss die Geschwindigkeit innerhalb der Höchstgrenzen halten" → T

RULE 3 — SIGN TYPE QUESTIONS:
"Das abgebildete Verkehrszeichen ist ein [Gefahrenzeichen/Vorschriftszeichen/Hinweiszeichen]"
Look at the sign's SHAPE and COLOUR in the image:
- Triangle with red border = Gefahrenzeichen (danger warning)
- Circle with red border on white = Verbotszeichen (prohibition, a type of Vorschriftszeichen)
- Circle on blue background = Gebotszeichen (mandatory, a type of Vorschriftszeichen)
- Rectangle/square, blue or green = Hinweiszeichen (information sign)
Apply the correct category to answer T or F.

Reply with EXACTLY one character: T or F — nothing else.
"""

_EXTRACT_SYSTEM = (
    "You are a text transcription tool. "
    "The user will show you a screenshot of an Italian driving theory quiz. "
    "Transcribe ONLY the Italian question text (the first bold sentence, before the German translation). "
    "Output ONLY the Italian text — no explanation, no punctuation changes, nothing else."
)


def _build_system_prompt() -> str:
    return _SYSTEM_PROMPT_TEMPLATE.format(knowledge_base=_KNOWLEDGE_BASE)

VALID_ANSWERS = {"JA", "NEIN"}
VALID_CONFIDENCES = {"HIGH", "MEDIUM", "LOW"}
FALLBACK = ("NEIN", "LOW")


@dataclass
class LLMAnswer:
    answer: str        # "JA" or "NEIN"
    confidence: str    # "HIGH", "MEDIUM", or "LOW"
    raw_response: str  # raw model output for debugging


def _parse_tf(text: str) -> tuple[str, str] | None:
    """Parse a single T/F response into (answer, confidence).
    Strict matching only — rejects 'The', 'True story', 'For example', 'Looking' etc.
    """
    t = text.strip().upper()
    if t in ("T", "TRUE", "WAHR", "V", "VERO", "SI", "YES", "JA"):
        return ("JA", "HIGH")
    if t in ("F", "FALSE", "FALSCH", "FALSO", "NO", "NEIN"):
        return ("NEIN", "HIGH")
    return None


def _parse_response(text: str) -> tuple[str, str]:
    # First try T/F format
    tf = _parse_tf(text)
    if tf:
        return tf
    text = text.strip().upper()
    parts = re.split(r"[\s\n]+", text)
    if len(parts) >= 2 and parts[0] in VALID_ANSWERS and parts[1] in VALID_CONFIDENCES:
        return parts[0], parts[1]
    answer = next((p for p in parts if p in VALID_ANSWERS), None)
    confidence = next((p for p in parts if p in VALID_CONFIDENCES), None)
    if answer and confidence:
        return answer, confidence
    print(f"[LLM] Parse failed: {repr(text[:40])} \u2014 using fallback")
    return FALLBACK


def _image_to_base64(img: Image.Image) -> str:
    """Encode a PIL Image as base64 PNG string."""
    buf = io.BytesIO()
    # Upscale small images so OCR artifacts are less likely in the vision model
    w, h = img.size
    if w < 800:
        scale = 800 / w
        img = img.resize((int(w * scale), int(h * scale)), Image.LANCZOS)
    img.save(buf, format="PNG")
    return base64.standard_b64encode(buf.getvalue()).decode("utf-8")


class LLMClient:
    """Wrapper around the Anthropic API for quiz answering with vision support."""

    def __init__(self):
        api_key = os.environ.get("ANTHROPIC_API_KEY")
        if not api_key:
            raise ValueError("ANTHROPIC_API_KEY is not set in environment.")
        self._client = anthropic.Anthropic(api_key=api_key)
        self._model = os.environ.get("LLM_MODEL", "claude-haiku-4-5-20251001")

    def extract_italian(self, screenshot: Image.Image) -> str:
        """Ask the LLM to read and return the Italian question text from the screenshot."""
        try:
            img_b64 = _image_to_base64(screenshot)
            message = self._client.messages.create(
                model=self._model,
                max_tokens=150,
                temperature=0,
                timeout=10.0,
                system=_EXTRACT_SYSTEM,
                messages=[{"role": "user", "content": [
                    {"type": "image", "source": {"type": "base64",
                     "media_type": "image/png", "data": img_b64}},
                    {"type": "text", "text": "Transcribe the Italian text:"},
                ]}],
            )
            text = message.content[0].text.strip() if message.content else ""
            print(f"[LLM] Extracted Italian: {text[:80]}")
            return text
        except Exception as exc:
            print(f"[LLM] extract_italian failed: {exc}")
            return ""

    def ask(self, question_text: str, screenshot: Image.Image | None = None) -> LLMAnswer:
        """
        Send a question (and optionally a screenshot) to Claude.

        Vision is tried first. Falls back to text-only when:
        - vision hits a hard API error ([vision-error])
        - vision gives an ambiguous/unparseable response (confidence LOW = FALLBACK)

        Args:
            question_text: Clean German question string from OCR.
            screenshot:    PIL Image of the captured screen region (optional but recommended).

        Returns:
            LLMAnswer with answer, confidence, and raw_response.
        """
        if screenshot is not None:
            result = self._ask_with_image(question_text, screenshot)
            if result.raw_response.startswith("[vision-error]"):
                print(f"[LLM] Vision error — falling back to text-only: {result.raw_response[:80]}")
            elif result.confidence == "LOW":
                # LOW means _parse_tf returned None and FALLBACK was used — model gave unclear output
                print(f"[LLM] Vision ambiguous ({result.raw_response[:40]!r}) — falling back to text-only")
            else:
                return result  # valid T/F or TRUE/FALSE response
        return self._ask_text_only(question_text)

    def _ask_with_image(self, question_text: str, screenshot: Image.Image) -> LLMAnswer:
        try:
            img_b64 = _image_to_base64(screenshot)
            # Include the OCR-extracted question as text for models that read the image poorly
            user_text = (
                f"Question (German): {question_text}\n\n"
                "Reply with ONLY the single letter T (true) or F (false). Nothing else."
            )
            content = [
                {
                    "type": "image",
                    "source": {
                        "type": "base64",
                        "media_type": "image/png",
                        "data": img_b64,
                    },
                },
                {
                    "type": "text",
                    "text": user_text,
                },
            ]
            message = self._client.messages.create(
                model=self._model,
                max_tokens=5,  # allow "True"/"False" to complete fully
                temperature=0,
                timeout=10.0,
                system=[{
                    "type": "text",
                    "text": _build_system_prompt(),
                    "cache_control": {"type": "ephemeral"},
                }],
                messages=[{"role": "user", "content": content}],
            )
            raw = message.content[0].text if message.content else ""
            answer, confidence = _parse_response(raw)
            return LLMAnswer(answer=answer, confidence=confidence, raw_response=raw)
        except Exception as exc:
            msg = f"[vision-error] {exc}"
            print(f"[LLM] {msg}")
            return LLMAnswer(answer=FALLBACK[0], confidence=FALLBACK[1], raw_response=msg)

    def _ask_text_only(self, question_text: str, prefix: str = "") -> LLMAnswer:
        try:
            message = self._client.messages.create(
                model=self._model,
                max_tokens=8,
                temperature=0,
                timeout=10.0,
                system=[{
                    "type": "text",
                    "text": _build_system_prompt(),
                    "cache_control": {"type": "ephemeral"},
                }],
                messages=[{"role": "user", "content": (
                    f"Question (German): {question_text}\n\n"
                    "Output ONLY one of: JA HIGH, JA MEDIUM, JA LOW, NEIN HIGH, NEIN MEDIUM, NEIN LOW"
                )}],
            )
            raw = message.content[0].text if message.content else ""
            answer, confidence = _parse_response(raw)
            return LLMAnswer(answer=answer, confidence=confidence,
                             raw_response=prefix + raw)
        except anthropic.APIError as exc:
            msg = f"[api-error] {exc}"
            print(f"[LLM] {msg}")
            return LLMAnswer(answer=FALLBACK[0], confidence=FALLBACK[1], raw_response=msg)
        except Exception as exc:
            msg = f"[error] {exc}"
            print(f"[LLM] {msg}")
            return LLMAnswer(answer=FALLBACK[0], confidence=FALLBACK[1], raw_response=msg)
