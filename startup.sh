#!/usr/bin/env bash
# startup.sh — PQ-PKI system initialisation script

set -e

GREEN="\033[0;32m"
YELLOW="\033[1;33m"
RED="\033[0;31m"
CYAN="\033[0;36m"
BOLD="\033[1m"
RESET="\033[0m"

echo -e "${BOLD}${CYAN}============================================${RESET}"
echo -e "${BOLD}${CYAN}     PQ-PKI System Startup Script           ${RE

SET}"
echo -e "${BOLD}${CYAN}============================================${RESET}\n"

# ── 1. Check prerequisites ────────────────────────────────────────────────────
echo -e "${BOLD}[1/4] Checking prerequisites...${RESET}"

if ! command -v docker &> /dev/null; then
    echo -e "${RED}✗ Docker not found. Please install Docker Desktop.${RESET}"
    exit 1
fi

if ! docker compose version &> /dev/null; then
    echo -e "${RED}✗ Docker Compose not found. Please install Docker Compose v2+.${RESET}"
    exit 1
fi

echo -e "${GREEN}✓ Docker $(docker --version | awk '{print $3}' | tr -d ',')${RESET}"
echo -e "${GREEN}✓ Docker Compose $(docker compose version --short)${RESET}"

# ── 2. Build images ───────────────────────────────────────────────────────────
echo -e "\n${BOLD}[2/4] Building Docker images...${RESET}"
docker compose build --quiet
echo -e "${GREEN}✓ All images built.${RESET}"

# ── 3. Start services ─────────────────────────────────────────────────────────
echo -e "\n${BOLD}[3/4] Starting all services...${RESET}"
docker compose up -d
echo -e "${GREEN}✓ Services launched.${RESET}"

# ── 4. Wait for health checks ─────────────────────────────────────────────────
echo -e "\n${BOLD}[4/4] Waiting for health checks to pass...${RESET}"

declare -A SERVICES=(
    ["CA"]="http://localhost:8001/health"
    ["CT-Log"]="http://localhost:8003/ct/root"
    ["Migration"]="http://localhost:8004/health"
    ["Portal"]="http://localhost:8005/health"
    ["OCSP"]="http://localhost:8002/ocsp/status"
    ["Nginx"]="http://localhost/nginx-health"
)

for name in "${!SERVICES[@]}"; do
    url="${SERVICES[$name]}"
    echo -n "  Waiting for $name..."
    max=30
    for i in $(seq 1 $max); do
        if curl -s -f "$url" > /dev/null 2>&1; then
            echo -e " ${GREEN}✓ Ready${RESET}"
            break
        fi
        if [ "$i" -eq "$max" ]; then
            echo -e " ${YELLOW}⚠ Not responding (may still be starting)${RESET}"
        fi
        sleep 2
    done
done

# ── Status table ───────────────────────────────────────────────────────────────
echo -e "\n${BOLD}${CYAN}╔══════════════════════════════════════════════════════╗${RESET}"
echo -e "${BOLD}${CYAN}║           PQ-PKI System Ready                        ║${RESET}"
echo -e "${BOLD}${CYAN}╠══════════════════════════════════════════════════════╣${RESET}"
printf "${BOLD}${CYAN}║${RESET}  %-26s  %-26s  ${BOLD}${CYAN}║${RESET}\n" "Service" "URL"
echo -e "${BOLD}${CYAN}╠══════════════════════════════════════════════════════╣${RESET}"
printf "${BOLD}${CYAN}║${RESET}  %-26s  %-26s  ${BOLD}${CYAN}║${RESET}\n" "Portal" "http://localhost"
printf "${BOLD}${CYAN}║${RESET}  %-26s  %-26s  ${BOLD}${CYAN}║${RESET}\n" "CA API" "http://localhost:8001/docs"
printf "${BOLD}${CYAN}║${RESET}  %-26s  %-26s  ${BOLD}${CYAN}║${RESET}\n" "OCSP API" "http://localhost:8002/docs"
printf "${BOLD}${CYAN}║${RESET}  %-26s  %-26s  ${BOLD}${CYAN}║${RESET}\n" "CT Log API" "http://localhost:8003/docs"
printf "${BOLD}${CYAN}║${RESET}  %-26s  %-26s  ${BOLD}${CYAN}║${RESET}\n" "Migration API" "http://localhost:8004/docs"
printf "${BOLD}${CYAN}║${RESET}  %-26s  %-26s  ${BOLD}${CYAN}║${RESET}\n" "Portal API" "http://localhost:8005/docs"
echo -e "${BOLD}${CYAN}╚══════════════════════════════════════════════════════╝${RESET}"
echo -e "\n${BOLD}${GREEN}🚀 PQ-PKI System Ready!${RESET}\n"
