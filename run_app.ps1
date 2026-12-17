$workspace = Split-Path -Parent $MyInvocation.MyCommand.Path

Write-Host "Starting RankWise Backend on http://127.0.0.1:8000 ..." -ForegroundColor Cyan
Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd '$workspace\backend'; .\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000"

Start-Sleep -Seconds 2

Write-Host "Starting RankWise Frontend on http://localhost:5173 ..." -ForegroundColor Cyan
Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd '$workspace\frontend'; npm.cmd run dev"

Start-Sleep -Seconds 3
Start-Process "http://localhost:5173"
