# Madan AI — Local Voice and MEP Assistant

A Windows-first local application for voice transcription, conservative wording checks, APU MEP terminology hints, DPR drafting, and water-meter flow calculations. It is independent of Google Drive and does not modify the APU production application or server.

## Included

- Browser speech recognition with Hindi/Hinglish, Indian English and UK English choices.
- Original transcript preserved separately from suggested wording.
- Deterministic wording rules and MEP glossary; no generative AI or external API calls.
- Separate Personal and APU Site workspace modes.
- APU MEP DPR draft builder with missing values clearly marked.
- Water-meter average-flow calculator from cumulative m³ readings; optional velocity using actual clear internal pipe diameter.
- Responsive browser UI, copy/print support, health endpoints and Windows start/stop scripts.
- Read-only Windows hardware readiness diagnostic and a separate OpenJarvis installation plan.

## Start on Windows

From the repository root:

```powershell
Set-Location C:\MadanAI\repo
C:\MadanAI\.venv313\Scripts\python.exe .\madan-ai\app.py
```

Open http://127.0.0.1:8765 in Edge or Chrome.

For one-click start, double-click `madan-ai\scripts\Start-Madan-AI.bat`. Or use:

```powershell
powershell -ExecutionPolicy Bypass -File .\madan-ai\scripts\start-madan-ai.ps1
.\madan-ai\scripts\check-madan-ai.ps1
.\madan-ai\scripts\stop-madan-ai.ps1
```

The launcher reuses a healthy Madan AI process and will not take over an unrelated service using port 8765. Startup logs go to the Windows TEMP folder.

## API

- `GET /api/health` — local health and version.
- `GET /api/config` — available workspaces, languages and features.
- `POST /api/analyse` — wording and MEP glossary check.
- `POST /api/correct` — compatibility alias for `/api/analyse`.
- `POST /api/dpr-draft` — creates a reviewable DPR draft; does not submit it.
- `POST /api/water-flow` — computes average m³/h and L/min; optional m/s velocity calculation uses actual internal diameter.

## OpenJarvis next phase

OpenJarvis is not installed or connected yet. Review `docs/OPENJARVIS_WINDOWS_SETUP.md` and run `scripts\\check-openjarvis-readiness.ps1` before installation. Do not install a local model until the laptop is stable and its actual RAM, GPU and free disk are checked.\n\n## Tests

```powershell
C:\MadanAI\.venv313\Scripts\python.exe -m unittest discover -s .\madan-ai\tests -v
```

GitHub Actions is configured to compile the app and run its core/API tests on this branch and pull requests targeting it.

## Safety and limitations

- The core is deterministic, not a conversational LLM. It does not translate arbitrary Hinglish into fluent English or claim an accuracy score.
- Browser speech recognition may require network access and may mishear technical vocabulary. Review every transcript.
- Glossary matches are vocabulary hints, not technical approval. Confirm abbreviations against project drawings and specifications.
- Water-meter flow uses the difference between totalizer readings and elapsed time. Velocity is only calculated when the actual clear internal diameter is supplied; nominal DN is not assumed to equal bore.
- No BOQ compliance checking, design validation, safety approval, production write, contractor messaging or DPR submission is performed.
- No audio or transcript is saved by the app. Browser speech processing follows the browser's own service/privacy behavior.
- The server binds only to `127.0.0.1`; it is not exposed to other devices or the internet.
- OpenJarvis model integration, authenticated mobile access and APU production read-only integration remain later deployment steps.

## Requirements

Windows 10/11, Python 3.13 recommended, Microsoft Edge or Chrome, and Git.
