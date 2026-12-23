param()

$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$envPath = Join-Path $projectRoot '.env'
if (-not (Get-Command tailscale -ErrorAction SilentlyContinue)) { throw 'Установите Tailscale и войдите в свою сеть.' }

& tailscale funnel --bg 8000
if ($LASTEXITCODE -ne 0) { throw 'Не удалось включить Tailscale Funnel.' }
$statusText = (& tailscale funnel status | Out-String)
$found = [regex]::Match($statusText, 'https://[a-zA-Z0-9.-]+\.ts\.net')
if (-not $found.Success) { throw 'Funnel запущен, но адрес не найден. Проверьте tailscale funnel status.' }
$publicUrl = $found.Value

if (Test-Path -LiteralPath $envPath) {
    $text = [IO.File]::ReadAllText($envPath)
} else {
    $text = [IO.File]::ReadAllText((Join-Path $projectRoot '.env.example'))
}
function Set-EnvValue([string]$content, [string]$name, [string]$value) {
    $pattern = '(?m)^' + [regex]::Escape($name) + '=.*$'
    if ([regex]::IsMatch($content, $pattern)) {
        return [regex]::Replace($content, $pattern, [System.Text.RegularExpressions.MatchEvaluator]{ param($match) "$name=$value" })
    }
    return $content.TrimEnd("`r", "`n") + "`n$name=$value`n"
}
$text = Set-EnvValue $text 'SKAZOGRAN_PUBLIC_URL' $publicUrl
$existing = [regex]::Match($text, '(?m)^SKAZOGRAN_CREATION_KEY=(.*)$')
if (-not $existing.Success -or -not $existing.Groups[1].Value.Trim()) {
    $bytes = New-Object byte[] 24
    $random = [Security.Cryptography.RandomNumberGenerator]::Create()
    try { $random.GetBytes($bytes) } finally { $random.Dispose() }
    $key = [BitConverter]::ToString($bytes).Replace('-', '')
    $text = Set-EnvValue $text 'SKAZOGRAN_CREATION_KEY' $key
    Write-Host "Ключ создания кампаний: $key"
    Write-Host 'Сохраните его. Он потребуется в форме создания кампании.'
}
[IO.File]::WriteAllText($envPath, $text, [Text.UTF8Encoding]::new($false))
Write-Host "Постоянный адрес игры: $publicUrl"
Write-Host 'Перезапустите игровой сервер для применения .env.'
