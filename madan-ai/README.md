# Madan AI — Local Voice Intelligence Starter

This is an isolated Windows-first prototype. It does not modify the APU production application or server.

## Current scope
- Local web interface served from the laptop.
- Browser microphone transcription through the browser SpeechRecognition API where supported.
- Hindi/English/Hinglish transcript input.
- Separate verbatim original and corrected output.
- Starter MEP glossary and rule-based terminology hints.
- Explanations are explicitly marked as language/terminology suggestions, not engineering approval.

## Requirements
- Windows 10/11
- Python 3.13+
- Microsoft Edge or Google Chrome
- Microphone permission in the browser

No third-party Python packages are required for this starter.

## Run on Windows PowerShell
```powershell
Set-Location C:\MadanAI
git clone --branch feature/openjarvis-personal-apu https://github.com/apubhopal15/apu-dpr.git repo
Set-Location .\repo\madan-ai
python app.py
```

Open http://127.0.0.1:8765 in Edge or Chrome.

If you already cloned the repository, use:
```powershell
git pull origin feature/openjarvis-personal-apu
Set-Location .\madan-ai
python app.py
```

## Microphone and privacy
- Microphone starts only after the user presses **Start microphone**.
- The browser may use its own speech service; network access may be required.
- This prototype does not save audio or transcripts to disk.
- The local server binds to 127.0.0.1 only and is not exposed to the network.

## Important limitations
This is a first runnable scaffold, not the completed OpenJarvis/ECC integration and not an engineering verification system. The glossary is deliberately conservative. Unknown or ambiguous terms are flagged for confirmation. Never use its suggestions as a substitute for approved drawings, specifications, BOQ, manufacturer data, or site verification.
