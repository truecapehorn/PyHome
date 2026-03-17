#!/usr/bin/env bash
# ======================================================
# PyHome - Skrypt startowy dla Linux / Raspberry Pi
# Uruchamia serwer (port 5000) i klienta (port 5001).
# Nie wymaga ręcznego wchodzenia do środowiska wirtualnego.
# Użycie: bash start_pyhome.sh
# ======================================================

# ---------- Kolory ----------
RED='\033[0;31m'; GREEN='\033[0;32m'; YELLOW='\033[1;33m'; CYAN='\033[0;36m'; NC='\033[0m'
log_ok()   { echo -e "${GREEN}[OK]${NC}   $*"; }
log_info() { echo -e "${YELLOW}[INFO]${NC} $*"; }
log_warn() { echo -e "${YELLOW}[WARN]${NC} $*"; }
log_err()  { echo -e "${RED}[ERROR]${NC} $*"; }

# ---------- Ścieżki ----------
# Zawsze katalog w którym leży ten skrypt - działa niezależnie od cwd.
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV_DIR="$SCRIPT_DIR/.venv"
VENV_PY="$VENV_DIR/bin/python"
VENV_PIP="$VENV_DIR/bin/pip"
REQS="$SCRIPT_DIR/server/requirements.txt"
SERVER_LOG="$SCRIPT_DIR/server.log"
CLIENT_LOG="$SCRIPT_DIR/client.log"

echo ""
echo -e "${CYAN}=== Uruchamianie Systemu PyHome (Linux) ===${NC}"
echo ""

# ---------- Znajdź Python 3.9+ zainstalowany w systemie ----------
find_system_python() {
    for cmd in python3.12 python3.11 python3.10 python3.9 python3 python; do
        if command -v "$cmd" &>/dev/null; then
            ok=$("$cmd" -c "import sys; print(sys.version_info >= (3,9))" 2>/dev/null || echo "False")
            if [[ "$ok" == "True" ]]; then
                echo "$cmd"
                return 0
            fi
        fi
    done
    return 1
}

# ---------- Sprawdź czy .venv jest poprawny dla Linuxa ----------
venv_is_valid_linux() {
    [[ -x "$VENV_PY" ]] || return 1
    local cfg="$VENV_DIR/pyvenv.cfg"
    if [[ -f "$cfg" ]]; then
        # Windowsowy venv ma ścieżkę C:\ lub Users\ w sekcji home =
        if grep -qi 'home\s*=.*[Cc]:\\' "$cfg" 2>/dev/null; then return 1; fi
        if grep -qi 'home\s*=.*\\\\' "$cfg"  2>/dev/null; then return 1; fi
    fi
    return 0
}

# ---------- Utwórz venv jeśli brak lub windowsowy ----------
if ! venv_is_valid_linux; then
    if [[ -d "$VENV_DIR" ]]; then
        log_warn "Wykryto niekompatybilne (windowsowe) środowisko wirtualne. Ignoruję je i tworzę linuxowe w tym samym katalogu."
        # Nie kasujemy windowsowego venv, po prostu nadpisujemy linuxowym
    fi

    SYS_PY=$(find_system_python || true)
    if [[ -z "$SYS_PY" ]]; then
        log_err "Nie znaleziono Pythona 3.9+."
        echo "  Zainstaluj: sudo apt update && sudo apt install python3 python3-venv python3-pip"
        exit 1
    fi

    log_info "Tworzę środowisko wirtualne przez: $SYS_PY"
    "$SYS_PY" -m venv "$VENV_DIR"
    if [[ ! -x "$VENV_PY" ]]; then
        log_err "Nie udało się utworzyć .venv"
        echo "  Spróbuj: sudo apt install python3-venv"
        exit 1
    fi
    log_ok "Środowisko wirtualne gotowe."
else
    log_info "Środowisko wirtualne (.venv) już istnieje."
fi

# ---------- Zainstaluj/zaktualizuj zależności ----------
log_info "Aktualizuję pip i instaluję zależności (może chwilę potrwać)..."
"$VENV_PIP" install --upgrade pip -q
"$VENV_PIP" install -r "$REQS" -q
if [[ $? -ne 0 ]]; then
    log_err "Instalacja zależności nie powiodła się."
    echo "  Sprawdź błędy powyżej. Na RPI może brakować: sudo apt install python3-dev libffi-dev"
    exit 1
fi
log_ok "Zależności gotowe."

# ---------- Zabij istniejące procesy na portach 5000 i 5001 ----------
kill_port() {
    local port="$1"
    # fuser dostępny przez package psmisc; fallback: lsof
    if command -v fuser &>/dev/null; then
        fuser -k "${port}/tcp" 2>/dev/null && log_info "Zwolniono port $port." || true
    elif command -v lsof &>/dev/null; then
        local pids
        pids=$(lsof -ti ":$port" 2>/dev/null || true)
        if [[ -n "$pids" ]]; then
            echo "$pids" | xargs kill -9 2>/dev/null || true
            log_info "Zwolniono port $port."
        fi
    fi
}
kill_port 5000
kill_port 5001
sleep 1

# ---------- Uruchom serwer w tle ----------
log_info "Startuję PyHome Server (port 5000)..."
"$VENV_PY" "$SCRIPT_DIR/server/run.py" > "$SERVER_LOG" 2>&1 &
SERVER_PID=$!
log_ok "Server uruchomiony (PID $SERVER_PID). Logi: server.log"

# ---------- Czekaj aż serwer będzie gotowy (TCP na porcie 5000) ----------
log_info "Czekam na gotowość serwera..."
TIMEOUT=60
ELAPSED=0
READY=0
while [[ $ELAPSED -lt $TIMEOUT ]]; do
    if (echo > /dev/tcp/127.0.0.1/5000) 2>/dev/null; then
        READY=1
        break
    fi
    # Sprawdź czy proces nie padł
    if ! kill -0 "$SERVER_PID" 2>/dev/null; then
        log_err "Serwer zakończył się nieoczekiwanie. Sprawdź server.log:"
        tail -20 "$SERVER_LOG"
        exit 1
    fi
    sleep 1
    ELAPSED=$((ELAPSED + 1))
done

if [[ $READY -eq 0 ]]; then
    log_err "Serwer nie uruchomił się w ciągu ${TIMEOUT}s. Sprawdź server.log:"
    tail -20 "$SERVER_LOG"
    exit 1
fi
log_ok "Server gotowy."

# ---------- Uruchom klienta w tle ----------
log_info "Startuję PyHome Client (port 5001)..."
"$VENV_PY" "$SCRIPT_DIR/client/run.py" > "$CLIENT_LOG" 2>&1 &
CLIENT_PID=$!
log_ok "Client uruchomiony (PID $CLIENT_PID). Logi: client.log"

# ---------- Podsumowanie ----------
LOCAL_IP=$(hostname -I 2>/dev/null | awk '{print $1}' || echo "127.0.0.1")
echo ""
echo -e "${CYAN}---------------------------------------------${NC}"
echo -e "${GREEN}  System uruchomiony!${NC}"
echo -e "  Panel admina:  http://${LOCAL_IP}:5000"
echo -e "  Klient:        http://${LOCAL_IP}:5001"
echo ""
echo -e "  Logi:  tail -f server.log   tail -f client.log"
echo -e "  Zatrzymaj: Ctrl+C  lub  kill $SERVER_PID $CLIENT_PID"
echo -e "${CYAN}---------------------------------------------${NC}"
echo ""

# ---------- Autostart: utwórz plik PID do stop_pyhome.sh ----------
echo "$SERVER_PID $CLIENT_PID" > "$SCRIPT_DIR/.pyhome.pids"

# ---------- Trap: Ctrl+C lub EXIT zabija oba procesy ----------
cleanup() {
    echo ""
    log_info "Zamykanie PyHome..."
    kill "$SERVER_PID" "$CLIENT_PID" 2>/dev/null || true
    rm -f "$SCRIPT_DIR/.pyhome.pids"
    log_ok "Procesy zatrzymane."
}
trap cleanup EXIT INT TERM

# Czekaj na oba procesy (blokujące - terminal trzyma system)
wait "$SERVER_PID" "$CLIENT_PID"

