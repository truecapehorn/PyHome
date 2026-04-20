// Automatyczne wykrywanie platformy i ustawianie API_BASE_URL
// Adresy serwera:
//   Sieć lokalna:  192.168.1.101
//   Tailscale VPN: 100.x.x.x  (sprawdź: tailscale ip -4 na RPi)
const _LOCAL_HOST = "192.168.1.101";
const _TAILSCALE_HOST = "100.67.73.77"; // <- WPISZ SWÓJ ADRES TAILSCALE RPi

// Jeśli użytkownik ręcznie zapisał adres serwera — użyj go zamiast auto-wykrywania.
const _savedServerUrl = localStorage.getItem("pyhome_server_url");
const _savedApiKey    = localStorage.getItem("pyhome_api_key");

let apiUrl;
if (_savedServerUrl) {
  apiUrl = _savedServerUrl.replace(/\/$/, "") + "/api";
} else {
  const _hostname = window.location.hostname;
  if (_hostname === _LOCAL_HOST || _hostname === "127.0.0.1") {
    apiUrl = `http://${_LOCAL_HOST}:5000/api`;
  } else if (_hostname === _TAILSCALE_HOST) {
    apiUrl = `http://${_TAILSCALE_HOST}:5000/api`;
  } else {
    apiUrl = `http://${_hostname}:5000/api`;
  }
}

window.PYHOME_CONFIG = {
  API_BASE_URL: apiUrl,
  API_KEY: _savedApiKey || "pyhome-local-key",
};