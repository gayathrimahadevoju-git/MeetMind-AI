# MeetMind AI — Tenglish Intelligence Lab (Prototype 0.1)

This is the first technical experiment for a Telugu + English meeting assistant.

## What it does
- Accepts a short audio upload.
- Sends it to Sarvam Saaras v4 speech-to-text.
- Lets you choose one output mode:
  - `codemix`: Indic script with English words retained in English.
  - `translit`: Romanized / Tenglish-style output.
  - `translate`: English translation.
  - `transcribe`: Native-script transcription.
- Displays and downloads the returned transcript.

## Important limitation
This first prototype uses Sarvam's REST speech-to-text endpoint, which accepts audio clips up to 30 seconds per request. It is an experiment to measure Telugu-English code-switching quality. It is **not** the live meeting app yet.

## Setup on Windows

1. Install Python 3.12.
2. Extract this ZIP.
3. Open PowerShell in the extracted `meetmind_ai_prototype` folder.
4. Create and activate a virtual environment:

   ```powershell
   py -3.12 -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```

5. Install dependencies:

   ```powershell
   pip install -r requirements.txt
   ```

6. Copy `.env.example` to `.env` and add your Sarvam API key.
7. Start the app:

   ```powershell
   streamlit run app.py
   ```

8. Open the local URL shown in the terminal, upload a short clip, and test one output mode at a time.

## API cost note
Sarvam currently lists Saaras v4 speech-to-text at ₹0.49 per minute on its pay-as-you-go plan, billed by the second. Each separate mode selection makes a separate transcription request and may be billed separately. Check current pricing before testing.

## Next milestone
Collect 10–20 consented Telugu-English clips, compare all output modes, and score:
- Telugu word accuracy
- English technical-term accuracy
- Romanized Tenglish readability
- Meaning preservation

Only after this evaluation should we build the real-time WebSocket audio pipeline, meeting summaries, speaker labels and action-item extraction.
