# Vajah All-in-One Launcher (Windows PowerShell)
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path

$EnvFile = Join-Path $Root ".env"
$EnvExample = Join-Path $Root ".env.example"
if (-not (Test-Path $EnvFile) -and (Test-Path $EnvExample)) {
    Copy-Item $EnvExample $EnvFile
    Write-Host "Created .env from .env.example — add SARVAM_API_KEY and GEMINI_API_KEY in .env for live voice." -ForegroundColor Yellow
}

Write-Host "Starting Vajah Backend (http://localhost:8001)..." -ForegroundColor Green
$BackendCmd = "Set-Location '$Root\backend'; uv run uvicorn app.main:app --reload --port 8001"
Start-Process powershell -ArgumentList "-NoExit", "-Command", $BackendCmd

Write-Host "Starting Vajah Frontend (http://localhost:3000)..." -ForegroundColor Green
$FrontendCmd = "Set-Location '$Root\frontend'; npm run dev"
Start-Process powershell -ArgumentList "-NoExit", "-Command", $FrontendCmd

Start-Sleep -Seconds 3
Start-Process "http://localhost:3000"
Write-Host "Vajah is launching at http://localhost:3000" -ForegroundColor Cyan
