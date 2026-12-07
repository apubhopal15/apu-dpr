$ErrorActionPreference = "Continue"

Write-Host ""
Write-Host "=== Madan AI / OpenJarvis system readiness ===" -ForegroundColor Cyan
$os = Get-CimInstance Win32_OperatingSystem
$cs = Get-CimInstance Win32_ComputerSystem
$cpu = Get-CimInstance Win32_Processor | Select-Object -First 1
$disk = Get-CimInstance Win32_LogicalDisk -Filter "DeviceID='C:'"
$gpus = Get-CimInstance Win32_VideoController

Write-Host ""
Write-Host "[Windows]"
Write-Host "Version: $($os.Caption) | Build $($os.BuildNumber)"
Write-Host "System type: $($cs.SystemType)"
Write-Host "RAM installed: $([math]::Round($cs.TotalPhysicalMemory / 1GB, 1)) GB"
Write-Host "RAM currently free: $([math]::Round($os.FreePhysicalMemory / 1MB, 1)) GB"
Write-Host "C: free disk: $([math]::Round($disk.FreeSpace / 1GB, 1)) GB"

Write-Host ""
Write-Host "[CPU]"
Write-Host "Processor: $($cpu.Name)"
Write-Host "Cores: $($cpu.NumberOfCores) | Logical processors: $($cpu.NumberOfLogicalProcessors)"

Write-Host ""
Write-Host "[Graphics]"
foreach ($gpu in $gpus) {
    $vram = if ($gpu.AdapterRAM) { "$([math]::Round($gpu.AdapterRAM / 1GB, 2)) GB reported" } else { "VRAM not reported by WMI" }
    Write-Host "$($gpu.Name) | $vram"
}

Write-Host ""
Write-Host "[Development tools]"
foreach ($command in @("py", "python", "git", "node")) {
    $tool = Get-Command $command -ErrorAction SilentlyContinue
    if ($tool) {
        if ($command -eq "py") { $version = & $tool.Source -3.13 --version 2>&1 }
        else { $version = & $tool.Source --version 2>&1 }
        Write-Host "$command : $version"
    } else {
        Write-Host "$command : not found on PATH"
    }
}

Write-Host ""
Write-Host "[OpenJarvis readiness]"
Write-Host "Official native Windows guide currently requires Python 3.11-3.13, Git, and about 5 GB free disk."
Write-Host "This script does not install software, access accounts, or measure CPU/GPU temperatures."
Write-Host "Resolve the laptop's reported overheating/display blackout issue before a local-model installer."
Write-Host "No serial numbers, usernames, passwords, API keys or files are collected."
