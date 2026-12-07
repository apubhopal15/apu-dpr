$ErrorActionPreference = "Stop"
$AppDir = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$BaseUrl = "http://127.0.0.1:8765"
$HealthUrl = "$BaseUrl/api/health"
try {
    $health = Invoke-RestMethod -Uri $HealthUrl -TimeoutSec 2
    if ($health.status -eq "ok" -and $health.service -eq "madan-ai-local") {
        Start-Process $BaseUrl
        Write-Host "Madan AI is already running."
        exit 0
    }
} catch { }
$listener = Get-NetTCPConnection -LocalPort 8765 -State Listen -ErrorAction SilentlyContinue
if ($listener) { throw "Port 8765 is already in use by another service. Madan AI was not started." }
$Python = "C:\MadanAI\.venv313\Scripts\python.exe"
$PythonArgs = @((Join-Path $AppDir "app.py"))
if (-not (Test-Path $Python)) {
    $pyLauncher = Get-Command py.exe -ErrorAction SilentlyContinue
    if ($pyLauncher) {
        $Python = $pyLauncher.Source
        $PythonArgs = @("-3.13", (Join-Path $AppDir "app.py"))
    } else {
        $pythonCmd = Get-Command python.exe -ErrorAction SilentlyContinue
        if (-not $pythonCmd) { throw "Python 3.13 not found. Install Python 3.13 or create C:\MadanAI\.venv313." }
        $Python = $pythonCmd.Source
    }
}
$stdout = Join-Path $env:TEMP "madan-ai.stdout.log"
$stderr = Join-Path $env:TEMP "madan-ai.stderr.log"
Start-Process -FilePath $Python -ArgumentList $PythonArgs -WorkingDirectory $AppDir -WindowStyle Minimized -RedirectStandardOutput $stdout -RedirectStandardError $stderr | Out-Null
$ready = $false
for ($i = 0; $i -lt 20; $i++) {
    Start-Sleep -Milliseconds 500
    try {
        $health = Invoke-RestMethod -Uri $HealthUrl -TimeoutSec 2
        if ($health.status -eq "ok") { $ready = $true; break }
    } catch { }
}
if (-not $ready) {
    Write-Host "Madan AI did not become healthy. Check $stderr and $stdout"
    exit 1
}
Start-Process $BaseUrl
Write-Host "Madan AI started successfully at $BaseUrl"
