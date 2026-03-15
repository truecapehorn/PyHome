#!/usr/bin/env bash
# ======================================================
# PyHome - Skrypt zatrzymujący serwer i klienta
# Użycie: bash stop_pyhome.sh
# ======================================================

RED='\033[0;31m'; GREEN='\033[0;32m'; YELLOW='\033[1;33m'; NC='\033[0m'
log_ok()   { echo -e "${GREEN}[OK]${NC}   $*"; }
log_info() { echo -e "${YELLOW}[INFO]${NC} $*"; }

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PIDS_FILE="$SCRIPT_DIR/.pyhome.pids"

echo ""
echo -e "${YELLOW}=== Zatrzymywanie PyHome ===${NC}"

# Zatrzymaj przez zapisane PID-y
if [[ -f "$PIDS_FILE" ]]; then
    read -r SERVER_PID CLIENT_PID < "$PIDS_FILE"
    for pid in $SERVER_PID $CLIENT_PID; do
        if kill -0 "$pid" 2>/dev/null; then
            kill "$pid" 2>/dev/null && log_info "Zatrzymano PID $pid." || true
        fi
    done
    rm -f "$PIDS_FILE"
fi

# Zwolnij porty na wszelki wypadek
kill_port() {
    local port="$1"
    if command -v fuser &>/dev/null; then
        fuser -k "${port}/tcp" 2>/dev/null || true
    elif command -v lsof &>/dev/null; then
        lsof -ti ":$port" 2>/dev/null | xargs kill -9 2>/dev/null || true
    fi
}
kill_port 5000
kill_port 5001

log_ok "PyHome zatrzymany."
echo ""
