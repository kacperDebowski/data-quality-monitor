# Stops what start.ps1 started: the four windows (with their child processes) and the containers.

$ErrorActionPreference = 'Stop'

$root = $PSScriptRoot
$pidFile = Join-Path $root '.dev-processes'

if (Test-Path $pidFile) {
    Write-Host 'Zamykanie okien API, Worker, Beat i Frontend...'
    foreach ($line in Get-Content $pidFile) {
        $id = $line.Trim()
        if ($id -match '^\d+$') {
            # /T closes the whole tree, so uvicorn, Celery and node do not outlive their windows.
            taskkill /PID $id /T /F *> $null
        }
    }
    Remove-Item $pidFile
} else {
    Write-Host 'Brak pliku .dev-processes: okna nie były uruchomione przez start.cmd albo zostały już zamknięte.'
}

Write-Host 'Zatrzymywanie kontenerów PostgreSQL i Redis...'
Set-Location $root
docker-compose stop

Write-Host 'Aplikacja zatrzymana. To okno zamknie się za 5 s.' -ForegroundColor Green
Start-Sleep -Seconds 5
