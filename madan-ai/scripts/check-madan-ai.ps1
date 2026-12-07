$url = "http://127.0.0.1:8765/api/health"
try {
    $health = Invoke-RestMethod -Uri $url -TimeoutSec 3
    $health | Format-List
} catch {
    Write-Host "Madan AI is not responding at $url"
    exit 1
}
