$ErrorActionPreference = "Stop"
$listener = Get-NetTCPConnection -LocalPort 8765 -State Listen -ErrorAction SilentlyContinue
if (-not $listener) { Write-Host "Madan AI is not running."; exit 0 }
$stopped = $false
foreach ($entry in $listener) {
    $proc = Get-CimInstance Win32_Process -Filter "ProcessId = $($entry.OwningProcess)" -ErrorAction SilentlyContinue
    if ($proc -and $proc.CommandLine -match "madan-ai[\\/]app\.py") {
        Stop-Process -Id $entry.OwningProcess -Force
        $stopped = $true
    }
}
if ($stopped) { Write-Host "Madan AI stopped." }
else { Write-Host "Port 8765 belongs to another process. No process was stopped." }
