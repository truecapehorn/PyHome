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

# Zatrzymaj przez zapisane PID-y (graceful, potem SIGKILL jeśli konieczne)
if [[ -f "$PIDS_FILE" ]]; then
    read -r SERVER_PID CLIENT_PID < "$PIDS_FILE"
    for pid in $SERVER_PID $CLIENT_PID; do
        if [[ -z "$pid" ]]; then
            continue
        fi
        if kill -0 "$pid" 2>/dev/null; then
            log_info "Zatrzymuję PID $pid..."
            kill "$pid" 2>/dev/null || true
            sleep 2
            if kill -0 "$pid" 2>/dev/null; then
                log_info "PID $pid nie zakończył się, wymuszam..."
                kill -9 "$pid" 2>/dev/null || true
            else
                log_info "Zatrzymano PID $pid."
            fi
        else
            log_info "PID $pid nie istnieje." 
        fi
    done
    rm -f "$PIDS_FILE"
fi

# Dodatkowy fallback: sprawdź procesy run.py i spróbuj je zamknąć
if command -v pgrep &>/dev/null; then
    PIDS=$(pgrep -f "server/run.py|client/run.py" || true)
    if [[ -n "$PIDS" ]]; then
        log_info "Zatrzymuję dodatkowe procesy: $PIDS"
        echo "$PIDS" | xargs -r kill 2>/dev/null || true
        sleep 1
        echo "$PIDS" | xargs -r kill -9 2>/dev/null || true
    fi
fi

log_ok "PyHome zatrzymany."
echo ""
