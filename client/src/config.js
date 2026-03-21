// Automatyczne wykrywanie platformy i ustawianie API_BASE_URL
// Adresy serwera:
//   Sieć lokalna:  192.168.1.101
//   Tailscale VPN: 100.x.x.x  (sprawdź: tailscale ip -4 na RPi)
const _LOCAL_HOST = "192.168.1.101";
const _TAILSCALE_HOST = "100.67.73.77"; // <- WPISZ SWÓJ ADRES TAILSCALE RPi

const _hostname = window.location.hostname;

let apiUrl;
if (_hostname === _LOCAL_HOST || _hostname === "127.0.0.1") {
  // Dostęp z sieci lokalnej lub localhost
  apiUrl = `http://${_LOCAL_HOST}:5000/api`;
} else if (_hostname === _TAILSCALE_HOST) {
  // Dostęp zdalny przez Tailscale VPN
  apiUrl = `http://${_TAILSCALE_HOST}:5000/api`;
} else {
  // Fallback — użyj hosta z którego otwarto stronę
  apiUrl = `http://${_hostname}:5000/api`;
}

window.PYHOME_CONFIG = {
  API_BASE_URL: apiUrl,
  API_KEY: "pyhome-local-key",
};