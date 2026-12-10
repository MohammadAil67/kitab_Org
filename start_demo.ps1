# One-command live demo launcher for Dishari · দিশারী (Storefront + optional instant HTTPS Cloudflare Tunnel)
param(
    [switch]$ResetDemo
)

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

if ($ResetDemo) {
    Write-Host "Resetting database to clean Client Demo state..." -ForegroundColor Yellow
    .\.venv\Scripts\python -m app.demo_reset
}

$cloudflared = Get-Command cloudflared -ErrorAction SilentlyContinue

if ($cloudflared) {
    Write-Host "`nStarting Dishari · দিশারী on http://127.0.0.1:8000 ..." -ForegroundColor Green
    $server = Start-Process -FilePath ".\.venv\Scripts\python.exe" -ArgumentList "run.py" -PassThru -NoNewWindow
    Start-Sleep -Seconds 2
    Write-Host "`nOpening instant public HTTPS demo link (share the https://*.trycloudflare.com URL with your client)..." -ForegroundColor Cyan
    Write-Host "Press Ctrl+C to stop both tunnel and server.`n" -ForegroundColor DarkGray
    try {
        & cloudflared tunnel --url http://127.0.0.1:8000
    } finally {
        if ($server -and -not $server.HasExited) {
            Stop-Process -Id $server.Id -Force -ErrorAction SilentlyContinue
        }
    }
} else {
    Write-Host "`n[Tip] For a 10-second public HTTPS demo URL from your laptop, install Cloudflare Tunnel once:" -ForegroundColor Yellow
    Write-Host "      winget install Cloudflare.cloudflared`n" -ForegroundColor White
    Write-Host "Starting local server at http://127.0.0.1:8000 ..." -ForegroundColor Green
    .\.venv\Scripts\python run.py
}
