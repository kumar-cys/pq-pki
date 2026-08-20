# ═══════════════════════════════════════════════════════════════
#  PQ-PKI Quick Start — Windows (PowerShell)
#  Usage: Right-click → "Run with PowerShell"
#         OR in PowerShell: .\start.ps1
#  If blocked: Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
# ═══════════════════════════════════════════════════════════════

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

function Write-Color($text, $color) { Write-Host $text -ForegroundColor $color }

Write-Color "" White
Write-Color "  ██████╗  ██████╗       ██████╗ ██╗  ██╗██╗" Cyan
Write-Color "  ██╔══██╗██╔═══██╗     ██╔══██╗██║ ██╔╝██║" Cyan
Write-Color "  ██████╔╝██║   ██║     ██████╔╝█████╔╝ ██║" Cyan
Write-Color "  ██╔═══╝ ██║▄▄ ██║     ██╔═══╝ ██╔═██╗ ██║" Cyan
Write-Color "  ██║     ╚██████╔╝     ██║     ██║  ██╗██║" Cyan
Write-Color "  ╚═╝      ╚══▀▀═╝      ╚═╝     ╚═╝  ╚═╝╚═╝" Cyan
Write-Color "  Post-Quantum PKI for E-Services" White
Write-Color "" White

# ── Prerequisite checks ──────────────────────────────────────────
Write-Color "[1/4] Checking prerequisites..." Yellow

if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    Write-Color "✗ Docker not found. Install from: https://docs.docker.com/get-docker/" Red
    Pause; exit 1
}

try {
    docker info 2>&1 | Out-Null
} catch {
    Write-Color "✗ Docker daemon not running. Please start Docker Desktop." Red
    Pause; exit 1
}

Write-Color "✓ Docker OK" Green

# ── Build & Start ─────────────────────────────────────────────────
Write-Color "[2/4] Building and starting all services..." Yellow
Write-Color "      (First build takes 5-10 min - liboqs compiles from source)" White
Write-Color "" White

docker compose up -d --build

# ── Health check ──────────────────────────────────────────────────
Write-Color "" White
Write-Color "[3/4] Waiting for services to become healthy..." Yellow

$Services = @(
    @{ Name="Portal";     Port=80;   Path="/health" },
    @{ Name="CA";         Port=8001; Path="/health" },
    @{ Name="OCSP";       Port=8002; Path="/ocsp/status" },
    @{ Name="CT Log";     Port=8003; Path="/ct/health" },
    @{ Name="Migration";  Port=8004; Path="/health" }
)

$Timeout = 120
$Elapsed = 0
$AllUp   = $false

while ($Elapsed -lt $Timeout) {
    $AllUp = $true
    foreach ($svc in $Services) {
        try {
            $r = Invoke-WebRequest -Uri "http://localhost:$($svc.Port)$($svc.Path)" -UseBasicParsing -TimeoutSec 3
            if ($r.StatusCode -ne 200) { $AllUp = $false; break }
        } catch { $AllUp = $false; break }
    }
    if ($AllUp) { break }
    Write-Host "  Waiting... ${Elapsed}s" -NoNewline
    Write-Host "`r" -NoNewline
    Start-Sleep 5
    $Elapsed += 5
}

Write-Color "" White

# ── Status report ─────────────────────────────────────────────────
Write-Color "[4/4] Service Status:" Yellow
Write-Color "" White

function Check-Service($name, $port, $path) {
    try {
        $r = Invoke-WebRequest -Uri "http://localhost:${port}${path}" -UseBasicParsing -TimeoutSec 5
        if ($r.StatusCode -eq 200) {
            Write-Color "  ✓ HEALTHY   $name  ->  http://localhost:$port" Green
        } else { throw }
    } catch {
        Write-Color "  ✗ UNREACHABLE  $name  ->  http://localhost:$port" Red
    }
}

Check-Service "Portal        " 80   "/health"
Check-Service "CA            " 8001 "/health"
Check-Service "OCSP Responder" 8002 "/ocsp/status"
Check-Service "CT Log        " 8003 "/ct/health"
Check-Service "Migration     " 8004 "/health"

Write-Color "" White
Write-Color "===========================================" Green
Write-Color "  PQ-PKI is running!" Green
Write-Color "" White
Write-Color "  Portal      ->  http://localhost" White
Write-Color "  Live Demo   ->  http://localhost/live-demo" Cyan
Write-Color "  CA API Docs ->  http://localhost:8001/docs" White
Write-Color "  TLS Sim     ->  http://localhost:8004/docs" White
Write-Color "" White
Write-Color "  Logs:  docker compose logs -f" White
Write-Color "  Stop:  docker compose down" White
Write-Color "===========================================" Green
Write-Color "" White

# Auto-open browser
Start-Process "http://localhost/live-demo"

Write-Color "Press any key to close..." Gray
$null = $Host.UI.RawUI.ReadKey("NoEcho,IncludeKeyDown")
