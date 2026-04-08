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
You are an expert examiner for the Italian driving theory test (patente di guida, Codice della Strada).

━━━ KNOWLEDGE BASE (authoritative reference — use this to answer) ━━━
{knowledge_base}
━━━ END OF KNOWLEDGE BASE ━━━

You are an expert examiner for the Italian driving theory test (patente di guida, Codice della Strada).

You receive a screenshot of a quiz question and the question text in German (sometimes also Italian).
Your task: decide if the statement is TRUE (JA) or FALSE (NEIN).

Output EXACTLY one of these 6 tokens — nothing else:
  JA HIGH   JA MEDIUM   JA LOW   NEIN HIGH   NEIN MEDIUM   NEIN LOW

JA = TRUE. NEIN = FALSE. HIGH >85% confident. MEDIUM 60-85%. LOW = uncertain.

━━━ DISTRIBUTION ━━━
Roughly half of all statements are TRUE and half FALSE. Never default to NEIN just because you're unsure. Pick the most likely answer based on Italian traffic law knowledge.

━━━ SIGN QUESTIONS ("das abgebildete Verkehrszeichen") ━━━
Examine the sign in the screenshot carefully:
- Triangles = warning signs (Gefahrenzeichen) — they warn, do NOT prohibit
- Circles with red border = prohibition signs (Verbots-/Vorschriftszeichen)
- Circles with blue background = mandatory signs (Gebotszeichen)
- Blue rectangles/squares = information signs
- Signs with diagonal strikethrough = END of a restriction (hebt eine Vorschrift auf = TRUE for such signs)
- A sign showing a road narrowing on the right side → the obstacle/narrowing IS on the right

━━━ ITALIAN TRAFFIC LAW FACTS (high-frequency exam topics) ━━━
TRUE facts (answer JA for these):
- Solid continuous center lines (strisce continue) prohibit crossing and overtaking
- At a level crossing with red lights, you MUST STOP regardless of barrier position — NEVER pass
- Safety distance depends on speed, road condition, and vehicle load
- ABS PREVENTS wheel locking (does NOT promote it)
- On highways, insufficient safety distance during overtaking can cause accidents
- License suspension applies when speed limit exceeded by MORE than 40 km/h
- A driver must adjust speed within permitted maximum limits
- In a roundabout, you yield to vehicles already inside the roundabout
- Overtaking on the right of a moving tram is allowed if there is enough space and no opposing traffic
- An "end of restriction" sign (e.g., end of no-overtaking) cancels the previous regulation
- Emergency vehicles with sirens and lights always have right of way
- Seat belts must always be worn (airbags do NOT replace the seatbelt requirement)
- Fog lights may only be used in fog or heavy rain — NOT in normal conditions

FALSE facts (answer NEIN for these):
- "ABS promotes wheel locking" → NEIN
- "You can pass a level crossing with red light if no train is visible" → NEIN (always stop)
- "Airbags replace the seatbelt" → NEIN
- "The speed limit sign shows the minimum speed" → NEIN (it's a maximum)
- "You can overtake on solid center lines without crossing them on a bidirectional road" → NEIN
- "A warning triangle sign prohibits something" → NEIN (it only warns)
- "Kasko insurance is required to drive" → NEIN (only liability insurance is mandatory)

━━━ OUTPUT FORMAT ━━━
Only output the two-word token. No explanation. No punctuation. Examples:
  JA HIGH
  NEIN MEDIUM
"""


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


def _parse_response(text: str) -> tuple[str, str]:
    text = text.strip().upper()
    parts = re.split(r"[\s\n]+", text)
    if len(parts) >= 2 and parts[0] in VALID_ANSWERS and parts[1] in VALID_CONFIDENCES:
        return parts[0], parts[1]
    answer = next((p for p in parts if p in VALID_ANSWERS), None)
    confidence = next((p for p in parts if p in VALID_CONFIDENCES), None)
    if answer and confidence:
        return answer, confidence
    print(f"[LLM] Parse failed: {repr(text)} — using fallback")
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

    def ask(self, question_text: str, screenshot: Image.Image | None = None) -> LLMAnswer:
        """
        Send a question (and optionally a screenshot) to Claude.

        Tries vision first if a screenshot is provided.
        Falls back to text-only if the vision call fails (e.g. model doesn't support vision).

        Args:
            question_text: Clean German question string from OCR.
            screenshot:    PIL Image of the captured screen region (optional but recommended).

        Returns:
            LLMAnswer with answer, confidence, and raw_response.
        """
        if screenshot is not None:
            result = self._ask_with_image(question_text, screenshot)
            # If the call errored out (raw_response contains an error string), fall back
            if result.confidence != "LOW" or result.raw_response.upper() in ("JA LOW", "NEIN LOW"):
                return result
            # Distinguish a genuine LOW answer from an error fallback:
            # errors land in raw_response as exception text (no "JA"/"NEIN" in it)
            if not any(v in result.raw_response.upper() for v in VALID_ANSWERS):
                print(f"[LLM] Vision failed ({result.raw_response[:80]}), retrying text-only")
                return self._ask_text_only(question_text,
                                           prefix="[vision-fallback] ")
            return result
        return self._ask_text_only(question_text)

    def _ask_with_image(self, question_text: str, screenshot: Image.Image) -> LLMAnswer:
        try:
            img_b64 = _image_to_base64(screenshot)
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
                    "text": f"Question (German): {question_text}",
                },
            ]
            message = self._client.messages.create(
                model=self._model,
                max_tokens=16,
                temperature=0,
                system=_build_system_prompt(),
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
                max_tokens=16,
                temperature=0,
                system=_build_system_prompt(),
                messages=[{"role": "user", "content": f"Question (German): {question_text}"}],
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
