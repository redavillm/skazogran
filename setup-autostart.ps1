param(
    [string]$ModelCommand = ''
)

$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$runner = Join-Path $projectRoot 'run-game.ps1'
if (-not (Test-Path -LiteralPath (Join-Path $projectRoot '.venv\Scripts\python.exe'))) {
    throw 'Сначала запустите start.bat один раз.'
}
$user = [Security.Principal.WindowsIdentity]::GetCurrent().Name
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $user
$settings = New-ScheduledTaskSettingsSet -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1) -ExecutionTimeLimit (New-TimeSpan -Seconds 0)
$gameAction = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument ('-NoProfile -ExecutionPolicy Bypass -File "' + $runner + '"') -WorkingDirectory $projectRoot
Register-ScheduledTask -TaskName 'SkazogranGame' -Action $gameAction -Trigger $trigger -Settings $settings -Description 'Локальный сервер Сказограни' -Force | Out-Null
Write-Host 'Задача SkazogranGame добавлена. Она стартует при входе в Windows.'

if ($ModelCommand) {
    $resolved = (Resolve-Path -LiteralPath $ModelCommand -ErrorAction Stop).Path
    $modelAction = New-ScheduledTaskAction -Execute 'cmd.exe' -Argument ('/c "' + $resolved + '"') -WorkingDirectory (Split-Path -Parent $resolved)
    Register-ScheduledTask -TaskName 'SkazogranModel' -Action $modelAction -Trigger $trigger -Settings $settings -Description 'Локальная модель Сказограни' -Force | Out-Null
    Write-Host 'Задача SkazogranModel добавлена. Она стартует при входе в Windows.'
}

Write-Host 'Туннель Tailscale настраивается отдельно командой tailscale funnel --bg 8000.'
