#!/usr/bin/env bash
# ═══════════════════════════════════════════════════════════════
#  PQ-PKI Quick Start — macOS / Linux
#  Usage: chmod +x start.sh && ./start.sh
# ═══════════════════════════════════════════════════════════════

set -e
cd "$(dirname "$0")"

GREEN='\033[0;32m'; YELLOW='\033[1;33m'; RED='\033[0;31m'; CYAN='\033[0;36m'; NC='\033[0m'

echo -e "${CYAN}"
echo "  ██████╗  ██████╗       ██████╗ ██╗  ██╗██╗"
echo "  ██╔══██╗██╔═══██╗     ██╔══██╗██║ ██╔╝██║"
echo "  ██████╔╝██║   ██║     ██████╔╝█████╔╝ ██║"
echo "  ██╔═══╝ ██║▄▄ ██║     ██╔═══╝ ██╔═██╗ ██║"
echo "  ██║     ╚██████╔╝     ██║     ██║  ██╗██║"
echo "  ╚═╝      ╚══▀▀═╝      ╚═╝     ╚═╝  ╚═╝╚═╝"
echo -e "  Post-Quantum PKI for E-Services${NC}"
echo ""

# ── Prerequisite checks ──────────────────────────────────────────
echo -e "${YELLOW}[1/4] Checking prerequisites...${NC}"

if ! command -v docker &>/dev/null; then
  echo -e "${RED}✗ Docker not found. Install from https://docs.docker.com/get-docker/${NC}"; exit 1
fi

if ! docker info &>/dev/null; then
  echo -e "${RED}✗ Docker daemon not running. Please start Docker Desktop.${NC}"; exit 1
fi

if ! docker compose version &>/dev/null 2>&1; then
  echo -e "${RED}✗ Docker Compose not found. Update Docker Desktop to v2+${NC}"; exit 1
fi

echo -e "${GREEN}✓ Docker OK${NC}"

# ── Build & Start ─────────────────────────────────────────────────
echo -e "${YELLOW}[2/4] Building and starting all services...${NC}"
echo -e "      (First build takes 5–10 min — liboqs compiles from source)"
echo ""

docker compose up -d --build

# ── Health check ──────────────────────────────────────────────────
echo ""
echo -e "${YELLOW}[3/4] Waiting for services to become healthy...${NC}"

SERVICES=("pq-ca:8001" "ocsp-1:8002" "ct-log:8003" "pq-migration:8004" "pq-portal:8005")
TIMEOUT=120
ELAPSED=0

until [ $ELAPSED -ge $TIMEOUT ]; do
  ALL_UP=true
  for SVC in "${SERVICES[@]}"; do
    NAME="${SVC%%:*}"
    PORT="${SVC##*:}"
    if ! curl -sf "http://localhost:${PORT}/health" &>/dev/null; then
      ALL_UP=false
    fi
  done
  if $ALL_UP; then break; fi
  printf "  Waiting... %ds\r" $ELAPSED
  sleep 5
  ELAPSED=$((ELAPSED + 5))
done

echo ""

# ── Status report ─────────────────────────────────────────────────
echo -e "${YELLOW}[4/4] Service Status:${NC}"
echo ""
check() {
  local name=$1 url=$2
  if curl -sf "$url" &>/dev/null; then
    echo -e "  ${GREEN}✓ HEALTHY${NC}  $name  →  $url"
  else
    echo -e "  ${RED}✗ UNREACHABLE${NC}  $name  →  $url"
  fi
}

check "Portal         " "http://localhost/health"
check "CA             " "http://localhost:8001/health"
check "OCSP Responder " "http://localhost:8002/ocsp/status"
check "CT Log         " "http://localhost:8003/ct/health"
check "Migration      " "http://localhost:8004/health"

echo ""
echo -e "${GREEN}══════════════════════════════════════════${NC}"
echo -e "${GREEN}  PQ-PKI is running!${NC}"
echo ""
echo -e "  🌐 Portal      →  ${CYAN}http://localhost${NC}"
echo -e "  🎬 Live Demo   →  ${CYAN}http://localhost/live-demo${NC}"
echo -e "  📋 CA API Docs →  ${CYAN}http://localhost:8001/docs${NC}"
echo -e "  📋 TLS Sim     →  ${CYAN}http://localhost:8004/docs${NC}"
echo ""
echo -e "  Logs:  docker compose logs -f"
echo -e "  Stop:  docker compose down"
echo -e "${GREEN}══════════════════════════════════════════${NC}"
echo ""

# Auto-open browser on macOS
if command -v open &>/dev/null; then
  open "http://localhost/live-demo"
fi
