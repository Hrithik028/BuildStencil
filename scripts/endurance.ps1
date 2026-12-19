# Run once from the checkout. No stored password, elevation or wake timer.
param([switch]$LocalCopy)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$python = (Resolve-Path (Join-Path $root '.venv\Scripts\python.exe')).Path
$pythonw = (Resolve-Path (Join-Path $root '.venv\Scripts\pythonw.exe')).Path
$id = Get-Date -Format 'yyyyMMdd-HHmmss'
$folder = Join-Path $root "artifacts\week-$id"
$name = "BuildStencil-Endurance-$id"
if ($LocalCopy) {
    $basePython = & $python -B -c "import sys; print(sys._base_executable)"
    if ($LASTEXITCODE -ne 0) { throw 'Cannot locate base Python' }
    $python = (Resolve-Path $basePython).Path
    $pythonw = (Resolve-Path (Join-Path (Split-Path $python) 'pythonw.exe')).Path
    $folder = Join-Path $env:LOCALAPPDATA "BuildStencil\week-$id"
    if ([IO.Path]::GetPathRoot($python) -ne [IO.Path]::GetPathRoot($folder)) {
        throw 'Local trial requires Python on the application data drive'
    }
    $package = Join-Path $folder 'buildstencil'
    New-Item -ItemType Directory -Path $package | Out-Null
    Get-ChildItem -LiteralPath (Join-Path $root 'buildstencil') -Filter '*.py' -File |
        Copy-Item -Destination $package
    $examples = New-Item -ItemType Directory -Path (Join-Path $folder 'docs\examples')
    Copy-Item -LiteralPath (Join-Path $root 'docs\examples\study-group.json') -Destination $examples.FullName
    $root = $folder
}
Write-Output $folder
Push-Location $root
try {
    & $python -E -S -B -m buildstencil.endurance $folder
    if ($LASTEXITCODE -ne 0) { throw 'Initial checkpoint failed' }
    $status = Get-Content -Raw (Join-Path $folder 'progress.json') | ConvertFrom-Json
    $base = [DateTimeOffset]::FromUnixTimeSeconds([long]$status.started).LocalDateTime
    $action = New-ScheduledTaskAction -Execute $pythonw -WorkingDirectory $root -Argument ('-E -S -B -m buildstencil.endurance "' + $folder + '"')
    $trigger = New-ScheduledTaskTrigger -Once -At $base.AddMinutes(2) -RepetitionInterval (New-TimeSpan -Hours 6) -RepetitionDuration (New-TimeSpan -Days 7 -Minutes 15)
    $trigger.EndBoundary = $base.AddDays(7).AddMinutes(20).ToString('s')
    $settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Minutes 4) -DeleteExpiredTaskAfter (New-TimeSpan -Hours 1) -MultipleInstances IgnoreNew
    $principal = New-ScheduledTaskPrincipal -UserId ([Security.Principal.WindowsIdentity]::GetCurrent().Name) -LogonType Interactive -RunLevel Limited
    Register-ScheduledTask -TaskName $name -Action $action -Trigger $trigger -Settings $settings -Principal $principal
    Get-ScheduledTaskInfo -TaskName $name
} finally {
    Pop-Location
}
