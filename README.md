# QuizSolver — Driving Theory Quiz Assistant

A real-time screen-watching assistant for Italian driving theory quizzes (page2000quiz.com).  
It reads the visible question via OCR, sends it to Claude, and auto-clicks the correct answer.

---

## Prerequisites

### 1. Python 3.11+
Download from https://python.org — make sure to check **Add Python to PATH** during install.

### 2. Tesseract OCR (required for text extraction)

1. Download the Windows installer from:  
   **https://github.com/UB-Mannheim/tesseract/wiki**  
   → Use the latest `tesseract-ocr-w64-setup-*.exe`

2. Run the installer. Default path: `C:\Program Files\Tesseract-OCR\`

3. During installation, scroll down in the **Additional language data** section and select:
   - **German** (`deu`)
   - **Italian** (`ita`)

4. Add Tesseract to your system PATH:
   - Open **Start** → search "Environment Variables"
   - Under **System Variables**, select **Path** → Edit → New
   - Add: `C:\Program Files\Tesseract-OCR`
   - Click OK on all dialogs

5. Verify in a new terminal:
   ```
   tesseract --version
   ```

6. If you skip the PATH step, set this in your `.env`:
   ```
   TESSERACT_CMD=C:\Program Files\Tesseract-OCR\tesseract.exe
   ```

---

## Installation

```bash
cd C:\Users\Stefan.Senn\Desktop\QuizSolver

# Create a virtual environment (recommended)
python -m venv venv
venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt
```

---

## Configuration

```bash
# Copy the example config
copy .env.example .env

# Edit .env and set your Anthropic API key
notepad .env
```

Set at minimum:
```
ANTHROPIC_API_KEY=sk-ant-your-key-here
```

---

## First-Time Setup

Before running the assistant, you need to tell it where the question text and buttons are on your screen.

1. Open your browser and navigate to the quiz page
2. Run the setup wizard:
   ```bash
   python setup_regions.py
   ```
3. Follow the on-screen instructions:
   - **Step 1**: Drag over the question text area
   - **Step 2**: Click on the "Vero" (True) button
   - **Step 3**: Click on the "Falso" (False) button

The wizard writes coordinates to your `.env` file automatically.

---

## Running

```bash
python main.py
```

The GUI has:
- **Start** — begin watching the screen
- **Stop** — pause the assistant
- **Open Log File** — view the JSONL log in Notepad
- **Run Setup** — re-run the region wizard without closing

---

## Observation Mode (no auto-clicking)

To test OCR + LLM without actually clicking:
```
AUTO_CLICK=false
```
in your `.env`.

---

## Log Format

Each processed question is appended to `quiz_log.jsonl` as one JSON line:

```json
{
  "timestamp": "2026-04-08T14:23:01.123456+00:00",
  "question": "Der Mindestabstand zum vorausfahrenden Fahrzeug...",
  "answer": "JA",
  "confidence": "HIGH",
  "button_clicked": "Vero",
  "raw_llm_response": "JA HIGH"
}
```

- `answer`: `JA` (true) or `NEIN` (false) — LLM internal output
- `confidence`: `HIGH`, `MEDIUM`, or `LOW`
- `button_clicked`: Italian button label (`Vero`, `Falso`, or `SKIPPED`)

---

## File Structure

```
QuizSolver/
├── main.py               # GUI entry point
├── setup_regions.py      # One-time setup wizard
├── modules/
│   ├── capture.py        # mss screen capture
│   ├── ocr.py            # pytesseract OCR + preprocessing
│   ├── change_detector.py # New-question detection
│   ├── llm_client.py     # Claude API client
│   ├── clicker.py        # pyautogui auto-clicker
│   └── logger.py         # JSONL logging
├── .env                  # Your config (not in git)
├── .env.example          # Template
├── requirements.txt
└── quiz_log.jsonl        # Created at runtime
```

---

## Troubleshooting

| Symptom | Fix |
|---|---|
| `TesseractNotFoundError` | Set `TESSERACT_CMD` in `.env` to full path of `tesseract.exe` |
| OCR reads garbage | Adjust the screen region with `python setup_regions.py` |
| Clicks miss the button | Re-run setup and click more precisely on button centers |
| `ANTHROPIC_API_KEY` error | Set the key in `.env` |
| Mouse won't click | Ensure `AUTO_CLICK=true` in `.env` and button coords are non-zero |
| Fail-safe triggered | Move mouse away from top-left corner of screen |

---

## Safety

- pyautogui's **fail-safe** is enabled: move your mouse to the **top-left corner** of the screen at any time to immediately abort clicking.
- Set `AUTO_CLICK=false` to run in read-only mode.
