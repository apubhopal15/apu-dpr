# Madan AI — Local Voice and MEP Assistant

Madan AI is a Windows-first, local-only assistant for speech transcription, conservative wording checks, MEP terminology hints and APU MEP DPR drafting. It does not alter the APU production application or server.

## Current features

- Browser microphone transcription with Hindi/Hinglish, Indian English and UK English choices (browser speech recognition support/network may be required).
- Verbatim original transcript preserved separately from any suggested wording.
- Conservative wording rules; no generative AI or third-party API is called by this core application.
- APU workspace with MEP glossary hints across HVAC, electrical, PHE, fire/life safety, ELV and site safety.
- Personal workspace with APU/MEP glossary hints disabled.
- APU daily progress report draft form with name, date, area, today's work, tomorrow's plan, manpower, materials received/required and dependencies.
- Copy and print draft; no DPR submission, database write or transcript persistence.
- Water-meter average-flow calculator from m³ totalizer readings, with optional velocity calculation when the actual clear internal pipe diameter is supplied.
- HTTP health/config endpoints and Windows start/stop/check scripts.

## Run on Windows PowerShell

From the repository root:

```powershell
Set-Location C:\MadanAI\repo
C:\MadanAI\.venv313\Scripts\python.exe .\madan-ai\app.py
```

Open http://127.0.0.1:8765 in Edge or Chrome.

### One-click start

Double-click `madan-ai\scripts\Start-Madan-AI.bat` or run:

```powershell
powershell -ExecutionPolicy Bypass -File .\madan-ai\scripts\start-madan-ai.ps1
```

Status check:

```powershell
.\madan-ai\scripts\check-madan-ai.ps1
```

Stop only the Madan AI process:

```powershell
.\madan-ai\scripts\stop-madan-ai.ps1
```

The launcher reuses a healthy Madan AI instance and refuses to stop or take over an unrelated service already using port 8765. Logs, if startup fails, are written to the Windows TEMP folder as `madan-ai.stdout.log` and `madan-ai.stderr.log`.

## API endpoints

- `GET /api/health` — local service health and version.
- `GET /api/config` — supported workspaces, languages and local features.
- `POST /api/analyse` — conservative wording and glossary check; request: `{"text":"...","workspace":"apu"}`.
- `POST /api/correct` — backward-compatible alias for `/api/analyse`.
- `POST /api/dpr-draft` — formats supplied DPR fields into a reviewable draft.

All APIs bind to loopback only. Requests and transcripts are not stored by the app. The browser speech engine may process audio through its own service; review browser privacy settings.

## Run tests

```powershell
C:\MadanAI\.venv313\Scripts\python.exe -m unittest discover -s .\madan-ai\tests -v
$env:PYTHONPATH = "madan-ai\drive"
C:\MadanAI\.venv313\Scripts\python.exe -m unittest discover -s .\madan-ai\drive -p "test_*.py" -v
```

GitHub Actions also runs compile and regression tests on pushes to this feature branch.

## Important limitations and safety

- The core is deterministic and rule-based. It is not a conversational LLM, does not translate arbitrary Hinglish into fluent English, and does not claim a target accuracy.
- Browser speech-to-text may mishear technical terms. Always review the original transcript.
- Glossary matches indicate recognized vocabulary only; ambiguous abbreviations require drawing/specification context.
- No design calculations, BOQ quantity validation, drawing compliance, safety approval or engineering verification is performed.
- DPR output is a draft only. Review it before pasting into the official system. No production writes, contractor messages or submissions occur.
- The server binds to `127.0.0.1`; it is not accessible from another phone or computer on the LAN. Do not expose it publicly.
- The Google Drive connector is a separate optional module and is not needed to run these voice/DPR features. Drive authorization and actual indexing remain pending.
- OpenJarvis model integration, authenticated mobile access and APU production read-only integration are not yet installed or deployed.

## Development environment

- Windows 10/11
- Python 3.13 recommended
- Microsoft Edge or Google Chrome
- Git
