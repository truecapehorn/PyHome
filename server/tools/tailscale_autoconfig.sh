#!/usr/bin/env bash
set -euo pipefail

# tailscale_autoconfig.sh
# Skrypt do automatycznego podłączania Raspberry Pi do sieci Tailscale
# Używa auth key zapisanym w /etc/tailscale/authkey (plik) lub zmiennej środowiskowej TAILSCALE_AUTH_KEY
# Po poprawnym uruchomieniu usuwa plik z kluczem (jeśli istnieje) i tworzy plik flagi /var/lib/tailscale_autoconfig.done

DONE_FLAG=/var/lib/tailscale_autoconfig.done
AUTH_FILE=/etc/tailscale/authkey
HOSTNAME=${TAILSCALE_HOSTNAME:-myhome-rpi}

log(){ echo "[tailscale-autoconfig] $*"; }

if [[ $(id -u) -ne 0 ]]; then
  log "Proszę uruchomić jako root (sudo)." >&2
  exit 2
fi

if [[ -f "$DONE_FLAG" ]]; then
  log "Autokonfiguracja już wykonana (flag: $DONE_FLAG). Kończę.";
  exit 0
fi

# Pobierz klucz auth z pliku lub z env
if [[ -f "$AUTH_FILE" ]]; then
  KEY=$(cat "$AUTH_FILE")
  chmod 600 "$AUTH_FILE" || true
  log "Używam klucza z pliku $AUTH_FILE"
elif [[ -n "${TAILSCALE_AUTH_KEY:-}" ]]; then
  KEY="$TAILSCALE_AUTH_KEY"
  log "Używam klucza z TAILSCALE_AUTH_KEY"
else
  log "Brak klucza auth. Wygeneruj auth key w panelu Tailscale i zapisz go w $AUTH_FILE lub ustaw zmienną TAILSCALE_AUTH_KEY." >&2
  exit 3
fi

# Sprawdź instalację tailscale
if ! command -v tailscale >/dev/null 2>&1; then
  log "tailscale nie jest zainstalowany. Zainstaluj go przed uruchomieniem: curl -fsSL https://tailscale.com/install.sh | sh" >&2
  exit 4
fi

# Włącz demon tailscaled
systemctl enable --now tailscaled || true

# Uruchom tailscale up
set +e
tailscale up --authkey="$KEY" --hostname="$HOSTNAME" --accept-routes
RC=$?
set -e

if [[ $RC -ne 0 ]]; then
  log "tailscale up zwróciło kod $RC — sprawdź logi lub połączenie sieciowe." >&2
  exit $RC
fi

# Usuń plik auth dla bezpieczeństwa jeśli istniał
if [[ -f "$AUTH_FILE" ]]; then
  shred -u -z "$AUTH_FILE" 2>/dev/null || rm -f "$AUTH_FILE"
  log "Usunięto plik z kluczem $AUTH_FILE"
fi

# Utwórz flagę wykonania
mkdir -p "$(dirname "$DONE_FLAG")"
touch "$DONE_FLAG"
log "Autokonfiguracja zakończona pomyślnie. Flaga: $DONE_FLAG"

exit 0
