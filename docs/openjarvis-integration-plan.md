# OpenJarvis + APU Integration Plan

Status: planning branch only; no production code or server configuration changed.

## Goal
Build one Personal + APU assistant experience with two isolated workspaces:
- Personal: user-approved local documents, notes, desktop tasks, and research.
- APU Site: DPR, manpower, BOQ, MEP references, progress, and contractor follow-ups.

## Architecture
- Windows 11 PC: run OpenJarvis locally as the primary assistant host.
- Local inference: begin with a small model selected after hardware detection. OpenJarvis documentation currently recommends the Qwen3.5 2B tier for systems with 5–14 GB RAM when no GPU VRAM is reported. Validate actual CPU/GPU and available RAM before pulling a model.
- APU Oracle server: keep existing FastAPI/PM2 services unchanged. Do not run local model inference on the 1 GB server.
- Mobile: access through an authenticated APU/mobile interface or secure private connection; do not expose the OpenJarvis port publicly.
- GitHub: maintain integration code on this feature branch; merge only after review and tests.

## Isolation and safety
- Separate Personal and APU agent profiles, memory stores, and document permissions.
- No access to personal files, APU production data, email, Drive, or server shell unless explicitly configured and approved.
- Read-only APU integration first. Any write action (DPR submission, manpower edit, contractor message, file upload, or production deployment) requires explicit confirmation.
- Never commit API keys, tokens, passwords, .env files, database files, logs, or generated reports.

## Implementation phases
1. PC inventory: Windows edition, CPU, RAM availability, GPU/VRAM, free disk, Python/Git/Node versions.
2. Install OpenJarvis using the official native Windows installer after reviewing the installer and confirming requirements.
3. Run local health checks and a small-model test; record latency and memory use.
4. Configure separate Personal and APU agents with separate memory and tool permissions.
5. Build a read-only APU connector against documented FastAPI endpoints; use authentication and allow-listed routes.
6. Add a mobile-friendly entry point using secure authentication; do not expose raw local model endpoints.
7. Test on sample/non-production data, then propose a reviewed deployment.

## Current APU repository observations
- Production source snapshot is under live-running/.
- The documented production processes are apu-server, apu-telegram, and apu-whatsapp.
- Existing application uses FastAPI/Uvicorn and PM2.
- This plan intentionally does not alter those processes or the main branch.

## Acceptance criteria
- OpenJarvis starts and passes health checks on Windows.
- Small-model performance is acceptable without making the PC unusable.
- Personal and APU data remain separated.
- APU read-only queries work on test data.
- Mobile access is authenticated and encrypted.
- Existing APU DPR, manpower, Telegram, and WhatsApp workflows pass regression tests.