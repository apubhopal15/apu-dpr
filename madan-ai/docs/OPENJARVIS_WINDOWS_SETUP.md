# OpenJarvis — Windows readiness and safe installation plan

This is a preparation guide only. It deliberately does not run an installer or start a model.

## Current official prerequisites

The current OpenJarvis documentation lists native Windows support for Windows 10 1809+ / Windows 11, Python 3.11–3.13, Git on PATH, and approximately 5 GB free disk. The Windows installer checks prerequisites, installs uv if needed, clones the source, installs the desktop/native dependencies, and offers an optional scheduled-task service. The service uses loopback by default.

Official references:
- https://open-jarvis.github.io/OpenJarvis/getting-started/install/
- https://open-jarvis.github.io/OpenJarvis/getting-started/windows-native/
- https://github.com/open-jarvis/OpenJarvis

## Before installation

1. First run scripts\check-openjarvis-readiness.ps1 from PowerShell and review CPU, RAM, GPU and free-disk output.
2. Resolve the laptop's previously reported overheating/display-blackout issue before installing a local inference engine or downloading model weights.
3. Keep the current Madan AI app and OpenJarvis in separate folders and Python environments.
4. Do not reuse the APU Oracle server or expose the local API publicly.
5. Do not add API keys or connect Gmail, Drive, WhatsApp, GitHub write access, or APU production systems during the first setup.

## Review the official installer before running

OpenJarvis's own docs recommend downloading and reviewing the PowerShell installer before executing it. The documented installer can install uv, clone OpenJarvis, install its dependencies, and offer a scheduled-task service. Do not pipe an unseen script directly to iex.

    New-Item -ItemType Directory -Force "$env:LOCALAPPDATA\OpenJarvis-review" | Out-Null
    Set-Location "$env:LOCALAPPDATA\OpenJarvis-review"
    Invoke-WebRequest -UseBasicParsing -Uri "https://open-jarvis.github.io/OpenJarvis/install.ps1" -OutFile ".\install.ps1"
    notepad ".\install.ps1"

Only after reviewing the downloaded installer and confirming hardware stability should it be run. The official guide documents the install command and the optional -SkipService choice. Do not register an always-on scheduled task during the first test.

## First launch checks

After a reviewed installation, use the official documented commands from the OpenJarvis source folder:

    Set-Location "$env:LOCALAPPDATA\OpenJarvis\src"
    uv run jarvis serve

The documented health endpoint is http://127.0.0.1:8000/health. Keep it loopback-only. Run the project's doctor/diagnostic command and choose a model only after checking actual RAM, GPU/VRAM, thermal stability and disk capacity.

## Integration sequence

1. Verify OpenJarvis independently on the laptop.
2. Add a local adapter between OpenJarvis and Madan AI; do not replace the working Madan AI prototype.
3. Keep Personal and APU Site profiles, documents, and permissions separate.
4. Allow read-only test access first. Require a fresh confirmation for any DPR submission, manpower/BOQ edit, message send, or production action.
5. Add mobile access only through authenticated HTTPS/private networking after the laptop service is stable. Do not bind a raw unauthenticated service to the LAN.

## Known limitation

Madan AI's current core is a local deterministic voice/MEP/DPR/flow helper. It is not yet a conversational LLM, does not yet call OpenJarvis, and does not yet provide authenticated phone access.
