// PyHome Mobile — standalone config
//
// Plik ten zastępuje dynamicznie serwowany config.js z client/run.py.
// Odczytuje ustawienia z localStorage (zapisane przez modal "Ustawienia połączenia").
//
//   pyhome_server_url  — np. "http://192.168.1.101:5000" lub adres Tailscale
//   pyhome_api_key     — klucz API z panelu serwera

(function () {
  const _serverUrl = localStorage.getItem("pyhome_server_url") || "";
  const _apiKey    = localStorage.getItem("pyhome_api_key")    || "";

  window.PYHOME_CONFIG = {
    // null = serwer nie skonfigurowany → app.js pokaże modal ustawień
    API_BASE_URL: _serverUrl ? _serverUrl.replace(/\/$/, "") + "/api" : null,
    API_KEY:      _apiKey || "",
    _standalone:  true,   // flaga: tryb mobilny bez Flask
  };
})();
