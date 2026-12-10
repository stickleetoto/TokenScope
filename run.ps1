$ErrorActionPreference = "Stop"

$Python = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $Python)) {
    Write-Host "Creating TokenScope virtual environment..." -ForegroundColor Cyan
    py -3 -m venv (Join-Path $PSScriptRoot ".venv")
}

Write-Host "Installing/updating TokenScope dependencies..." -ForegroundColor Cyan
& $Python -m pip install --upgrade pip
& $Python -m pip install -e $PSScriptRoot

Write-Host "Starting TokenScope..." -ForegroundColor Green
& $Python -m tokenscope
