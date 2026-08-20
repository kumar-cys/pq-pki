<#
.SYNOPSIS
PQ-PKI System Startup Script for Windows PowerShell
#>

$ErrorActionPreference = "Stop"

$ColorTitle = "Cyan"
$ColorSuccess = "Green"
$ColorWarning = "Yellow"
$ColorError = "Red"
$ColorDefault = "White"

function Write-StyledLine ($text, $color) {
    Write-Host $text -ForegroundColor $color
}

Write-StyledLine "============================================" $ColorTitle
Write-StyledLine "     PQ-PKI System Startup Script           " $ColorTitle
Write-StyledLine "============================================" $ColorTitle
Write-Host ""

# ── 1. Check prerequisites ────────────────────────────────────────────────────
Write-Host "[1/4] Checking prerequisites..." -ForegroundColor $ColorDefault

try {
    $dockerCheck = docker --version 2>&1
    if ($LASTEXITCODE -ne 0) { throw "Docker failed" }
    Write-StyledLine "[OK] Docker installed: $dockerCheck" $ColorSuccess
}
catch {
    Write-StyledLine "[ERR] Docker not found. Please install Docker Desktop for Windows." $ColorError
    exit 1
}

try {
    $composeCheck = docker compose version --short 2>&1
    if ($LASTEXITCODE -ne 0) { throw "Docker Compose failed" }
    Write-StyledLine "[OK] Docker Compose installed: $composeCheck" $ColorSuccess
}
catch {
    Write-StyledLine "[ERR] Docker Compose not found. Please ensure it's installed." $ColorError
    exit 1
}

# ── 2. Build images ───────────────────────────────────────────────────────────
Write-Host "`n[2/4] Building Docker images..." -ForegroundColor $ColorDefault
docker compose build --quiet
Write-StyledLine "[OK] All images built." $ColorSuccess

# ── 3. Start services ─────────────────────────────────────────────────────────
Write-Host "`n[3/4] Starting all services..." -ForegroundColor $ColorDefault
docker compose up -d
Write-StyledLine "[OK] Services launched." $ColorSuccess

# ── 4. Wait for health checks ─────────────────────────────────────────────────
Write-Host "`n[4/4] Waiting for health checks to pass..." -ForegroundColor $ColorDefault

$services = @{
    "CA"        = "http://localhost:8001/health"
    "CT-Log"    = "http://localhost:8003/ct/root"
    "Migration" = "http://localhost:8004/health"
    "Portal"    = "http://localhost:8005/health"
    "OCSP"      = "http://localhost:8002/ocsp/status"
    "Nginx"     = "http://localhost/nginx-health"
}

foreach ($name in $services.Keys) {
    $url = $services[$name]
    Write-Host "  Waiting for $name..." -NoNewline
    $max = 30
    $ready = $false
    for ($i = 1; $i -le $max; $i++) {
        try {
            # Catching the exception is necessary to ignore connection refused errors
            $response = Invoke-WebRequest -Uri $url -UseBasicParsing -TimeoutSec 2 -ErrorAction SilentlyContinue
            if ($response.StatusCode -lt 400) {
                Write-StyledLine " [OK] Ready" $ColorSuccess
                $ready = $true
                break
            }
        }
        catch {
            # Ignore and wait
        }
        if ($i -eq $max) {
            Write-StyledLine " [WARN] Not responding (may still be starting)" $ColorWarning
        }
        Start-Sleep -Seconds 2
    }
}

# ── Status table ───────────────────────────────────────────────────────────────
Write-Host "`n"
Write-StyledLine "+------------------------------------------------------+" $ColorTitle
Write-StyledLine "|           PQ-PKI System Ready                        |" $ColorTitle
Write-StyledLine "+------------------------------------------------------+" $ColorTitle
Write-Host "|" -ForegroundColor $ColorTitle -NoNewline
Write-Host "  $("{0,-26}" -f 'Service')  $("{0,-26}" -f 'URL')  " -NoNewline
Write-Host "|" -ForegroundColor $ColorTitle
Write-StyledLine "+------------------------------------------------------+" $ColorTitle

$tableRows = @(
    @("Portal", "http://localhost"),
    @("CA API", "http://localhost:8001/docs"),
    @("OCSP API", "http://localhost:8002/docs"),
    @("CT Log API", "http://localhost:8003/docs"),
    @("Migration API", "http://localhost:8004/docs"),
    @("Portal API", "http://localhost:8005/docs")
)

foreach ($row in $tableRows) {
    Write-Host "|" -ForegroundColor $ColorTitle -NoNewline
    Write-Host "  $("{0,-26}" -f $row[0])  $("{0,-26}" -f $row[1])  " -NoNewline
    Write-Host "|" -ForegroundColor $ColorTitle
}

Write-StyledLine "+------------------------------------------------------+" $ColorTitle
Write-Host "`n"
Write-StyledLine "[START] PQ-PKI System Ready!" $ColorSuccess
Write-Host "`n"
