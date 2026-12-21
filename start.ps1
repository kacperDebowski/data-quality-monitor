# Starts the whole application for local testing: containers, migrations, API, Celery worker and Beat,
# and the frontend dev server, each in its own window. stop.ps1 closes what this script started.

# Not 'Stop': in Windows PowerShell 5.1 any stderr output of a native command (docker, alembic) would then
# abort the script; failures are detected through $LASTEXITCODE instead.
$ErrorActionPreference = 'Continue'

trap {
    Write-Host "Nieoczekiwany błąd: $_" -ForegroundColor Red
    Read-Host 'Naciśnij Enter, aby zamknąć'
    exit 1
}

$root = $PSScriptRoot
$backend = Join-Path $root 'backend'
$frontend = Join-Path $root 'frontend'
$activate = Join-Path $backend 'venv\Scripts\Activate.ps1'
$python = Join-Path $backend 'venv\Scripts\python.exe'
$pidFile = Join-Path $root '.dev-processes'
$appUrl = 'http://localhost:5173'

function Stop-WithError([string]$message) {
    Write-Host $message -ForegroundColor Red
    Read-Host 'Naciśnij Enter, aby zamknąć'
    exit 1
}

function Start-DevWindow([string]$title, [string]$directory, [string]$command) {
    $script = "`$Host.UI.RawUI.WindowTitle = '$title'; Set-Location '$directory'; $command"
    $process = Start-Process powershell -ArgumentList '-NoExit', '-ExecutionPolicy', 'Bypass', '-Command', $script -PassThru
    return $process.Id
}

# Only checks that the file exists; its secrets are never read here.
if (-not (Test-Path (Join-Path $root '.env'))) {
    Stop-WithError 'Brak pliku .env w katalogu głównym. Utwórz go na podstawie .env.example.'
}
if (-not (Test-Path $activate)) {
    Stop-WithError 'Brak środowiska backend\venv. Utwórz je i zainstaluj zależności z requirements.txt.'
}
if (Test-Path $pidFile) {
    Stop-WithError 'Aplikacja wygląda na uruchomioną (istnieje plik .dev-processes). Najpierw uruchom stop.cmd.'
}

Set-Location $root

Write-Host 'Uruchamianie kontenerów PostgreSQL i Redis...'
docker-compose up -d
if ($LASTEXITCODE -ne 0) {
    Stop-WithError 'Nie udało się uruchomić kontenerów. Sprawdź, czy Docker Desktop działa.'
}

Write-Host 'Oczekiwanie na PostgreSQL...'
$deadline = (Get-Date).AddSeconds(30)
$ready = $false
while ((Get-Date) -lt $deadline) {
    docker-compose exec -T postgres pg_isready -q *> $null
    if ($LASTEXITCODE -eq 0) {
        $ready = $true
        break
    }
    Start-Sleep -Seconds 1
}
if (-not $ready) {
    Stop-WithError 'PostgreSQL nie odpowiada od 30 s. Sprawdź logi: docker-compose logs postgres.'
}

Write-Host 'Migracje bazy aplikacji (alembic upgrade head)...'
Push-Location $backend
& $python -m alembic upgrade head
$migrationResult = $LASTEXITCODE
Pop-Location
if ($migrationResult -ne 0) {
    Stop-WithError 'Migracje zakończyły się błędem. Szczegóły są powyżej.'
}

if (-not (Test-Path (Join-Path $frontend 'node_modules'))) {
    Write-Host 'Instalowanie zależności frontendu (npm install)...'
    Push-Location $frontend
    npm install
    $installResult = $LASTEXITCODE
    Pop-Location
    if ($installResult -ne 0) {
        Stop-WithError 'npm install zakończył się błędem. Szczegóły są powyżej.'
    }
}

Write-Host 'Otwieranie okien: API, Worker, Beat, Frontend...'
$ids = @(
    (Start-DevWindow 'DQM API' $backend "& '$activate'; uvicorn main:app --reload"),
    (Start-DevWindow 'DQM Worker' $backend "& '$activate'; celery -A celery_worker.celery_app worker --loglevel=info --pool=solo"),
    (Start-DevWindow 'DQM Beat' $backend "& '$activate'; celery -A celery_worker.celery_app beat --loglevel=info"),
    (Start-DevWindow 'DQM Frontend' $frontend 'npm run dev')
)
Set-Content -Path $pidFile -Value ($ids -join "`n") -Encoding ascii

Start-Sleep -Seconds 6
Start-Process $appUrl

Write-Host "Aplikacja uruchomiona: $appUrl" -ForegroundColor Green
Write-Host 'Zatrzymanie: stop.cmd. To okno zamknie się za 5 s.'
Start-Sleep -Seconds 5
