#!/usr/bin/env bash
# deploy.sh — Deploy the Dono bot on a Linux VPS using Docker Compose
#
# Usage:
#   1. Clone/copy this repo to your VPS
#   2. cp .env.example .env && nano .env   (paste your bot token)
#   3. chmod +x deploy.sh && ./deploy.sh

set -euo pipefail

BOLD='\033[1m'
GREEN='\033[0;32m'
RED='\033[0;31m'
NC='\033[0m' # No Color

echo -e "${BOLD}🤖 Dono Bot — Deployment Script${NC}"
echo ""

# ── 1. Check for Docker ───────────────────────────────────────────────────────
if ! command -v docker &> /dev/null; then
    echo -e "${RED}Docker is not installed.${NC} Installing Docker..."
    curl -fsSL https://get.docker.com | sh
    sudo systemctl enable docker
    sudo systemctl start docker
    echo -e "${GREEN}Docker installed successfully.${NC}"
else
    echo -e "${GREEN}✓${NC} Docker is installed."
fi

# ── 2. Check for Docker Compose ───────────────────────────────────────────────
if ! docker compose version &> /dev/null; then
    echo -e "${RED}Docker Compose (v2) is not available.${NC}"
    echo "Please install Docker Compose: https://docs.docker.com/compose/install/"
    exit 1
else
    echo -e "${GREEN}✓${NC} Docker Compose is available."
fi

# ── 3. Check for .env ─────────────────────────────────────────────────────────
if [ ! -f .env ]; then
    echo -e "${RED}✗ .env file not found.${NC}"
    echo "  Run: cp .env.example .env"
    echo "  Then paste your Discord bot token into .env"
    exit 1
fi

if grep -q "paste-your-token-here" .env; then
    echo -e "${RED}✗ Bot token not configured.${NC}"
    echo "  Edit .env and replace 'paste-your-token-here' with your actual bot token."
    exit 1
fi

echo -e "${GREEN}✓${NC} .env file found and configured."

# ── 4. Build and start ────────────────────────────────────────────────────────
echo ""
echo -e "${BOLD}Building and starting the bot...${NC}"
docker compose up -d --build

echo ""
echo -e "${GREEN}${BOLD}✅ Dono is deployed and running!${NC}"
echo ""
echo "Useful commands:"
echo "  docker compose logs -f    # View live logs"
echo "  docker compose restart    # Restart the bot"
echo "  docker compose down       # Stop the bot"
echo "  docker compose up -d --build  # Rebuild after changes"
