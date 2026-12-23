param()

$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $projectRoot
$python = Join-Path $projectRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) { throw 'Сначала выполните start.bat для установки зависимостей.' }
if (-not (Test-Path -LiteralPath (Join-Path $projectRoot 'frontend\dist\index.html'))) { throw 'Сначала выполните start.bat для сборки интерфейса.' }
& $python -m uvicorn backend.skazogran.main:app --host 127.0.0.1 --port 8000
if ($LASTEXITCODE -ne 0) { throw "Сервер завершился с кодом $LASTEXITCODE" }
