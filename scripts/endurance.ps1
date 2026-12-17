# Run once from the checkout. No stored password, elevation or wake timer.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$python = (Resolve-Path (Join-Path $root '.venv\Scripts\python.exe')).Path
$pythonw = (Resolve-Path (Join-Path $root '.venv\Scripts\pythonw.exe')).Path
$id = Get-Date -Format 'yyyyMMdd-HHmmss'
$folder = Join-Path $root "artifacts\week-$id"
$name = "BuildStencil-Endurance-$id"
Push-Location $root
try {
    & $python -B -m buildstencil.endurance $folder
    if ($LASTEXITCODE -ne 0) { throw 'Initial checkpoint failed' }
    $status = Get-Content -Raw (Join-Path $folder 'progress.json') | ConvertFrom-Json
    $base = [DateTimeOffset]::FromUnixTimeSeconds([long]$status.started).LocalDateTime
    $action = New-ScheduledTaskAction -Execute $pythonw -WorkingDirectory $root -Argument ('-B -m buildstencil.endurance "' + $folder + '"')
    $trigger = New-ScheduledTaskTrigger -Once -At $base.AddMinutes(2) -RepetitionInterval (New-TimeSpan -Hours 6) -RepetitionDuration (New-TimeSpan -Days 7 -Minutes 15)
    $trigger.EndBoundary = $base.AddDays(7).AddMinutes(20).ToString('s')
    $settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -ExecutionTimeLimit (New-TimeSpan -Minutes 4) -DeleteExpiredTaskAfter (New-TimeSpan -Hours 1) -MultipleInstances IgnoreNew
    $principal = New-ScheduledTaskPrincipal -UserId ([Security.Principal.WindowsIdentity]::GetCurrent().Name) -LogonType Interactive -RunLevel Limited
    Register-ScheduledTask -TaskName $name -Action $action -Trigger $trigger -Settings $settings -Principal $principal
    Get-ScheduledTaskInfo -TaskName $name
} finally {
    Pop-Location
}
