const config = window.PYHOME_CONFIG;

// ============================================================
// Sesja użytkownika (localStorage)
// ============================================================
function getSession() {
  try {
    const raw = localStorage.getItem("pyhome_session");
    return raw ? JSON.parse(raw) : null;
  } catch { return null; }
}

function setSession(data) {
  localStorage.setItem("pyhome_session", JSON.stringify(data));
  // Aktualizuj klucz API z sesji
  if (data && data.api_key) config.API_KEY = data.api_key;
}

function clearSession() {
  localStorage.removeItem("pyhome_session");
}

function hasPermission(key) {
  const s = getSession();
  if (!s) return false;
  if (s.role === "admin") return true;
  return s.permissions ? !!s.permissions[key] : false;
}

// Sprawdzenie sesji przy starcie
const savedSession = getSession();
if (savedSession && savedSession.api_key) {
  config.API_KEY = savedSession.api_key;
} else {
  const fallbackKey = localStorage.getItem("pyhome_api_key");
  if (fallbackKey) config.API_KEY = fallbackKey;
}

// Jeden obiekt stanu dla całego dashboardu (prosty model bez frameworka).
const state = {
  rooms: [],
  scenes: [],
  groups: [],
  automations: [],
  schedules: [],
  logs: [],
  stats: {},
  amplifier: [],
  miboxes: [],
  yamaha_enabled: true,
  mibox_enabled: true,
  blebox_enabled: true,
  yeelight_enabled: true,
  fatek_plc_enabled: true,
  weather: null,
  activeRoomTab: "all",
};
// Mapa: deviceId -> { timerId, intervalMs }, aby nie tworzyć duplikatów timerów.
const sensorRefreshTimers = new Map();
const deviceActionQueue = new Map();
const activeMomentaryButtons = new Map();
const activeDimmers = new Map();
const dimmerPreviewBrightness = new Map();
const dimmerRequestTimers = new Map();
const DEVICE_STATE_POLL_INTERVAL_MS = 12000; // Interwał odpytywania stanów urządzeń (jeśli nie ma aktywnych interakcji).
const FULL_DASHBOARD_REFRESH_INTERVAL_MS = 45000; // Co jaki czas odświeżać cały dashboard, nawet bez zdarzeń (np. dla aktualizacji statystyk).
const DEVICE_STATE_POLL_COOLDOWN_AFTER_CONTROL_MS = 1500;

// Konwersja % (0–80) na wartość w dB dla amplitunera Yamaha.
// Wzór: dB = -80 + 0.96 * pct (kalibracja: 0%=-80dB, 80%=-3dB)
function volPctToDb(pct) {
  const db = -80 + 0.96 * Number(pct);
  return Math.round(db * 2) / 2; // zaokrągl do 0.5 dB
}

// Cache referencji do elementów DOM, żeby nie wyszukiwać ich wielokrotnie.
const elements = {
  shell: document.querySelector(".shell"),
  homeName: document.getElementById("home-name"),
  homeAddress: document.getElementById("home-address"),
  connectionMode: document.getElementById("connection-mode"),
  lastSync: document.getElementById("last-sync"),
  headerStats: document.getElementById("header-stats"),
  stats: document.getElementById("stats"),
  roomsGrid: document.getElementById("rooms-grid"),
  scenesList: document.getElementById("scenes-list"),
  schedulesList: document.getElementById("schedules-list"),
  logsList: document.getElementById("logs-list"),
  refreshButton: document.getElementById("refresh-button"),
  modalLogs: document.getElementById("modal-logs"),
  modalTemperature: document.getElementById("modal-temperature"),
  modalSceneEditor: document.getElementById("modal-scene-editor"),
  modalScheduleEditor: document.getElementById("modal-schedule-editor"),
  modalGroupEditor: document.getElementById("modal-group-editor"),
  modalYamaha: document.getElementById("modal-yamaha"),
  modalWeather: document.getElementById("modal-weather"),
  modalDeviceTimer: document.getElementById("modal-device-timer"),
  modalWriteValue: document.getElementById("modal-write-value"),
  groupsList: document.getElementById("groups-list"),
  automationsList: document.getElementById("automations-list"),
  modalAutomationEditor: document.getElementById("modal-automation-editor"),
  wsStatus: document.getElementById("ws-status"),
  modalScenes: document.getElementById("modal-scenes"),
  modalGroups: document.getElementById("modal-groups"),
  modalAutomations: document.getElementById("modal-automations"),
  modalSchedules: document.getElementById("modal-schedules"),
};

let noticeTimer = null;
const noticeElement = createNoticeElement();
let deviceStatePollInFlight = false;
let lastManualControlAt = 0;

// ============================================================
// Logowanie klienta
// ============================================================
const loginOverlay = document.getElementById("login-overlay");
const mainApp = document.getElementById("main-app");

function showApp() {
  loginOverlay.hidden = true;
  mainApp.hidden = false;
  const session = getSession();
  const userDisplay = document.getElementById("user-display");
  if (session && userDisplay) {
    userDisplay.textContent = `👤 ${session.username} (${session.role})`;
  }
  // Ukryj przyciski edycji w zależności od uprawnień
  const addSceneBtn = document.getElementById("add-scene-button");
  const addGroupBtn = document.getElementById("add-group-button");
  const addAutomationBtn = document.getElementById("add-automation-button");
  if (addSceneBtn) addSceneBtn.hidden = !hasPermission("can_edit_scenes");
  if (addGroupBtn) addGroupBtn.hidden = !hasPermission("can_edit_groups");
  if (addAutomationBtn) addAutomationBtn.hidden = !hasPermission("can_edit_automations");
  const addScheduleBtn = document.getElementById("add-schedule-button");
  if (addScheduleBtn) addScheduleBtn.hidden = !hasPermission("can_edit_schedules");
  // Dla zwykłego usera ukryj możliwość klikania w nazwę domu
  const homeNameEl = document.getElementById("home-name");
  if (homeNameEl) {
    homeNameEl.classList.remove("home-name-clickable");
    homeNameEl.title = "";
    homeNameEl.style.cursor = "default";
  }
}

function showLogin() {
  loginOverlay.hidden = false;
  mainApp.hidden = true;
  // Pobierz i wyświetl wersję aplikacji
  const versionEl = document.getElementById("login-app-version");
  if (versionEl && !versionEl.dataset.loaded) {
    const serverBase = config.API_BASE_URL.replace(/\/api$/, "");
    fetch(`${serverBase}/api/version`)
      .then((r) => r.json())
      .then((data) => { if (versionEl) { versionEl.textContent = `Wersja: ${data.version || "n/d"}`; versionEl.dataset.loaded = "1"; } })
      .catch(() => {});
  }
}

document.getElementById("login-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const errorEl = document.getElementById("login-error");
  errorEl.hidden = true;
  const username = document.getElementById("login-username").value.trim();
  const password = document.getElementById("login-password").value;
  try {
    const serverBase = config.API_BASE_URL.replace(/\/api$/, "");
    const resp = await fetch(`${serverBase}/api/auth/login`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ username, password }),
    });
    const data = await resp.json();
    if (!resp.ok) {
      errorEl.textContent = data.error || "Błąd logowania.";
      errorEl.hidden = false;
      return;
    }
    setSession(data);
    showApp();
    bootstrapDashboard();
    initSocketIO();
    startDeviceStatePoll();
  } catch (err) {
    errorEl.textContent = "Brak połączenia z serwerem.";
    errorEl.hidden = false;
  }
});

document.getElementById("btn-logout").addEventListener("click", () => {
  clearSession();
  showLogin();
  document.getElementById("login-username").value = "";
  document.getElementById("login-password").value = "";
});

document.getElementById("btn-change-password").addEventListener("click", () => {
  document.getElementById("change-pw-error").hidden = true;
  document.getElementById("cp-current").value = "";
  document.getElementById("cp-new").value = "";
  document.getElementById("cp-confirm").value = "";
  openModal(document.getElementById("modal-change-password"));
});

document.getElementById("change-password-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const errorEl = document.getElementById("change-pw-error");
  errorEl.hidden = true;
  const session = getSession();
  const currentPw = document.getElementById("cp-current").value;
  const newPw = document.getElementById("cp-new").value;
  const confirmPw = document.getElementById("cp-confirm").value;
  if (newPw !== confirmPw) {
    errorEl.textContent = "Nowe hasło i potwierdzenie nie są identyczne.";
    errorEl.hidden = false;
    return;
  }
  try {
    const serverBase = config.API_BASE_URL.replace(/\/api$/, "");
    const resp = await fetch(`${serverBase}/api/auth/change-password`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        username: session.username,
        current_password: currentPw,
        new_password: newPw,
      }),
    });
    const data = await resp.json();
    if (!resp.ok) {
      errorEl.textContent = data.error || "Błąd zmiany hasła.";
      errorEl.hidden = false;
      return;
    }
    closeModal(document.getElementById("modal-change-password"));
    showNotice("Hasło zostało zmienione.", "success");
  } catch {
    errorEl.textContent = "Brak połączenia z serwerem.";
    errorEl.hidden = false;
  }
});

window.addEventListener("pointerup", (event) => releaseMomentaryPointer(event.pointerId));
window.addEventListener("pointercancel", (event) => releaseMomentaryPointer(event.pointerId));
window.addEventListener("blur", () => releaseAllMomentaryButtons());
document.addEventListener("visibilitychange", () => {
  if (document.hidden) {
    releaseAllMomentaryButtons();
  }
});

// ============================================================
// Ustawienia połączenia (adres serwera + klucz API)
// ============================================================
document.getElementById("btn-open-api-key").addEventListener("click", () => {
  document.getElementById("server-url-input").value =
    localStorage.getItem("pyhome_server_url") || config.API_BASE_URL.replace(/\/api$/, "");
  document.getElementById("api-key-input").value = config.API_KEY || "";
  const testResult = document.getElementById("server-test-result");
  testResult.hidden = true;
  testResult.textContent = "";
  openModal(document.getElementById("modal-api-key"));
});

// Przycisk "Testuj połączenie"
document.getElementById("btn-test-connection").addEventListener("click", async () => {
  const urlInput = document.getElementById("server-url-input").value.trim();
  const testResult = document.getElementById("server-test-result");
  testResult.hidden = false;
  testResult.className = "settings-test-result settings-test-pending";
  testResult.textContent = "Sprawdzam połączenie...";
  if (!urlInput) {
    testResult.className = "settings-test-result settings-test-error";
    testResult.textContent = "❌ Wpisz adres serwera.";
    return;
  }
  const testUrl = urlInput.replace(/\/$/, "") + "/api/health";
  try {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 5000);
    const resp = await fetch(testUrl, { signal: controller.signal });
    clearTimeout(timer);
    if (!resp.ok) {
      testResult.className = "settings-test-result settings-test-error";
      testResult.textContent = `❌ Serwer odpowiedział błędem HTTP ${resp.status}.`;
      return;
    }
    const data = await resp.json();
    if (data && data.status === "ok") {
      testResult.className = "settings-test-result settings-test-ok";
      testResult.textContent = `✅ Połączenie OK — serwer odpowiada (tryb: ${data.mode || "?"}).`;
    } else {
      testResult.className = "settings-test-result settings-test-error";
      testResult.textContent = "❌ Odpowiedź serwera jest nieprawidłowa — to nie jest PyHome.";
    }
  } catch (err) {
    testResult.className = "settings-test-result settings-test-error";
    testResult.textContent = `❌ Brak połączenia: ${err.message}`;
  }
});

document.getElementById("api-key-form").addEventListener("submit", (e) => {
  e.preventDefault();
  const newUrl = document.getElementById("server-url-input").value.trim();
  const newKey = document.getElementById("api-key-input").value.trim();
  if (newUrl) {
    localStorage.setItem("pyhome_server_url", newUrl);
    config.API_BASE_URL = newUrl.replace(/\/$/, "") + "/api";
  }
  if (newKey && newKey.length >= 8) {
    config.API_KEY = newKey;
    localStorage.setItem("pyhome_api_key", newKey);
    const session = getSession();
    if (session) {
      session.api_key = newKey;
      setSession(session);
    } else {
      localStorage.setItem("pyhome_api_key", newKey);
    }
  }
  closeModal(document.getElementById("modal-api-key"));
  showNotice("Ustawienia połączenia zapisane.", "success");
});

elements.refreshButton.addEventListener("click", () => bootstrapDashboard());

// Przyciski szybkiej nawigacji.
document.getElementById("nav-yamaha").addEventListener("click", () => openYamahaModal());
document.getElementById("nav-logs").addEventListener("click", () => openLogsModal());
document.getElementById("nav-scenes").addEventListener("click", () => openModal(elements.modalScenes));
document.getElementById("nav-groups").addEventListener("click", () => openModal(elements.modalGroups));
document.getElementById("nav-automations").addEventListener("click", () => openModal(elements.modalAutomations));
document.getElementById("nav-schedules").addEventListener("click", () => openModal(elements.modalSchedules));
// Widget pogody – klik otwiera prognozę
document.getElementById("weather-widget").addEventListener("click", () => openWeatherModal());
document.getElementById("add-scene-button").addEventListener("click", () => openSceneEditor(null));
document.getElementById("add-schedule-button").addEventListener("click", () => openScheduleEditor(null));
document.getElementById("add-group-button").addEventListener("click", () => openGroupEditor(null));
document.getElementById("add-automation-button").addEventListener("click", () => openAutomationEditor(null));

// Formularz timera urządzenia.
document.getElementById("device-timer-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  await saveDeviceTimer();
});
document.getElementById("write-value-form")?.addEventListener("submit", async (e) => {
  e.preventDefault();
  await sendWriteValue();
});

// Zamknięcie modala przez przycisk ✕.
document.querySelectorAll(".modal-close[data-close]").forEach((btn) => {
  btn.addEventListener("click", () => closeModal(document.getElementById(btn.dataset.close)));
});

// Zamknięcie modala przez kliknięcie tła.
document.querySelectorAll(".modal-overlay").forEach((overlay) => {
  overlay.addEventListener("click", (e) => {
    if (e.target === overlay) closeModal(overlay);
  });
});

// Formularz zapisu sceny.
document.getElementById("scene-editor-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  await saveSceneFromForm();
});

// Formularz zapisu harmonogramu.
document.getElementById("schedule-editor-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  await saveScheduleFromForm();
});

// Formularz zapisu grupy.
document.getElementById("group-editor-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  await saveGroupFromForm();
});

// Formularz zapisu akcji (automatyzacji).
document.getElementById("automation-editor-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  await saveAutomationFromForm();
});

// Pokaż/ukryj pole wartości progowej w zależności od typu wyzwalacza.
document.getElementById("automation-trigger-type").addEventListener("change", (e) => {
  const isTemp = e.target.value === "temp_above" || e.target.value === "temp_below";
  const isMeter = e.target.value === "meter_above" || e.target.value === "meter_below";
  document.getElementById("automation-trigger-value-group").hidden = !(isTemp || isMeter);
  const label = document.getElementById("automation-trigger-value-label");
  if (label) label.textContent = isTemp ? "Wartość progowa (°C)" : "Wartość progowa";
});

// Przyciski zakresu wykresu temperatury.
document.querySelectorAll(".chart-range-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".chart-range-btn").forEach((b) => b.classList.remove("is-active"));
    btn.classList.add("is-active");
    activeTemperatureRange = btn.dataset.range;
    loadTemperatureChart();
  });
});

// Wspólny helper do wszystkich uwierzytelnionych zapytań do API backendu.
async function api(path, options = {}) {
  const response = await fetch(`${config.API_BASE_URL}${path}`, {
    ...options,
    headers: {
      "Content-Type": "application/json",
      "X-API-Key": config.API_KEY,
      ...(options.headers || {}),
    },
  });

  if (!response.ok) {
    let errorMessage = `API ${response.status}`;
    try {
      const errorPayload = await response.json();
      if (errorPayload && typeof errorPayload.error === "string" && errorPayload.error.trim()) {
        errorMessage = errorPayload.error.trim();
      }
    } catch {
      // Brak poprawnego JSON w odpowiedzi - zostaje domyślny komunikat.
    }
    throw new Error(errorMessage);
  }

  return response.json();
}

async function bootstrapDashboard() {
  try {
    // Jedno zapytanie zwraca cały "snapshot" danych potrzebnych do widoku.
    const session = getSession();
    const homeId = session && session.home_id ? session.home_id : "";
    const userId = session && session.id ? session.id : "";
    let endpointParts = [];
    if (homeId) endpointParts.push(`home_id=${homeId}`);
    if (userId) endpointParts.push(`user_id=${userId}`);
    const endpoint = `/bootstrap${endpointParts.length ? "?" + endpointParts.join("&") : ""}`;
    const payload = await api(endpoint);
    state.rooms = payload.rooms;
    state.scenes = payload.scenes;
    state.groups = payload.groups || [];
    state.automations = payload.automations || [];
    state.schedules = payload.schedules;
    state.logs = payload.logs;
    state.stats = payload.stats;
    state.amplifier = payload.amplifier || [];
    state.miboxes = payload.miboxes || [];
    state.yamaha_enabled = payload.yamaha_enabled !== false;
    state.mibox_enabled = payload.mibox_enabled !== false;
    state.blebox_enabled = payload.blebox_enabled !== false;
    state.yeelight_enabled = payload.yeelight_enabled !== false;
    state.fatek_plc_enabled = payload.fatek_plc_enabled !== false;
    if (payload.weather) {
      state.weather = payload.weather;
    }

    elements.homeName.textContent = payload.home.name || "PyHome";
    elements.homeAddress.textContent = payload.home.address || "";
    elements.connectionMode.textContent = payload.connection_mode;
    elements.lastSync.textContent = formatDate(payload.generated_at);

    renderHeaderStats();
    // Ukrywamy główny obszar statystyk — statystyki pokazujemy w nagłówku.
    if (elements.stats) elements.stats.hidden = true;
    renderRooms();
    renderScenes();
    renderGroups();
    renderAutomations();
    renderSchedules();
    renderLogs();
    syncSensorRefreshTimers();
    applyYamahaVisibility(state.yamaha_enabled);
    applyMiBoxVisibility(state.mibox_enabled);
    renderWeatherWidget(state.weather);

    const yamahaBadge = document.getElementById("nav-yamaha-badge");
    if (yamahaBadge) {
      const onCount = state.amplifier.filter((a) => a.last_power === "on").length
        + state.miboxes.filter((m) => m.last_power === "on").length;
      const totalCount = state.amplifier.length + state.miboxes.length;
      yamahaBadge.textContent = totalCount === 0 ? "-" : onCount > 0 ? `${onCount} wł.` : "standby";
    }

    const scenesBadge = document.getElementById("nav-scenes-badge");
    if (scenesBadge) scenesBadge.textContent = state.scenes.length > 0 ? String(state.scenes.length) : "-";

    const groupsBadge = document.getElementById("nav-groups-badge");
    if (groupsBadge) groupsBadge.textContent = state.groups.length > 0 ? String(state.groups.length) : "-";

    const automationsBadge = document.getElementById("nav-automations-badge");
    if (automationsBadge) {
      const activeAutos = state.automations.filter((a) => a.is_enabled).length;
      automationsBadge.textContent = state.automations.length > 0 ? `${activeAutos}/${state.automations.length}` : "-";
    }

    const schedulesBadge = document.getElementById("nav-schedules-badge");
    if (schedulesBadge) {
      const activeSchedules = state.schedules.filter((s) => s.is_enabled).length;
      schedulesBadge.textContent = state.schedules.length > 0 ? `${activeSchedules}/${state.schedules.length}` : "-";
    }
  } catch (error) {
    elements.homeName.textContent = "Błąd połączenia";
    elements.homeAddress.textContent = "Sprawdź serwer i klucz API klienta.";
    showNotice(`Błąd połączenia z serwerem: ${error.message}`, "error");
    console.error(error);
  }
}

// ============================================================
// Pogoda
// ============================================================

function renderWeatherWidget(weather) {
  const widget = document.getElementById("weather-widget");
  if (!weather || !weather.current) {
    if (widget) widget.hidden = true;
    return;
  }
  const cur = weather.current;
  const iconEl = document.getElementById("weather-icon");
  const tempEl = document.getElementById("weather-temp");
  const descEl = document.getElementById("weather-desc");
  const metaEl = document.getElementById("weather-meta");

  if (iconEl) iconEl.textContent = cur.icon || "🌤️";
  if (tempEl) tempEl.textContent = `${cur.temperature}°C`;
  if (descEl) descEl.textContent = cur.description || "";
  if (metaEl) metaEl.textContent = `Odczuwalna ${cur.apparent}°C • Wilgotność ${cur.humidity}% • Wiatr ${cur.wind_speed} km/h`;

  const sunEl = document.getElementById("weather-sun");
  if (sunEl) {
    if (weather.sun_rise && weather.sun_set) {
      sunEl.textContent = `🌅 ${weather.sun_rise}  🌇 ${weather.sun_set}`;
      sunEl.hidden = false;
    } else {
      sunEl.hidden = true;
    }
  }

  if (widget) widget.hidden = false;
}

function openWeatherModal() {
  const weather = state.weather;
  if (!weather) return;

  // Dzisiaj
  const todayEl = document.getElementById("weather-today-card");
  if (todayEl && weather.today) {
    const t = weather.today;
    const cur = weather.current;
    todayEl.innerHTML = `
      <div class="wt-icon">${t.icon}</div>
      <div class="wt-info">
        <strong class="wt-date">Dziś (${_formatWeatherDate(t.date)})</strong>
        <span class="wt-desc">${t.description}</span>
        <div class="wt-row">
          <span>🌡️ ${t.temp_max}°C / ${t.temp_min}°C</span>
          <span>💧 ${t.precipitation} mm</span>
          <span>💨 ${t.wind_max} km/h</span>
        </div>
        ${cur ? `<div class="wt-row wt-current">
          <span>Aktualnie: <strong>${cur.temperature}°C</strong> (odczuw. ${cur.apparent}°C)</span>
          <span>Wil. ${cur.humidity}%</span>
        </div>` : ""}
        ${(weather.sun_rise && weather.sun_set) ? `<div class="wt-row">
          <span>🌅 Wschód: <strong>${weather.sun_rise}</strong></span>
          <span>🌇 Zachód: <strong>${weather.sun_set}</strong></span>
        </div>` : ""}
      </div>
    `;
  }

  // 5-dniowa prognoza
  const forecastEl = document.getElementById("weather-forecast-grid");
  if (forecastEl && weather.forecast) {
    forecastEl.innerHTML = weather.forecast.map((day) => `
      <div class="wf-card">
        <span class="wf-date">${_formatWeatherDate(day.date)}</span>
        <span class="wf-icon">${day.icon}</span>
        <span class="wf-desc">${day.description}</span>
        <span class="wf-temps">${day.temp_max}° / ${day.temp_min}°</span>
        <span class="wf-precip">💧 ${day.precipitation} mm</span>
      </div>
    `).join("");
  }

  // Czas ostatniej aktualizacji
  const updLabel = document.getElementById("weather-updated-label");
  if (updLabel && weather.updated_at) {
    const dt = new Date(weather.updated_at);
    updLabel.textContent = `Dane z: ${dt.toLocaleString("pl-PL")} (UTC)`;
  }

  openModal(elements.modalWeather);
}

function _formatWeatherDate(dateStr) {
  // dateStr = "2026-03-16"
  try {
    const d = new Date(dateStr + "T12:00:00");
    return d.toLocaleDateString("pl-PL", { weekday: "short", month: "numeric", day: "numeric" });
  } catch {
    return dateStr;
  }
}

function renderStats() {
  // Główny blok statystyk jest ukryty — używamy statystyk w nagłówku.
  if (elements.stats) elements.stats.innerHTML = "";
}

function renderHeaderStats() {
  const s = state.stats;
  const roomsOn   = s.rooms_with_on   ?? "-";
  const roomsAll  = s.rooms_total     ?? "-";
  const devOn     = s.devices_on      ?? "-";
  const devAll    = s.devices         ?? "-";
  const lightsOn  = s.active_lights   ?? "-";
  const lightsAll = s.lights_available ?? "-";

  const container = elements.headerStats;
  if (!container) return;

  container.innerHTML = `
    <div class="header-stats-vertical">
      <div class="header-stat-line">Pomieszczenia: <strong>${roomsOn}/${roomsAll}</strong></div>
      <div class="header-stat-line">Urządzenia: <strong>${devOn}/${devAll}</strong></div>
      <div class="header-stat-line">Aktywne światła: <strong>${lightsOn}/${lightsAll}</strong></div>
    </div>
  `;
}

function renderRooms() {
  // Renderuj zakładki pomieszczeń.
  renderRoomTabs();

  // Filtruj pokoje wg aktywnej zakładki.
  const filteredRooms = state.activeRoomTab === "all"
    ? state.rooms
    : state.rooms.filter((r) => String(r.id) === String(state.activeRoomTab));

  elements.roomsGrid.innerHTML = filteredRooms
    .map(
      (room) => `
        <section class="room-card">
          <div class="room-header">
            <h3>${room.name}</h3>
            <span>${room.devices.length} urządzeń</span>
          </div>
          <div class="device-list">
            ${room.devices.map((device) => renderDevice(device)).join("")}
          </div>
        </section>
      `,
    )
    .join("");

  bindRoomControls();
}

function renderRoomTabs() {
  const tabsContainer = document.getElementById("room-tabs");
  if (!tabsContainer) return;

  if (state.rooms.length === 0) {
    tabsContainer.innerHTML = "";
    return;
  }

  const tabs = [
    { id: "all", label: "Wszystkie pomieszczenia" },
    ...state.rooms.map((r) => ({ id: String(r.id), label: r.name })),
  ];

  tabsContainer.innerHTML = tabs
    .map(
      (tab) =>
        `<button class="room-tab ${String(state.activeRoomTab) === tab.id ? "is-active" : ""}" data-room-tab="${tab.id}">${tab.label}</button>`,
    )
    .join("");

  tabsContainer.querySelectorAll("[data-room-tab]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.activeRoomTab = btn.dataset.roomTab;
      renderRooms();
    });
  });
}

function renderDevice(device) {
  // Flagi sterują klasami CSS i typem dostępnych akcji.
  const active = device.last_state === "on";
  const sensor = device.type === "temperature_sensor" || device.type === "analog_sensor";
  const timerEnabled = device.meta?.auto_off_enabled && device.meta?.auto_off_minutes > 0;
  const nameEl = sensor
    ? `<strong>${device.name}</strong>`
    : `<button type="button" class="device-name-btn ${timerEnabled ? "has-timer" : ""}" data-device-id="${device.id}" data-device-name="${device.name}" data-action="open-timer" title="Ustawienia timera">${device.name}${timerEnabled ? ` <span class="timer-badge">⏱${device.meta.auto_off_minutes}min</span>` : ""}</button>`;

  return `
    <article class="device-card ${active ? "is-on" : ""} ${sensor ? "is-sensor" : ""}">
      <div>
        ${nameEl}
        <p>${labelForType(device.type)} • ${device.controller_name}</p>
      </div>
      <div class="device-footer ${sensor ? "has-status" : "is-control-only"}">
        ${sensor ? `<span class="state-pill">${formatState(device)}</span>${renderSensorActions(device)}` : renderRelayActions(device)}
      </div>
    </article>
  `;
}

function renderSensorActions(device) {
  const isAnalog = device.type === "analog_sensor";
  const isWritable = isAnalog && device.meta?.modbus_area === "holding_register";
  // Czujnik ma ręczne odświeżenie pomiaru oraz kliknięcie otwiera wykres.
  let html = '';
  if (device.type === "temperature_sensor" || device.type === "analog_sensor") {
    html += `<button class="small-button sensor-chart-btn" data-device-id="${device.id}" data-device-name="${device.name}" data-action="open-chart" title="Pokaż wykres">📈</button>`;
  }
  if (isWritable) {
    html += `<button class="small-button" data-device-id="${device.id}" data-device-name="${device.name}" data-action="write-value" title="Wpisz wartość">✏️</button>`;
  }
  html += `<button class="small-button" data-device-id="${device.id}" data-action="refresh">Odśwież</button>`;
  return html;
}

function renderRelayActions(device) {
  const buttonMode = getButtonMode(device);
  if (buttonMode === "smooth") {
    const brightness = getRenderedBrightness(device);
    const active = device.last_state === "on";
    const fillWidth = active ? brightness : 0;
    const statusLabel = active ? `Włączone • ${brightness}%` : `Wyłączone • ${brightness}%`;
    // const statusLabel = active ? `Włączone • ${brightness}%` : `Wyłączone `;


    return `
      <div class="dimmer-shell">
        <button
          type="button"
          class="dimmer-surface ${active ? "is-on" : "is-off"}"
          data-device-id="${device.id}"
          data-brightness="${brightness}"
          data-state="${device.last_state}"
          data-control-mode="smooth"
          data-action="dimmer"
          aria-pressed="${active ? "true" : "false"}"
          aria-label="Regulacja jasności ${device.name}"
          aria-valuemin="1"
          aria-valuemax="100"
          aria-valuenow="${brightness}"
        >
          <span class="dimmer-fill" style="width: ${fillWidth}%;"></span>
          <span class="dimmer-content">
            <!-- Nazwa kontrolera usunięta z widoku dimmera.
                 Aby przywrócić, odkomentuj poniższą linię i usuń/zmień komentarz. -->
            <span class="dimmer-status">${statusLabel}</span>
          </span>
        </button>
      </div>
    `;
  }

  const pressed = buttonMode === "monostable" && isMomentaryPressed(device.id);
  const illuminated = buttonMode === "monostable" ? pressed || device.last_state === "on" : device.last_state === "on";
  const label = buttonMode === "monostable" ? "" : illuminated ? "Włączone" : "Wyłączone";
  const ariaLabel = buttonMode === "monostable" ? `Sterowanie monostabilne ${device.name}` : label;

  return `
    <button
      type="button"
      class="device-toggle ${illuminated ? "is-lit" : ""} ${pressed ? "is-pressed" : ""}"
      data-device-id="${device.id}"
      data-control-mode="${buttonMode}"
      data-action="toggle"
      aria-pressed="${illuminated ? "true" : "false"}"
      aria-label="${ariaLabel}"
    >
      ${label}
    </button>
  `;
}

function bindRoomControls() {
  elements.roomsGrid.querySelectorAll("[data-action]").forEach((button) => {
    if (button.dataset.action === "open-chart") {
      button.addEventListener("click", () => {
        openTemperatureModal(button.dataset.deviceId, button.dataset.deviceName);
      });
      return;
    }

    if (button.dataset.action === "open-timer") {
      button.addEventListener("click", () => {
        openDeviceTimerModal(button.dataset.deviceId, button.dataset.deviceName);
      });
      return;
    }

    if (button.dataset.action === "write-value") {
      button.addEventListener("click", () => {
        openWriteValueModal(button.dataset.deviceId, button.dataset.deviceName);
      });
      return;
    }

    if (button.dataset.action === "refresh") {
      button.addEventListener("click", async () => {
        try {
          await controlDevice(button.dataset.deviceId, button.dataset.action, button.dataset.value);
        } catch (error) {
          showNotice(`Nie udało się wykonać akcji: ${error.message}`, "error");
          console.error(error);
        }
      });
      return;
    }

    if (button.dataset.controlMode === "monostable") {
      bindMonostableButton(button);
      return;
    }

    if (button.dataset.controlMode === "smooth" && button.dataset.action === "dimmer") {
      bindSmoothDimmer(button);
      return;
    }

    button.addEventListener("click", async () => {
      button.disabled = true;
      try {
        const action = button.dataset.action;
        const liveSyncAction = action === "dim_up" || action === "dim_down" || action === "set_brightness";
        // syncDevice=true zapewnia natychmiastową aktualizację kafelka bez czekania na bootstrap.
        await controlDevice(button.dataset.deviceId, action, button.dataset.value, {
          refreshDashboard: !liveSyncAction,
          syncDevice: true,
        });
      } catch (error) {
        showNotice(`Nie udało się wykonać akcji: ${error.message}`, "error");
        console.error(error);
      } finally {
        button.disabled = false;
      }
    });
  });
}

function bindMonostableButton(button) {
  const deviceId = button.dataset.deviceId;

  button.addEventListener("click", (event) => {
    event.preventDefault();
  });

  button.addEventListener("pointerdown", (event) => {
    if (event.button !== 0) {
      return;
    }

    event.preventDefault();
    setMonostableButtonVisualState(deviceId, true);
    startMomentaryPress(deviceId, { pointerId: event.pointerId });
  });

  button.addEventListener("keydown", (event) => {
    if (event.repeat || !isActivationKey(event.key)) {
      return;
    }

    event.preventDefault();
    setMonostableButtonVisualState(deviceId, true);
    startMomentaryPress(deviceId, { pointerId: null });
  });

  button.addEventListener("keyup", (event) => {
    if (!isActivationKey(event.key)) {
      return;
    }

    event.preventDefault();
    setMonostableButtonVisualState(deviceId, false);
    endMomentaryPress(deviceId);
  });
}

function setMonostableButtonVisualState(deviceId, isPressed) {
  const key = String(deviceId);
  const button = elements.roomsGrid?.querySelector(
    `.device-toggle[data-control-mode="monostable"][data-device-id="${key}"]`,
  );
  if (!button) {
    return;
  }

  button.classList.toggle("is-pressed", isPressed);
  button.classList.toggle("is-lit", isPressed);
  button.setAttribute("aria-pressed", isPressed ? "true" : "false");
  button.textContent = "";
}

function getButtonMode(device) {
  const rawMode = String(device?.meta?.button_mode || "bistable").trim().toLowerCase();
  if (rawMode === "monostable") {
    return "monostable";
  }
  if (rawMode === "smooth") {
    return "smooth";
  }
  return "bistable";
}

function getDeviceBrightness(device) {
  const parsed = Number(device?.meta?.brightness);
  if (!Number.isFinite(parsed)) {
    return 50;
  }
  return Math.max(1, Math.min(100, Math.trunc(parsed)));
}

function getRenderedBrightness(device) {
  const preview = dimmerPreviewBrightness.get(String(device.id));
  if (preview != null) {
    return preview;
  }
  return getDeviceBrightness(device);
}

function isMomentaryPressed(deviceId) {
  return activeMomentaryButtons.has(String(deviceId));
}

function isActivationKey(key) {
  return key === " " || key === "Enter";
}

function releaseMomentaryPointer(pointerId) {
  if (pointerId === undefined || pointerId === null) {
    return;
  }

  for (const [deviceId, entry] of activeMomentaryButtons.entries()) {
    if (entry.pointerId === pointerId) {
      endMomentaryPress(deviceId);
      return;
    }
  }
}

function releaseAllMomentaryButtons() {
  Array.from(activeMomentaryButtons.keys()).forEach((deviceId) => {
    endMomentaryPress(deviceId);
  });
}

function startMomentaryPress(deviceId, { pointerId } = {}) {
  const key = String(deviceId);
  if (activeMomentaryButtons.has(key)) {
    return;
  }

  activeMomentaryButtons.set(key, { pointerId: pointerId ?? null });

  enqueueDeviceAction(key, () => controlDevice(key, "set_state", "on", { refreshDashboard: false, syncDevice: false })).catch(
    async (error) => {
      activeMomentaryButtons.delete(key);
      setMonostableButtonVisualState(key, false);
      renderRooms();
      showNotice(`Nie udało się wcisnąć przycisku: ${error.message}`, "error");
      console.error(error);
      await bootstrapDashboard();
    },
  );
}

function endMomentaryPress(deviceId) {
  const key = String(deviceId);
  if (!activeMomentaryButtons.has(key)) {
    return;
  }

  activeMomentaryButtons.delete(key);
  setMonostableButtonVisualState(key, false);

  enqueueDeviceAction(key, () => controlDevice(key, "set_state", "off", { refreshDashboard: true })).catch(async (error) => {
    showNotice(`Nie udało się zwolnić przycisku: ${error.message}`, "error");
    console.error(error);
    await bootstrapDashboard();
  });
}

function enqueueDeviceAction(deviceId, task) {
  const key = String(deviceId);
  const previous = deviceActionQueue.get(key) || Promise.resolve();
  let nextAction;

  nextAction = previous.catch(() => undefined).then(task).finally(() => {
    if (deviceActionQueue.get(key) === nextAction) {
      deviceActionQueue.delete(key);
    }
  });

  deviceActionQueue.set(key, nextAction);
  return nextAction;
}

function renderScenes() {
  // Scena działa jako akcja chwilowa: uruchamia zapisane stany docelowe urządzeń.
  elements.scenesList.innerHTML = state.scenes
    .map((scene) => `
        <div class="scene-row">
          <button
            type="button"
            class="device-toggle scene-chip scene-chip-trigger"
            data-scene-id="${scene.id}"
            aria-pressed="false"
          >
            <span>${scene.name}</span>
            <small>${scene.devices.length + (scene.yamaha_actions?.length || 0) + (scene.mibox_actions?.length || 0)} urządzeń</small>
          </button>
          <div class="scene-actions">
            ${hasPermission('can_edit_scenes') ? `
            <button class="small-button ghost" data-edit-scene="${scene.id}" title="Edytuj">✏️</button>
            <button class="small-button ghost danger" data-delete-scene="${scene.id}" title="Usuń">🗑️</button>
            ` : ''}
          </div>
        </div>
      `)
    .join("");

  elements.scenesList.querySelectorAll(".scene-chip-trigger[data-scene-id]").forEach((card) => {
    card.addEventListener("click", async () => {
      card.disabled = true;
      card.classList.add("is-triggered", "is-pressed");
      card.setAttribute("aria-pressed", "true");
      try {
        const result = await api(`/scenes/${card.dataset.sceneId}/activate`, {
          method: "POST",
          body: JSON.stringify({}),
        });

        if (result.status === "partial") {
          const failedNames = (result.failed_devices || []).map((item) => item.device_name).join(", ");
          const details = failedNames ? ` Nie udało się: ${failedNames}.` : "";
          showNotice(`Scena uruchomiona częściowo.${details}`, "warning");
        } else {
          showNotice("Scena została uruchomiona.", "success");
        }

        await bootstrapDashboard();
      } catch (error) {
        showNotice(`Nie udało się uruchomić sceny: ${error.message}`, "error");
        console.error(error);
      } finally {
        card.disabled = false;
        setTimeout(() => {
          card.classList.remove("is-triggered", "is-pressed");
          card.setAttribute("aria-pressed", "false");
        }, 220);
      }
    });
  });

  elements.scenesList.querySelectorAll("[data-edit-scene]").forEach((btn) => {
    btn.addEventListener("click", () => openSceneEditor(Number(btn.dataset.editScene)));
  });

  elements.scenesList.querySelectorAll("[data-delete-scene]").forEach((btn) => {
    btn.addEventListener("click", () => confirmDeleteScene(Number(btn.dataset.deleteScene)));
  });
}

function renderSchedules() {
  if (!elements.schedulesList) return;

  const formatTriggerLabel = (type, time, offset) => {
    if (type === "sunrise") {
      const sign = offset > 0 ? `+${offset}` : offset < 0 ? `${offset}` : "";
      return `🌅${sign ? ` ${sign} min` : ""}`;
    }
    if (type === "sunset") {
      const sign = offset > 0 ? `+${offset}` : offset < 0 ? `${offset}` : "";
      return `🌇${sign ? ` ${sign} min` : ""}`;
    }
    return time || "–";
  };

  elements.schedulesList.innerHTML = state.schedules.length === 0
    ? `<p class="empty-hint">Brak harmonogramów. Kliknij „+ Dodaj harmonogram".</p>`
    : state.schedules
        .map(
          (schedule) => {
            const startLabel = formatTriggerLabel(schedule.start_type, schedule.start_time, schedule.start_offset);
            const stopLabel = formatTriggerLabel(schedule.stop_type, schedule.stop_time, schedule.stop_offset);
            const timeInfo = stopLabel === null
              ? `${startLabel} \u2192 ${schedule.start_action === "off" ? "Wy\u0142\u0105cz" : "W\u0142\u0105cz"}`
              : `${startLabel} \u2013 ${stopLabel}`;
            return `
            <div class="scene-row schedule-row">
              <div class="scene-chip-trigger schedule-tile ${schedule.is_enabled ? "" : "schedule-tile-disabled"}">
                <span>${schedule.name}</span>
                <small>${schedule.room_name || "Globalny"} \u2022 ${schedule.week_day} \u2022 ${timeInfo}</small>
              </div>
              <div class="scene-actions">
                ${hasPermission('can_edit_schedules') ? `
                <button class="small-button ghost" data-edit-schedule="${schedule.id}" title="Edytuj">\u270f\ufe0f</button>
                <button class="small-button ghost danger" data-delete-schedule="${schedule.id}" title="Usu\u0144">\ud83d\uddd1\ufe0f</button>
                ` : ''}
              </div>
            </div>
          `;
          },
        )
        .join("");

  elements.schedulesList.querySelectorAll("[data-edit-schedule]").forEach((btn) => {
    btn.addEventListener("click", () => openScheduleEditor(Number(btn.dataset.editSchedule)));
  });

  elements.schedulesList.querySelectorAll("[data-delete-schedule]").forEach((btn) => {
    btn.addEventListener("click", () => confirmDeleteSchedule(Number(btn.dataset.deleteSchedule)));
  });
}

function renderGroups() {
  if (!elements.groupsList) return;
  elements.groupsList.innerHTML = state.groups.length === 0
    ? `<p class="empty-hint">Brak grup urządzeń. Kliknij „+ Dodaj grupę".</p>`
    : state.groups.map((group) => `
        <div class="scene-row">
          <button
            type="button"
            class="device-toggle scene-chip scene-chip-trigger ${group.is_on ? "is-lit" : ""}"
            data-group-id="${group.id}"
            aria-pressed="${group.is_on ? "true" : "false"}"
          >
            <span>${group.name}</span>
            <small>${group.device_count} urządzeń • ${group.is_on ? "Włączona" : "Wyłączona"}</small>
          </button>
          <div class="scene-actions">
            ${hasPermission('can_edit_groups') ? `
            <button class="small-button ghost" data-edit-group="${group.id}" title="Edytuj">✏️</button>
            <button class="small-button ghost danger" data-delete-group="${group.id}" title="Usuń">🗑️</button>
            ` : ''}
          </div>
        </div>
      `).join("");

  elements.groupsList.querySelectorAll("[data-group-id]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      btn.disabled = true;
      try {
        const result = await api(`/groups/${btn.dataset.groupId}/control`, {
          method: "POST",
          body: JSON.stringify({ action: "toggle" }),
        });
        if (result.status === "partial") {
          const failedNames = (result.failures || []).map((f) => f.device_name).join(", ");
          showNotice(`Grupa przełączona częściowo.${failedNames ? ` Nie udało się: ${failedNames}.` : ""}`, "warning");
        } else {
          showNotice(`Grupa ${result.group?.is_on ? "włączona" : "wyłączona"}.`, "success");
        }
        await bootstrapDashboard();
      } catch (error) {
        showNotice(`Nie udało się przełączyć grupy: ${error.message}`, "error");
        console.error(error);
      } finally {
        btn.disabled = false;
      }
    });
  });

  elements.groupsList.querySelectorAll("[data-edit-group]").forEach((btn) => {
    btn.addEventListener("click", () => openGroupEditor(Number(btn.dataset.editGroup)));
  });

  elements.groupsList.querySelectorAll("[data-delete-group]").forEach((btn) => {
    btn.addEventListener("click", () => confirmDeleteGroup(Number(btn.dataset.deleteGroup)));
  });
}

function renderLogs() {
  // Lista ostatnich zdarzeń urządzeń.
  elements.logsList.innerHTML = state.logs
    .map(
      (log) => `
        <article class="log-entry">
          <strong>${log.device_name}</strong>
          <span>${log.value}</span>
          <small>${log.source} • ${formatDate(log.timestamp)}</small>
        </article>
      `,
    )
    .join("");
}

async function controlDevice(deviceId, action, value, options = {}) {
  if (!hasPermission("can_control_devices")) {
    showNotice("Brak uprawnień do sterowania urządzeniami.", "error");
    return null;
  }
  // Endpoint sterowania jest wspólny, a szczegóły akcji idą w body.
  lastManualControlAt = Date.now();
  const { refreshDashboard = true, syncDevice = false } = options;
  const body = { action };
  if (value !== undefined) {
    body.value = value;
  }

  const device = await api(`/device/${deviceId}/control`, {
    method: "POST",
    body: JSON.stringify(body),
  });

  if (syncDevice) {
    upsertDevice(device);
  }

  // Po zmianie stanu pobieramy świeże dane całego dashboardu.
  if (refreshDashboard) {
    await bootstrapDashboard();
  }

  return device;
}

async function refreshTemperatureDevice(deviceId) {
  // Osobna funkcja dla czytelności i obsługi cyklicznego odświeżania czujników.
  await api(`/device/${deviceId}/control`, {
    method: "POST",
    body: JSON.stringify({ action: "refresh" }),
  });
}

// Utrzymuje jeden timer odpytywania na czujnik temperatury i synchronizuje je po każdym odświeżeniu dashboardu.
function syncSensorRefreshTimers() {
  // desiredIntervals = "jak powinno być" po ostatnim bootstrapie.
  const desiredIntervals = new Map();

  state.rooms.forEach((room) => {
    room.devices.forEach((device) => {
      if (device.type !== "temperature_sensor") {
        return;
      }

      const intervalSeconds = getSensorRefreshIntervalSeconds(device);
      desiredIntervals.set(device.id, intervalSeconds * 1000);
    });
  });

  sensorRefreshTimers.forEach((entry, deviceId) => {
    // Usuwamy timery, które już nie są potrzebne lub mają inny interwał.
    const desiredMs = desiredIntervals.get(deviceId);
    if (desiredMs === undefined || desiredMs !== entry.intervalMs) {
      clearInterval(entry.timerId);
      sensorRefreshTimers.delete(deviceId);
    }
  });

  desiredIntervals.forEach((intervalMs, deviceId) => {
    // Dla brakujących timerów tworzymy nowe odświeżanie cykliczne.
    if (sensorRefreshTimers.has(deviceId)) {
      return;
    }

    const timerId = setInterval(() => {
      refreshTemperatureDevice(deviceId).catch((error) => {
        console.error(`Błąd odświeżania czujnika ${deviceId}`, error);
      });
    }, intervalMs);

    sensorRefreshTimers.set(deviceId, { timerId, intervalMs });
  });
}

function getSensorRefreshIntervalSeconds(device) {
  const metaValue = device?.meta?.refresh_interval_seconds;
  const parsed = Number(metaValue);
  if (!Number.isFinite(parsed)) {
    return 45;
  }
  // Ogranicza interwał odświeżania do bezpiecznego zakresu, aby uniknąć zbyt częstych lub zbyt rzadkich aktualizacji.
  return Math.max(5, Math.min(3600, Math.trunc(parsed)));
}

function createNoticeElement() {
  const node = document.createElement("div");
  node.className = "client-notice";
  node.hidden = true;
  if (elements.shell) {
    elements.shell.insertBefore(node, elements.shell.firstChild);
  }
  return node;
}

function showNotice(message, type = "error") {
  if (!noticeElement) {
    return;
  }

  noticeElement.textContent = message;
  noticeElement.classList.remove("is-error", "is-success", "is-warning");
  if (type === "success") {
    noticeElement.classList.add("is-success");
  } else if (type === "warning") {
    noticeElement.classList.add("is-warning");
  } else {
    noticeElement.classList.add("is-error");
  }
  noticeElement.hidden = false;

  if (noticeTimer) {
    clearTimeout(noticeTimer);
  }

  noticeTimer = setTimeout(() => {
    noticeElement.hidden = true;
  }, 5000);
}

function bindSmoothDimmer(button) {
  const deviceId = String(button.dataset.deviceId);

  button.addEventListener("pointerdown", (event) => {
    if (event.button !== 0) {
      return;
    }

    event.preventDefault();
    button.setPointerCapture(event.pointerId);
    const brightness = getClampedBrightnessFromPoint(button, event.clientX);
    activeDimmers.set(deviceId, {
      pointerId: event.pointerId,
      startX: event.clientX,
      startY: event.clientY,
      dragged: false,
    });
    applyDimmerPreview(deviceId, button, brightness);
  });

  button.addEventListener("pointermove", (event) => {
    const interaction = activeDimmers.get(deviceId);
    if (!interaction || interaction.pointerId !== event.pointerId) {
      return;
    }

    const deltaX = Math.abs(event.clientX - interaction.startX);
    const deltaY = Math.abs(event.clientY - interaction.startY);
    if (deltaX > 6 || deltaY > 6) {
      interaction.dragged = true;
    }

    const brightness = getClampedBrightnessFromPoint(button, event.clientX);
    applyDimmerPreview(deviceId, button, brightness);
    if (interaction.dragged) {
      scheduleDimmerSend(deviceId, brightness);
    }
  });

  const finishInteraction = async (event) => {
    const interaction = activeDimmers.get(deviceId);
    if (!interaction || interaction.pointerId !== event.pointerId) {
      return;
    }

    activeDimmers.delete(deviceId);
    const brightness = getClampedBrightnessFromPoint(button, event.clientX);
    applyDimmerPreview(deviceId, button, brightness);

    if (!interaction.dragged) {
      dimmerPreviewBrightness.delete(deviceId);
      await triggerDimmerToggle(deviceId);
      return;
    }

    await flushDimmerSend(deviceId, brightness, { refreshDashboard: true });
    dimmerPreviewBrightness.delete(deviceId);
  };

  button.addEventListener("pointerup", (event) => {
    finishInteraction(event).catch((error) => {
      dimmerPreviewBrightness.delete(deviceId);
      showNotice(`Nie udało się ustawić jasności: ${error.message}`, "error");
      console.error(error);
      bootstrapDashboard();
    });
  });

  button.addEventListener("pointercancel", () => {
    activeDimmers.delete(deviceId);
    dimmerPreviewBrightness.delete(deviceId);
    renderRooms();
  });

  button.addEventListener("keydown", (event) => {
    if (event.key === "ArrowLeft" || event.key === "ArrowDown") {
      event.preventDefault();
      nudgeDimmer(deviceId, -5);
      return;
    }
    if (event.key === "ArrowRight" || event.key === "ArrowUp") {
      event.preventDefault();
      nudgeDimmer(deviceId, 5);
      return;
    }
    if (event.key === " " || event.key === "Enter") {
      event.preventDefault();
      triggerDimmerToggle(deviceId);
    }
  });
}

function getClampedBrightnessFromPoint(button, clientX) {
  const rect = button.getBoundingClientRect();
  const ratio = (clientX - rect.left) / rect.width;
  return Math.max(1, Math.min(100, Math.round(ratio * 100)));
}

function applyDimmerPreview(deviceId, button, brightness) {
  const normalized = Math.max(1, Math.min(100, Math.trunc(brightness)));
  const key = String(deviceId);
  dimmerPreviewBrightness.set(key, normalized);

  const fill = button.querySelector(".dimmer-fill");
  const status = button.querySelector(".dimmer-status");
  const isOn = String(button.dataset.state || "off") === "on" || activeDimmers.has(key);
  if (fill) {
    fill.style.width = `${isOn ? normalized : 0}%`;
  }
  if (status) {
    status.textContent = `${isOn ? "Włączone" : "Wyłączone"} • ${normalized}%`;
  }
  button.dataset.state = isOn ? "on" : button.dataset.state || "off";
  button.setAttribute("aria-valuenow", String(normalized));
}

function scheduleDimmerSend(deviceId, brightness) {
  const key = String(deviceId);
  const existingTimer = dimmerRequestTimers.get(key);
  if (existingTimer) {
    clearTimeout(existingTimer.timerId);
  }

  const timerId = setTimeout(() => {
    dimmerRequestTimers.delete(key);
    enqueueDeviceAction(key, () =>
      controlDevice(key, "set_brightness", String(brightness), {
        refreshDashboard: false,
        syncDevice: false,
      }),
    ).catch((error) => {
      showNotice(`Nie udało się ustawić jasności: ${error.message}`, "error");
      console.error(error);
    });
  }, 90);

  dimmerRequestTimers.set(key, { timerId, brightness });
}

async function flushDimmerSend(deviceId, brightness, options = {}) {
  const key = String(deviceId);
  const pending = dimmerRequestTimers.get(key);
  if (pending) {
    clearTimeout(pending.timerId);
    dimmerRequestTimers.delete(key);
  }

  await enqueueDeviceAction(key, () =>
    controlDevice(key, "set_brightness", String(brightness), {
      refreshDashboard: options.refreshDashboard ?? true,
      syncDevice: false,
    }),
  );
}

async function triggerDimmerToggle(deviceId) {
  await enqueueDeviceAction(String(deviceId), () =>
    controlDevice(String(deviceId), "toggle", undefined, {
      refreshDashboard: true,
      syncDevice: false,
    }),
  );
}

// ============================================================
// Modal management
// ============================================================

function openModal(modalEl) {
  if (!modalEl) return;
  modalEl.hidden = false;
  document.body.classList.add("modal-open");
}

function closeModal(modalEl) {
  if (!modalEl) return;
  modalEl.hidden = true;
  if (!document.querySelector(".modal-overlay:not([hidden])")) {
    document.body.classList.remove("modal-open");
  }
}

// ============================================================
// Device timer modal (auto-off)
// ============================================================

function openDeviceTimerModal(deviceId, deviceName) {
  // Szukamy aktualnych ustawień z załadowanego stanu
  let currentMeta = {};
  for (const room of state.rooms) {
    for (const device of room.devices) {
      if (String(device.id) === String(deviceId)) {
        currentMeta = device.meta || {};
        break;
      }
    }
  }

  const titleEl = document.getElementById("modal-device-timer-title");
  if (titleEl) titleEl.textContent = deviceName || "Ustawienia urządzenia";

  document.getElementById("device-timer-id").value = deviceId;
  document.getElementById("device-timer-minutes").value = currentMeta.auto_off_minutes ?? 0;
  document.getElementById("device-timer-enabled").checked = !!currentMeta.auto_off_enabled;

  openModal(elements.modalDeviceTimer);
}

async function saveDeviceTimer() {
  const deviceId = document.getElementById("device-timer-id").value;
  const minutes = Number(document.getElementById("device-timer-minutes").value);
  const enabled = document.getElementById("device-timer-enabled").checked;

  try {
    const updated = await api(`/device/${deviceId}/timer`, {
      method: "PATCH",
      body: JSON.stringify({ auto_off_minutes: minutes, auto_off_enabled: enabled }),
    });
    // Zaktualizuj stan lokalnie
    upsertDevice(updated);
    closeModal(elements.modalDeviceTimer);
    showNotice("Ustawienia timera zapisane.", "success");
  } catch (error) {
    showNotice(`Nie udało się zapisać ustawień: ${error.message}`, "error");
    console.error(error);
  }
}

// ============================================================
// Write Value modal (analog_sensor → holding_register)
// ============================================================

function openWriteValueModal(deviceId, deviceName) {
  const titleEl = document.getElementById("modal-write-value-title");
  if (titleEl) titleEl.textContent = deviceName || "Wpisz wartość";
  document.getElementById("write-value-device-id").value = deviceId;
  document.getElementById("write-value-input").value = "";
  openModal(elements.modalWriteValue);
}

async function sendWriteValue() {
  const deviceId = document.getElementById("write-value-device-id").value;
  const rawValue = document.getElementById("write-value-input").value.trim();
  if (!rawValue) { showNotice("Wpisz wartość.", "error"); return; }

  try {
    const updated = await api(`/device/${deviceId}/control`, {
      method: "POST",
      body: JSON.stringify({ action: "set_state", value: rawValue }),
    });
    upsertDevice(updated);
    renderRooms();
    closeModal(elements.modalWriteValue);
    showNotice("Wartość wysłana.", "success");
  } catch (error) {
    showNotice(`Błąd zapisu wartości: ${error.message}`, "error");
    console.error(error);
  }
}

// ============================================================
// Yamaha amplifier modal
// ============================================================

async function openYamahaModal() {
  openModal(elements.modalYamaha);
  await refreshYamahaPanel();
}

async function refreshYamahaPanel() {
  const container = document.getElementById("yamaha-panel-content");
  if (!container) return;

  try {
    const amps = await api("/yamaha/amps");
    state.amplifier = amps;
    renderYamahaPanel();
  } catch (error) {
    container.innerHTML = `<p class="empty-hint">Błąd pobierania stanu amplitunera: ${error.message}</p>`;
  }

  // Załaduj też MI Box (niezależnie od błędu Yamaha)
  const miboxContainer = document.getElementById("mibox-panel-content");
  if (!miboxContainer) return;
  try {
    const miboxes = await api("/mibox/devices");
    state.miboxes = miboxes;
    renderMiBoxPanel();
  } catch (error) {
    miboxContainer.innerHTML = `<p class="empty-hint">Błąd pobierania stanu MI Box: ${error.message}</p>`;
  }
}

function renderYamahaPanel() {
  const container = document.getElementById("yamaha-panel-content");
  if (!container) return;

  if (state.amplifier.length === 0) {
    container.innerHTML = `<p class="empty-hint">Brak skonfigurowanych amplitunerów. Dodaj amplituner w panelu administracyjnym.</p>`;
    return;
  }

  container.innerHTML = state.amplifier.map((amp) => renderYamahaAmpCard(amp)).join("");
  bindYamahaControls();
}

function renderYamahaAmpCard(amp) {
  const isOn = amp.last_power === "on";
  const vol = Math.min(80, amp.last_volume_pct ?? 0);
  const inputs = [
    "HDMI1","HDMI2","HDMI3","HDMI4","HDMI5","HDMI6",
    "AV1","AV2","AV3","AV4","AV5","AV6",
    "V-AUX","AUDIO1","AUDIO2","AUDIO3",
    "TUNER","PHONO","USB","NET RADIO",
  ];

  return `
    <div class="yamaha-card" data-amp-id="${amp.id}">
      <div class="yamaha-card-header">
        <strong class="yamaha-amp-name">${amp.name}</strong>
        <span class="yamaha-ip">${amp.ip_address}</span>
      </div>
      <div class="yamaha-controls">
        <button
          type="button"
          class="yamaha-power-btn ${isOn ? "is-on" : "is-standby"}"
          data-amp-id="${amp.id}"
          data-action="power"
          data-value="${isOn ? "standby" : "on"}"
          aria-pressed="${isOn}"
        >
          ⏻ ${isOn ? "Włączony" : "Standby"}
        </button>
        <button
          type="button"
          class="yamaha-mute-btn ${amp.last_mute ? "is-muted" : ""}"
          data-amp-id="${amp.id}"
          data-action="mute"
          data-value="${amp.last_mute ? "off" : "on"}"
          title="${amp.last_mute ? "Wyłącz wyciszenie" : "Wycisz"}"
        >
          ${amp.last_mute ? "🔇" : "🔊"}
        </button>
      </div>
      <div class="yamaha-volume-row">
        <label class="yamaha-volume-label" for="yamaha-vol-${amp.id}">Głośność</label>
        <input
          type="range"
          id="yamaha-vol-${amp.id}"
          class="yamaha-volume-slider"
          data-amp-id="${amp.id}"
          min="0" max="80" step="1"
          value="${vol}"
          aria-label="Głośność amplitunera ${amp.name}"
        >
        <span class="yamaha-volume-value" id="yamaha-vol-val-${amp.id}">${volPctToDb(vol)} dB</span>
      </div>
      <div class="yamaha-input-row">
        <label class="yamaha-input-label" for="yamaha-input-${amp.id}">Wejście</label>
        <select
          id="yamaha-input-${amp.id}"
          class="yamaha-input-select"
          data-amp-id="${amp.id}"
          data-action="input"
        >
          ${inputs.map((inp) => `<option value="${inp}" ${amp.last_input === inp ? "selected" : ""}>${inp}</option>`).join("")}
        </select>
        <span class="yamaha-freq-row ${amp.last_input === 'TUNER' ? '' : 'hidden'}" id="panel-freq-row-${amp.id}">
          <label class="yamaha-freq-label" for="yamaha-freq-${amp.id}">FM MHz</label>
          <input
            type="number"
            id="yamaha-freq-${amp.id}"
            class="yamaha-freq-input form-select-inline"
            data-amp-id="${amp.id}"
            min="87.5" max="108.0" step="0.1"
            value="${amp.last_tuner_freq || '100.0'}"
          >
        </span>
        ${(amp.tuner_presets && amp.tuner_presets.length > 0) ? `
        <div class="yamaha-preset-row ${amp.last_input === 'TUNER' ? '' : 'hidden'}" id="panel-preset-row-${amp.id}">
          <select class="yamaha-preset-select form-select-inline" data-amp-id="${amp.id}" id="yamaha-preset-select-${amp.id}" title="Wybierz preset tunera FM">
            <option value="">— wybierz preset —</option>
            ${amp.tuner_presets.map((p) => `<option value="${p.freq}" ${amp.last_tuner_freq === p.freq ? 'selected' : ''}>${p.num}. ${p.name} (${p.freq} MHz)</option>`).join('')}
          </select>
        </div>` : `<div class="yamaha-preset-row ${amp.last_input === 'TUNER' ? '' : 'hidden'}" id="panel-preset-row-${amp.id}"></div>`}
      </div>
    </div>
  `;
}

function bindYamahaControls() {
  const container = document.getElementById("yamaha-panel-content");
  if (!container) return;

  // Przyciski (power, mute)
  container.querySelectorAll("[data-action='power'], [data-action='mute']").forEach((btn) => {
    btn.addEventListener("click", async () => {
      btn.disabled = true;
      try {
        const updated = await api(`/yamaha/amps/${btn.dataset.ampId}/control`, {
          method: "POST",
          body: JSON.stringify({ action: btn.dataset.action, value: btn.dataset.value }),
        });
        upsertYamahaAmp(updated);
      } catch (error) {
        showNotice(`Błąd sterowania amplitunerem: ${error.message}`, "error");
        console.error(error);
      } finally {
        btn.disabled = false;
      }
    });
  });

  // Suwak głośności (live preview, wysyłka po zwolnieniu)
  container.querySelectorAll(".yamaha-volume-slider").forEach((slider) => {
    const valEl = document.getElementById(`yamaha-vol-val-${slider.dataset.ampId}`);
    slider.addEventListener("input", () => {
      if (valEl) valEl.textContent = `${volPctToDb(slider.value)} dB`;
    });
    slider.addEventListener("change", async () => {
      try {
        const updated = await api(`/yamaha/amps/${slider.dataset.ampId}/control`, {
          method: "POST",
          body: JSON.stringify({ action: "volume", value: Number(slider.value) }),
        });
        upsertYamahaAmp(updated);
      } catch (error) {
        showNotice(`Błąd ustawiania głośności: ${error.message}`, "error");
        console.error(error);
      }
    });
  });

  // Wybór wejścia — pokazuje/ukrywa pole freq i rząd presetów, a przy TUNER wysyła także freq
  container.querySelectorAll(".yamaha-input-select").forEach((sel) => {
    sel.addEventListener("change", async () => {
      const ampId = sel.dataset.ampId;
      const freqRow = document.getElementById(`panel-freq-row-${ampId}`);
      const presetRow = document.getElementById(`panel-preset-row-${ampId}`);
      freqRow?.classList.toggle("hidden", sel.value !== "TUNER");
      presetRow?.classList.toggle("hidden", sel.value !== "TUNER");
      try {
        const updated = await api(`/yamaha/amps/${ampId}/control`, {
          method: "POST",
          body: JSON.stringify({ action: "input", value: sel.value }),
        });
        upsertYamahaAmp(updated);
        // Jeśli przełączono na TUNER — odczekaj 1500ms (czas na przełączenie wejścia) i wyślij częstotliwość
        if (sel.value === "TUNER") {
          const freqInput = document.getElementById(`yamaha-freq-${ampId}`);
          if (freqInput) {
            await new Promise((r) => setTimeout(r, 1500));
            const freqUpdated = await api(`/yamaha/amps/${ampId}/control`, {
              method: "POST",
              body: JSON.stringify({ action: "tuner_freq", value: freqInput.value }),
            });
            upsertYamahaAmp(freqUpdated);
          }
        }
      } catch (error) {
        showNotice(`Błąd wyboru wejścia: ${error.message}`, "error");
        console.error(error);
      }
    });
  });

  // Pole częstotliwości FM
  container.querySelectorAll(".yamaha-freq-input").forEach((inp) => {
    inp.addEventListener("change", async () => {
      try {
        const updated = await api(`/yamaha/amps/${inp.dataset.ampId}/control`, {
          method: "POST",
          body: JSON.stringify({ action: "tuner_freq", value: inp.value }),
        });
        upsertYamahaAmp(updated);
      } catch (error) {
        showNotice(`Błąd nastawy częstotliwości: ${error.message}`, "error");
        console.error(error);
      }
    });
  });

  // Dropdown presetów FM (lista wybieralna)
  container.querySelectorAll(".yamaha-preset-select").forEach((sel) => {
    sel.addEventListener("change", async () => {
      const freq = sel.value;
      if (!freq) return;
      const ampId = sel.dataset.ampId;
      const freqInput = document.getElementById(`yamaha-freq-${ampId}`);
      if (freqInput) freqInput.value = freq;
      try {
        const updated = await api(`/yamaha/amps/${ampId}/control`, {
          method: "POST",
          body: JSON.stringify({ action: "tuner_freq", value: freq }),
        });
        upsertYamahaAmp(updated);
      } catch (error) {
        showNotice(`Błąd przestrojenia: ${error.message}`, "error");
      }
    });
  });

  // Przycisk ładowania presetów FM
  container.querySelectorAll("[data-action='load-presets']").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const ampId = btn.dataset.ampId;
      const presetRow = document.getElementById(`panel-preset-row-${ampId}`);
      if (!presetRow) return;
      btn.disabled = true;
      btn.textContent = "⏳";
      try {
        const presets = await api(`/yamaha/amps/${ampId}/presets`);
        if (presets.length === 0) {
          presetRow.innerHTML = `<span style="font-size:0.78rem;color:var(--muted);">Brak presetów</span>`;
        } else {
          presetRow.innerHTML = presets.map((p) =>
            `<button type="button" class="yamaha-preset-btn" data-amp-id="${ampId}" data-freq="${p.freq}" title="${p.freq} MHz">
              <span class="preset-num">${p.num}</span>
              <span class="preset-name">${p.name}</span>
              <span class="preset-freq">${p.freq}</span>
            </button>`
          ).join("");
          // Binduj kliknięcia presetów
          presetRow.querySelectorAll(".yamaha-preset-btn").forEach((pbtn) => {
            pbtn.addEventListener("click", async () => {
              const freqInput = document.getElementById(`yamaha-freq-${ampId}`);
              if (freqInput) freqInput.value = pbtn.dataset.freq;
              pbtn.disabled = true;
              try {
                const updated = await api(`/yamaha/amps/${ampId}/control`, {
                  method: "POST",
                  body: JSON.stringify({ action: "tuner_freq", value: pbtn.dataset.freq }),
                });
                upsertYamahaAmp(updated);
                // Wizualnie zaznacz aktywny preset
                presetRow.querySelectorAll(".yamaha-preset-btn").forEach((b) => b.classList.remove("is-active"));
                pbtn.classList.add("is-active");
              } catch (error) {
                showNotice(`Błąd przestrojenia: ${error.message}`, "error");
              } finally {
                pbtn.disabled = false;
              }
            });
          });
        }
      } catch (error) {
        presetRow.innerHTML = `<span style="font-size:0.78rem;color:var(--danger);">Błąd pobierania presetów</span>`;
      } finally {
        btn.disabled = false;
        btn.textContent = "📻";
      }
    });
  });
}

function applyYamahaVisibility(enabled) {
  const navBtn = document.getElementById("nav-yamaha");
  if (navBtn) navBtn.style.display = (enabled || state.mibox_enabled) ? "" : "none";

  // Sekcje Yamaha w edytorach scen/harmonogramów (ukrywamy gdy disabled)
  const sceneGroup = document.getElementById("scene-yamaha-group");
  if (sceneGroup) sceneGroup.style.display = enabled ? "" : "none";

  const scheduleGroup = document.getElementById("schedule-yamaha-group");
  if (scheduleGroup) scheduleGroup.style.display = enabled ? "" : "none";
}

function applyMiBoxVisibility(enabled) {
  // Przycisk nav jest wspólny z Yamaha – widoczny gdy choć jeden moduł włączony
  const navBtn = document.getElementById("nav-yamaha");
  if (navBtn) navBtn.style.display = (enabled || state.yamaha_enabled) ? "" : "none";
  const miboxSection = document.getElementById("mibox-panel-content");
  if (miboxSection) miboxSection.style.display = enabled ? "" : "none";
}

function upsertYamahaAmp(amp) {
  const idx = state.amplifier.findIndex((a) => a.id === amp.id);
  if (idx >= 0) {
    state.amplifier[idx] = amp;
  } else {
    state.amplifier.push(amp);
  }
  // Odśwież panel jeśli otwarty
  if (elements.modalYamaha && !elements.modalYamaha.hidden) {
    renderYamahaPanel();
  }
  // Odśwież badge
  const badge = document.getElementById("nav-yamaha-badge");
  if (badge) {
    const onCount = state.amplifier.filter((a) => a.last_power === "on").length
      + state.miboxes.filter((m) => m.last_power === "on").length;
    const totalCount = state.amplifier.length + state.miboxes.length;
    badge.textContent = totalCount === 0 ? "-" : onCount > 0 ? `${onCount} wł.` : "standby";
  }
}

// ============================================================
// MI Box / Android TV panel
// ============================================================

function renderMiBoxPanel() {
  const container = document.getElementById("mibox-panel-content");
  if (!container) return;

  if (!state.mibox_enabled) {
    container.innerHTML = "";
    return;
  }

  if (state.miboxes.length === 0) {
    container.innerHTML = "";
    return;
  }

  container.innerHTML = `
    <hr style="border-color:#444; margin:1.5rem 0 1rem;">
    <h3 style="margin:0 0 0.8rem; color:#ccc; font-size:0.95rem; text-transform:uppercase; letter-spacing:0.05em;">
      Odtwarzacze mediów (Android TV)
    </h3>
    ${state.miboxes.map((d) => renderMiBoxCard(d)).join("")}
  `;
  bindMiBoxControls();
}

function renderMiBoxCard(device) {
  const isOn = device.last_power === "on";
  return `
    <div class="yamaha-card" data-mibox-id="${device.id}">
      <div class="yamaha-card-header">
        <strong class="yamaha-amp-name">${device.name}</strong>
        <span class="yamaha-ip">${device.ip_address}:${device.port}</span>
      </div>
      <div class="yamaha-controls">
        <button
          type="button"
          class="yamaha-power-btn ${isOn ? "is-on" : "is-standby"}"
          data-mibox-id="${device.id}"
          data-action="power"
          data-value="${isOn ? "standby" : "on"}"
          aria-pressed="${isOn}"
        >
          ⏻ ${isOn ? "Włączony" : "Standby"}
        </button>
      </div>
      <div class="yamaha-controls yamaha-volume-row" style="flex-direction:column; align-items:stretch; gap:0.4rem; margin-top:0.5rem;">
        <label style="display:flex; align-items:center; gap:0.7rem; font-size:0.9rem; color:var(--text-secondary,#aaa);">
          🔊
          <input
            type="range"
            class="yamaha-volume-slider"
            data-mibox-id="${device.id}"
            data-action="volume"
            min="0" max="15" step="1"
            value="${device.last_volume ?? 7}"
            style="flex:1;"
          />
          <span class="mibox-vol-label" data-mibox-id="${device.id}">${device.last_volume ?? 7}/15</span>
        </label>
      </div>
    </div>
  `;
}

function bindMiBoxControls() {
  const container = document.getElementById("mibox-panel-content");
  if (!container) return;

  // Przyciski zasilania
  container.querySelectorAll("[data-mibox-id][data-action='power']").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const deviceId = btn.dataset.miboxId;
      btn.disabled = true;
      try {
        const updated = await api(`/mibox/devices/${deviceId}/control`, {
          method: "POST",
          body: JSON.stringify({ action: "power", value: btn.dataset.value }),
        });
        upsertMiBox(updated);
      } catch (error) {
        showNotice(`Błąd sterowania MI Box: ${error.message}`, "error");
        console.error(error);
      } finally {
        btn.disabled = false;
      }
    });
  });

  // Suwak głośności
  container.querySelectorAll("input.yamaha-volume-slider[data-mibox-id]").forEach((slider) => {
    const deviceId = slider.dataset.miboxId;
    const label = container.querySelector(`.mibox-vol-label[data-mibox-id="${deviceId}"]`);

    // Aktualizuj etykietę na bieżąco podczas przesuwania
    slider.addEventListener("input", () => {
      if (label) label.textContent = `${slider.value}/15`;
    });

    // Wyślij polecenie po zwolnieniu suwaka
    slider.addEventListener("change", async () => {
      const target = parseInt(slider.value, 10);
      slider.disabled = true;
      try {
        const updated = await api(`/mibox/devices/${deviceId}/control`, {
          method: "POST",
          body: JSON.stringify({ action: "volume", value: target }),
        });
        upsertMiBox(updated);
      } catch (error) {
        showNotice(`Błąd głośności MI Box: ${error.message}`, "error");
        console.error(error);
      } finally {
        slider.disabled = false;
      }
    });
  });
}

function upsertMiBox(device) {
  const idx = state.miboxes.findIndex((d) => d.id === device.id);
  if (idx >= 0) {
    state.miboxes[idx] = device;
  } else {
    state.miboxes.push(device);
  }
  if (elements.modalYamaha && !elements.modalYamaha.hidden) {
    renderMiBoxPanel();
  }
  const badge = document.getElementById("nav-yamaha-badge");
  if (badge) {
    const onCount = state.amplifier.filter((a) => a.last_power === "on").length
      + state.miboxes.filter((m) => m.last_power === "on").length;
    const totalCount = state.amplifier.length + state.miboxes.length;
    badge.textContent = totalCount === 0 ? "-" : onCount > 0 ? `${onCount} wł.` : "standby";
  }
}

// ============================================================
// Logs modal
// ============================================================

async function openLogsModal() {
  openModal(elements.modalLogs);
  try {
    const logs = await api("/logs?limit=50");
    if (!elements.logsList) return;
    elements.logsList.innerHTML = logs.length === 0
      ? `<p class="empty-hint">Brak zdarzeń.</p>`
      : logs.map((log) => `
          <article class="log-entry">
            <strong>${log.device_name}</strong>
            <span>${log.value}</span>
            <small>${log.source} • ${formatDate(log.timestamp)}</small>
          </article>
        `).join("");
  } catch (error) {
    if (elements.logsList) {
      elements.logsList.innerHTML = `<p class="empty-hint">Błąd pobierania zdarzeń.</p>`;
    }
    console.error(error);
  }
}

// ============================================================
// Temperature chart modal
// ============================================================

let temperatureChart = null;
let activeTemperatureDeviceId = null;
let activeTemperatureRange = "24h";

function openTemperatureModal(deviceId, deviceName) {
  activeTemperatureDeviceId = deviceId;
  activeTemperatureRange = "1h";
  document.querySelectorAll(".chart-range-btn").forEach((b) => {
    b.classList.toggle("is-active", b.dataset.range === activeTemperatureRange);
  });
  const titleEl = document.getElementById("modal-temperature-title");
  if (titleEl) titleEl.textContent = deviceName || "Temperatura";
  openModal(elements.modalTemperature);
  loadTemperatureChart();
}

async function loadTemperatureChart() {
  if (!activeTemperatureDeviceId) return;
  const noDataEl = document.getElementById("chart-no-data");
  try {
    const data = await api(`/device/${activeTemperatureDeviceId}/temperature/history?range=${activeTemperatureRange}`);
    const canvas = document.getElementById("temperature-chart");
    if (!canvas) return;

    if (!data.records || data.records.length === 0) {
      if (noDataEl) noDataEl.hidden = false;
      canvas.hidden = true;
      if (temperatureChart) { temperatureChart.destroy(); temperatureChart = null; }
      return;
    }

    if (noDataEl) noDataEl.hidden = true;
    canvas.hidden = false;

    const labels = data.records.map((r) => {
      const d = new Date(r.timestamp);
      return activeTemperatureRange === "30d" || activeTemperatureRange === "7d"
        ? d.toLocaleDateString("pl-PL", { day: "numeric", month: "short" })
        : d.toLocaleTimeString("pl-PL", { hour: "2-digit", minute: "2-digit" });
    });
    const values = data.records.map((r) => r.value);
    const unit = data.records[0]?.unit ?? "?";
    const displayUnit = unit === "C" ? "°C" : unit;

    if (temperatureChart) {
      temperatureChart.data.labels = labels;
      temperatureChart.data.datasets[0].label = `${data.device_name} (${displayUnit})`;
      temperatureChart.data.datasets[0].data = values;
      temperatureChart.update();
    } else {
      temperatureChart = new Chart(canvas, {
        type: "line",
        data: {
          labels,
          datasets: [{
            label: `${data.device_name} (${displayUnit})`,
            data: values,
            borderColor: "rgba(139, 233, 253, 0.9)",
            backgroundColor: "rgba(139, 233, 253, 0.12)",
            borderWidth: 2,
            pointRadius: values.length > 60 ? 0 : 3,
            pointBackgroundColor: "rgba(139, 233, 253, 1)",
            fill: true,
            tension: 0.3,
          }],
        },
        options: {
          responsive: true,
          maintainAspectRatio: true,
          plugins: {
            legend: { display: false },
            tooltip: {
              callbacks: {
                label: (ctx) => {
                  const v = ctx?.parsed?.y ?? ctx?.raw ?? ctx?.parsed;
                  const n = Number(v);
                  return isNaN(n) ? `${v} ${displayUnit}` : `${n.toFixed(1)} ${displayUnit}`;
                },
              },
            },
          },
          scales: {
            x: {
              ticks: { color: "#9eb5c8", maxRotation: 45, autoSkip: true, maxTicksLimit: 10 },
              grid: { color: "rgba(162, 210, 255, 0.08)" },
            },
            y: {
              ticks: {
                color: "#9eb5c8",
                callback: (v) => {
                  const n = Number(v);
                  return isNaN(n) ? `${v} ${displayUnit}` : `${n.toFixed(1)} ${displayUnit}`;
                },
              },
              grid: { color: "rgba(162, 210, 255, 0.08)" },
            },
          },
        },
      });
    }
  } catch (error) {
    if (noDataEl) noDataEl.hidden = false;
    console.error("Błąd wykresu temperatury", error);
  }
}

// Zniszcz wykres przy zamknięciu modala.
document.getElementById("modal-temperature").addEventListener("transitionend", () => {});
document.querySelector("[data-close='modal-temperature']").addEventListener("click", () => {
  if (temperatureChart) { temperatureChart.destroy(); temperatureChart = null; }
});

// ============================================================
// Scene editor
// ============================================================

let allDevicesForScene = [];
let allYamahaAmps = [];
let allMiboxForScene = [];

async function openSceneEditor(sceneId) {
  try {
    [allDevicesForScene, allYamahaAmps, allMiboxForScene] = await Promise.all([
      api("/devices-list"),
      api("/yamaha/amps-list"),
      api("/mibox/devices"),
    ]);
  } catch (e) {
    allDevicesForScene = [];
    allYamahaAmps = [];
    allMiboxForScene = [];
  }

  const form = document.getElementById("scene-editor-form");
  const idInput = document.getElementById("scene-editor-id");
  const nameInput = document.getElementById("scene-editor-name");
  const titleEl = document.getElementById("scene-editor-title");
  const devicesEl = document.getElementById("scene-devices-list");
  const yamahaEl = document.getElementById("scene-yamaha-list");
  const miboxEl = document.getElementById("scene-mibox-list");

  form.reset();
  idInput.value = sceneId || "";

  let existingDevices = {};
  let existingYamaha = {};
  let existingMibox = {};
  if (sceneId) {
    titleEl.textContent = "Edytuj scenę";
    try {
      const scene = await api(`/scenes/${sceneId}`);
      nameInput.value = scene.name;
      scene.devices.forEach((d) => { existingDevices[d.device_id] = d.target_state; });
      (scene.yamaha_actions || []).forEach((ya) => { existingYamaha[ya.amp_id] = ya; });
      (scene.mibox_actions || []).forEach((mb) => { existingMibox[mb.mibox_id] = mb; });
    } catch (e) {
      showNotice("Błąd pobierania danych sceny.", "error");
      return;
    }
  } else {
    titleEl.textContent = "Nowa scena";
  }

  devicesEl.innerHTML = allDevicesForScene.map((d) => {
    const checked = existingDevices[d.id] !== undefined ? "checked" : "";
    const existState = existingDevices[d.id] || "on";
    const isDimmer = (d.meta || {}).button_mode === "smooth";
    const hasBrightness = existState.startsWith("brightness:");
    const targetOn = hasBrightness || existState === "on";
    const targetOff = existState === "off";
    const brightnessVal = hasBrightness ? parseInt(existState.split(":")[1], 10) : 50;
    const selectVal = hasBrightness ? "brightness" : (targetOff ? "off" : "on");
    return `
      <label class="checklist-item">
        <input type="checkbox" name="scene_device" value="${d.id}" ${checked}>
        <span>${d.name}</span>
        <select class="form-select-inline scene-state-sel" name="scene_device_state_${d.id}" data-device-id="${d.id}">
          <option value="on" ${selectVal === "on" ? "selected" : ""}>Włącz</option>
          <option value="off" ${selectVal === "off" ? "selected" : ""}>Wyłącz</option>
          ${isDimmer ? `<option value="brightness" ${selectVal === "brightness" ? "selected" : ""}>Jasność</option>` : ""}
        </select>
        ${isDimmer ? `<span class="brightness-slider-wrap ${selectVal === "brightness" ? "" : "hidden"}" id="scene-brightness-wrap-${d.id}">
          <input type="range" min="1" max="100" value="${brightnessVal}" class="brightness-inline-slider" name="scene_device_brightness_${d.id}">
          <span class="brightness-val">${brightnessVal}%</span>
        </span>` : ""}
      </label>
    `;
  }).join("") || `<p class="empty-hint">Brak dostępnych urządzeń.</p>`;

  devicesEl.querySelectorAll(".scene-state-sel").forEach((sel) => {
    const did = sel.dataset.deviceId;
    const wrap = document.getElementById(`scene-brightness-wrap-${did}`);
    sel.addEventListener("change", () => { if (wrap) wrap.classList.toggle("hidden", sel.value !== "brightness"); });
  });
  devicesEl.querySelectorAll(".brightness-inline-slider").forEach((slider) => {
    const valEl = slider.nextElementSibling;
    slider.addEventListener("input", () => { if (valEl) valEl.textContent = `${slider.value}%`; });
  });

  if (yamahaEl) {
    yamahaEl.innerHTML = allYamahaAmps.length === 0
      ? `<p class="empty-hint">Brak skonfigurowanych amplitunerów.</p>`
      : allYamahaAmps.map((amp) => {
          const ya = existingYamaha[amp.id] || {};
          const checked = ya.amp_id !== undefined ? "checked" : "";
          const power = ya.power || "on";
          const input = ya.input || "HDMI1";
          const vol = ya.volume !== null && ya.volume !== undefined ? ya.volume : -300;
          const volPct = Math.max(0, Math.min(80, Math.round((vol + 800) / 9.6)));
          const tunerFreq = ya.tuner_freq || "100.0";
          const isTuner = input === "TUNER";
          return `
            <div class="yamaha-checklist-item">
              <label class="checklist-item">
                <input type="checkbox" class="yamaha-scene-amp-cb" name="scene_yamaha_amp" value="${amp.id}" ${checked}>
                <span>${amp.name}</span>
              </label>
              <div class="yamaha-sub-controls ${!checked ? "hidden" : ""}">
                <select class="form-select-inline" name="scene_yamaha_power_${amp.id}">
                  <option value="on" ${power === "on" ? "selected" : ""}>Włącz</option>
                  <option value="standby" ${power === "standby" ? "selected" : ""}>Standby</option>
                </select>
                <select class="form-select-inline yamaha-input-sel" name="scene_yamaha_input_${amp.id}" data-amp-id="${amp.id}" data-scope="scene">
                  ${["HDMI1","HDMI2","HDMI3","HDMI4","HDMI5","HDMI6","AV1","AV2","AV3","AV4","AV5","AV6","V-AUX","AUDIO1","AUDIO2","AUDIO3","TUNER","PHONO","USB","NET RADIO"]
                    .map((i) => `<option value="${i}" ${input === i ? "selected" : ""}>${i}</option>`).join("")}
                </select>
                <div class="yamaha-freq-row ${isTuner ? "" : "hidden"}" id="scene-freq-row-${amp.id}">
                  <label class="yamaha-freq-label">FM MHz:</label>
                  <input type="number" name="scene_yamaha_freq_${amp.id}" min="87.5" max="108.0" step="0.1" value="${tunerFreq}" class="form-select-inline yamaha-freq-input">
                </div>
                <label class="yamaha-vol-inline">
                  Głośność: <input type="range" name="scene_yamaha_vol_${amp.id}" min="0" max="80" value="${volPct}" class="yamaha-inline-slider">
                  <span class="yamaha-inline-vol-val">${volPctToDb(volPct)} dB</span>
                </label>
              </div>
            </div>
          `;
        }).join("");

    // Toggle sub-controls visibility + live slider label + tuner freq row
    yamahaEl.querySelectorAll(".yamaha-scene-amp-cb").forEach((cb) => {
      const item = cb.closest(".yamaha-checklist-item");
      const sub = item?.querySelector(".yamaha-sub-controls");
      cb.addEventListener("change", () => sub?.classList.toggle("hidden", !cb.checked));
    });
    yamahaEl.querySelectorAll(".yamaha-inline-slider").forEach((slider) => {
      const valEl = slider.nextElementSibling;
      slider.addEventListener("input", () => { if (valEl) valEl.textContent = `${volPctToDb(slider.value)} dB`; });
    });
    yamahaEl.querySelectorAll(".yamaha-input-sel").forEach((sel) => {
      const ampId = sel.dataset.ampId;
      const freqRow = document.getElementById(`scene-freq-row-${ampId}`);
      sel.addEventListener("change", () => {
        freqRow?.classList.toggle("hidden", sel.value !== "TUNER");
      });
    });
  }

  if (miboxEl) {
    miboxEl.innerHTML = allMiboxForScene.length === 0
      ? `<p class="empty-hint">Brak skonfigurowanych odtwarzaczy MiBox.</p>`
      : allMiboxForScene.map((mb) => {
          const existing = existingMibox[mb.id] || {};
          const checked = existing.mibox_id !== undefined ? "checked" : "";
          const power = existing.power || "on";
          const vol = existing.volume !== null && existing.volume !== undefined ? existing.volume : 7;
          return `
            <div class="yamaha-checklist-item">
              <label class="checklist-item">
                <input type="checkbox" class="mibox-scene-cb" name="scene_mibox" value="${mb.id}" ${checked}>
                <span>${mb.name}</span>
              </label>
              <div class="yamaha-sub-controls ${!checked ? "hidden" : ""}">
                <select class="form-select-inline" name="scene_mibox_power_${mb.id}">
                  <option value="on" ${power === "on" ? "selected" : ""}>Włącz</option>
                  <option value="standby" ${power === "standby" ? "selected" : ""}>Standby</option>
                </select>
                <label class="yamaha-vol-inline">
                  Głośność (0–15): <input type="number" name="scene_mibox_vol_${mb.id}" min="0" max="15" value="${vol}" style="width:4rem" class="form-select-inline">
                </label>
              </div>
            </div>
          `;
        }).join("");
    miboxEl.querySelectorAll(".mibox-scene-cb").forEach((cb) => {
      const item = cb.closest(".yamaha-checklist-item");
      const sub = item?.querySelector(".yamaha-sub-controls");
      cb.addEventListener("change", () => sub?.classList.toggle("hidden", !cb.checked));
    });
  }

  openModal(elements.modalSceneEditor);
}

async function saveSceneFromForm() {
  const sceneId = document.getElementById("scene-editor-id").value;
  const name = document.getElementById("scene-editor-name").value.trim();
  const checkedBoxes = document.querySelectorAll("#scene-devices-list input[type=checkbox]:checked");
  const devices = Array.from(checkedBoxes).map((cb) => {
    const stateVal = document.querySelector(`[name="scene_device_state_${cb.value}"]`)?.value || "on";
    let target_state;
    if (stateVal === "brightness") {
      const bri = document.querySelector(`[name="scene_device_brightness_${cb.value}"]`)?.value || "50";
      target_state = `brightness:${bri}`;
    } else {
      target_state = stateVal;
    }
    return { device_id: Number(cb.value), target_state };
  });

  const yamahaChecked = document.querySelectorAll("#scene-yamaha-list .yamaha-scene-amp-cb:checked");
  const yamaha_actions = Array.from(yamahaChecked).map((cb) => {
    const ampId = Number(cb.value);
    const power = document.querySelector(`[name="scene_yamaha_power_${ampId}"]`)?.value || "on";
    const input = document.querySelector(`[name="scene_yamaha_input_${ampId}"]`)?.value || null;
    const volPct = Number(document.querySelector(`[name="scene_yamaha_vol_${ampId}"]`)?.value ?? 50);
    const volApi = Math.round((-800 + 9.6 * volPct) / 5) * 5;
    const tunerFreq = input === "TUNER"
      ? (document.querySelector(`[name="scene_yamaha_freq_${ampId}"]`)?.value || null)
      : null;
    return { amp_id: ampId, power, input, volume: volApi, tuner_freq: tunerFreq };
  });

  const miboxChecked = document.querySelectorAll("#scene-mibox-list .mibox-scene-cb:checked");
  const mibox_actions = Array.from(miboxChecked).map((cb) => {
    const miboxId = Number(cb.value);
    const power = document.querySelector(`[name="scene_mibox_power_${miboxId}"]`)?.value || "on";
    const vol = document.querySelector(`[name="scene_mibox_vol_${miboxId}"]`)?.value;
    return { mibox_id: miboxId, power, volume: vol !== undefined && vol !== "" ? Number(vol) : null };
  });

  if (!name || (devices.length === 0 && yamaha_actions.length === 0 && mibox_actions.length === 0)) {
    showNotice("Podaj nazwę i wybierz przynajmniej jedno urządzenie lub akcję mediów.", "error");
    return;
  }

  try {
    if (sceneId) {
      await api(`/scenes/${sceneId}`, { method: "PUT", body: JSON.stringify({ name, devices, yamaha_actions, mibox_actions }) });
      showNotice("Scena zapisana.", "success");
    } else {
      await api("/scenes", { method: "POST", body: JSON.stringify({ name, devices, yamaha_actions, mibox_actions }) });
      showNotice("Scena dodana.", "success");
    }
    closeModal(elements.modalSceneEditor);
    await bootstrapDashboard();
  } catch (error) {
    showNotice(`Błąd zapisu sceny: ${error.message}`, "error");
    console.error(error);
  }
}

async function confirmDeleteScene(sceneId) {
  const scene = state.scenes.find((s) => s.id === sceneId);
  if (!window.confirm(`Usunąć scenę „${scene?.name || sceneId}"?`)) return;
  try {
    await api(`/scenes/${sceneId}`, { method: "DELETE" });
    showNotice("Scena usunięta.", "success");
    await bootstrapDashboard();
  } catch (error) {
    showNotice(`Błąd usuwania sceny: ${error.message}`, "error");
    console.error(error);
  }
}

// ============================================================
// Schedule editor
// ============================================================

let allDevicesForSchedule = [];
let allScenesForSchedule = [];
let allRoomsForSchedule = [];
let allYamahaAmpsForSchedule = [];
let allMiboxForSchedule = [];

async function openScheduleEditor(scheduleId) {
  try {
    [allDevicesForSchedule, allRoomsForSchedule, allYamahaAmpsForSchedule, allMiboxForSchedule] = await Promise.all([
      api("/devices-list"),
      api("/rooms-list"),
      api("/yamaha/amps-list"),
      api("/mibox/devices"),
    ]);
    allScenesForSchedule = state.scenes;
  } catch (e) {
    allDevicesForSchedule = [];
    allScenesForSchedule = state.scenes;
    allRoomsForSchedule = [];
    allYamahaAmpsForSchedule = [];
    allMiboxForSchedule = [];
  }

  const form = document.getElementById("schedule-editor-form");
  const idInput = document.getElementById("schedule-editor-id");
  const nameInput = document.getElementById("schedule-editor-name");
  const roomSelect = document.getElementById("schedule-editor-room");
  const weekdayInput = document.getElementById("schedule-editor-weekday");
  const startInput = document.getElementById("schedule-editor-start");
  const stopInput = document.getElementById("schedule-editor-stop");
  const startTypeEl = document.getElementById("schedule-editor-start-type");
  const stopTypeEl = document.getElementById("schedule-editor-stop-type");
  const startOffsetEl = document.getElementById("schedule-editor-start-offset");
  const stopOffsetEl = document.getElementById("schedule-editor-stop-offset");
  const startOffsetWrap = document.getElementById("start-offset-wrap");
  const stopOffsetWrap = document.getElementById("stop-offset-wrap");
  const startActionWrap = document.getElementById("start-action-wrap");
  const startActionEl = document.getElementById("schedule-editor-start-action");
  const enabledInput = document.getElementById("schedule-editor-enabled");
  const titleEl = document.getElementById("schedule-editor-title");
  const devicesEl = document.getElementById("schedule-devices-list");
  const scenesEl = document.getElementById("schedule-scenes-list");
  const yamahaEl = document.getElementById("schedule-yamaha-list");
  const miboxSchedEl = document.getElementById("schedule-mibox-list");

  // Pomocnicza funkcja do przełączania widoczności wyzwalacza zmierzchowego.
  const applyTriggerVisibility = (typeEl, timeInp, offsetWrap, actWrap) => {
    if (!typeEl) return;
    const val = typeEl.value;
    const isNone = val === "none";
    const isSolar = !isNone && val !== "time";
    if (timeInp) timeInp.style.display = (isNone || isSolar) ? "none" : "";
    if (offsetWrap) offsetWrap.hidden = !isSolar;
    if (actWrap) actWrap.hidden = !isNone;
  };
  if (startTypeEl) {
    startTypeEl.addEventListener("change", () => applyTriggerVisibility(startTypeEl, startInput, startOffsetWrap, null));
  }
  if (stopTypeEl) {
    stopTypeEl.addEventListener("change", () => applyTriggerVisibility(stopTypeEl, stopInput, stopOffsetWrap, startActionWrap));
  }

  form.reset();
  idInput.value = scheduleId || "";

  // Wypełnij listę pomieszczeń.
  roomSelect.innerHTML = `<option value="">Globalny</option>` +
    allRoomsForSchedule.map((r) => `<option value="${r.id}">${r.name}</option>`).join("");

  let selDeviceBrightness = new Map(); // device_id -> target_brightness | null
  let selSceneIds = new Set();
  let existingYamaha = {};
  let existingMibox = {};

  if (scheduleId) {
    titleEl.textContent = "Edytuj harmonogram";
    try {
      const sch = await api(`/schedules/${scheduleId}`);
      nameInput.value = sch.name;
      weekdayInput.value = sch.week_day;
      startInput.value = sch.start_time;
      stopInput.value = sch.stop_time;
      if (startTypeEl) startTypeEl.value = sch.start_type || "time";
      if (stopTypeEl) stopTypeEl.value = sch.stop_type || "time";
      if (startActionEl) startActionEl.value = sch.start_action || "on";
      if (startOffsetEl) startOffsetEl.value = sch.start_offset ?? 0;
      if (stopOffsetEl) stopOffsetEl.value = sch.stop_offset ?? 0;
      applyTriggerVisibility(startTypeEl, startInput, startOffsetWrap, null);
      applyTriggerVisibility(stopTypeEl, stopInput, stopOffsetWrap, startActionWrap);
      enabledInput.checked = sch.is_enabled;
      roomSelect.value = sch.room_id || "";
      sch.devices.forEach((d) => selDeviceBrightness.set(d.device_id, d.target_brightness));
      sch.scenes.forEach((s) => selSceneIds.add(s.scene_id));
      (sch.yamaha_actions || []).forEach((ya) => { existingYamaha[ya.amp_id] = ya; });
      (sch.mibox_actions || []).forEach((mb) => { existingMibox[mb.mibox_id] = mb; });
    } catch (e) {
      showNotice("Błąd pobierania danych harmonogramu.", "error");
      return;
    }
  } else {
    titleEl.textContent = "Nowy harmonogram";
    weekdayInput.value = "1-7";
    startInput.value = "18:00";
    stopInput.value = "23:00";
    if (startTypeEl) startTypeEl.value = "time";
    if (stopTypeEl) stopTypeEl.value = "time";
    if (startActionEl) startActionEl.value = "on";
    if (startOffsetEl) startOffsetEl.value = 0;
    if (stopOffsetEl) stopOffsetEl.value = 0;
    applyTriggerVisibility(startTypeEl, startInput, startOffsetWrap, null);
    applyTriggerVisibility(stopTypeEl, stopInput, stopOffsetWrap, startActionWrap);
    enabledInput.checked = true;
  }

  devicesEl.innerHTML = allDevicesForSchedule.map((d) => {
    const checked = selDeviceBrightness.has(d.id);
    const tb = selDeviceBrightness.get(d.id);
    const isDimmer = d.meta?.button_mode === "smooth";
    const hasBri = tb != null;
    const briVal = hasBri ? tb : 50;
    return `
    <label class="checklist-item sched-device-item">
      <input type="checkbox" name="sched_device" value="${d.id}" ${checked ? "checked" : ""}>
      <span>${d.name}</span>
      ${isDimmer ? `
        <label class="sched-bri-toggle">
          <input type="checkbox" class="sched-bri-cb" data-device="${d.id}" ${hasBri ? "checked" : ""}>
          <span>Jasność</span>
        </label>
        <span class="brightness-slider-wrap ${hasBri ? "" : "hidden"}" data-bri-wrap="${d.id}">
          <input type="range" min="1" max="100" value="${briVal}" name="sched_device_brightness_${d.id}" class="brightness-inline-slider">
          <span class="brightness-val">${briVal}%</span>
        </span>
      ` : ""}
    </label>`;
  }).join("") || `<p class="empty-hint">Brak urządzeń.</p>`;

  devicesEl.querySelectorAll(".sched-bri-cb").forEach((cb) => {
    const wrap = devicesEl.querySelector(`[data-bri-wrap="${cb.dataset.device}"]`);
    cb.addEventListener("change", () => wrap?.classList.toggle("hidden", !cb.checked));
  });
  devicesEl.querySelectorAll(".brightness-inline-slider").forEach((slider) => {
    const valEl = slider.nextElementSibling;
    slider.addEventListener("input", () => { if (valEl) valEl.textContent = `${slider.value}%`; });
  });

  scenesEl.innerHTML = allScenesForSchedule.map((s) => `
    <label class="checklist-item">
      <input type="checkbox" name="sched_scene" value="${s.id}" ${selSceneIds.has(s.id) ? "checked" : ""}>
      <span>${s.name}</span>
    </label>
  `).join("") || `<p class="empty-hint">Brak scen.</p>`;

  if (yamahaEl) {
    yamahaEl.innerHTML = allYamahaAmpsForSchedule.length === 0
      ? `<p class="empty-hint">Brak skonfigurowanych amplitunerów.</p>`
      : allYamahaAmpsForSchedule.map((amp) => {
          const ya = existingYamaha[amp.id] || {};
          const checked = ya.amp_id !== undefined ? "checked" : "";
          const power = ya.power || "on";
          const input = ya.input || "HDMI1";
          const vol = ya.volume !== null && ya.volume !== undefined ? ya.volume : -300;
          const volPct = Math.max(0, Math.min(80, Math.round((vol + 800) / 9.6)));
          const tunerFreq = ya.tuner_freq || "100.0";
          const isTuner = input === "TUNER";
          return `
            <div class="yamaha-checklist-item">
              <label class="checklist-item">
                <input type="checkbox" class="yamaha-sched-amp-cb" name="sched_yamaha_amp" value="${amp.id}" ${checked}>
                <span>${amp.name}</span>
              </label>
              <div class="yamaha-sub-controls ${!checked ? "hidden" : ""}">
                <select class="form-select-inline" name="sched_yamaha_power_${amp.id}">
                  <option value="on" ${power === "on" ? "selected" : ""}>Włącz przy starcie</option>
                  <option value="standby" ${power === "standby" ? "selected" : ""}>Standby przy starcie</option>
                </select>
                <select class="form-select-inline yamaha-sched-input-sel" name="sched_yamaha_input_${amp.id}" data-amp-id="${amp.id}">
                  ${["HDMI1","HDMI2","HDMI3","HDMI4","HDMI5","HDMI6","AV1","AV2","AV3","AV4","AV5","AV6","V-AUX","AUDIO1","AUDIO2","AUDIO3","TUNER","PHONO","USB","NET RADIO"]
                    .map((i) => `<option value="${i}" ${input === i ? "selected" : ""}>${i}</option>`).join("")}
                </select>
                <div class="yamaha-freq-row ${isTuner ? "" : "hidden"}" id="sched-freq-row-${amp.id}">
                  <label class="yamaha-freq-label">FM MHz:</label>
                  <input type="number" name="sched_yamaha_freq_${amp.id}" min="87.5" max="108.0" step="0.1" value="${tunerFreq}" class="form-select-inline yamaha-freq-input">
                </div>
                <label class="yamaha-vol-inline">
                  Głośność: <input type="range" name="sched_yamaha_vol_${amp.id}" min="0" max="80" value="${volPct}" class="yamaha-sched-inline-slider">
                  <span class="yamaha-inline-vol-val">${volPctToDb(volPct)} dB</span>
                </label>
              </div>
            </div>
          `;
        }).join("");

    yamahaEl.querySelectorAll(".yamaha-sched-amp-cb").forEach((cb) => {
      const item = cb.closest(".yamaha-checklist-item");
      const sub = item?.querySelector(".yamaha-sub-controls");
      cb.addEventListener("change", () => sub?.classList.toggle("hidden", !cb.checked));
    });
    yamahaEl.querySelectorAll(".yamaha-sched-inline-slider").forEach((slider) => {
      const valEl = slider.nextElementSibling;
      slider.addEventListener("input", () => { if (valEl) valEl.textContent = `${volPctToDb(slider.value)} dB`; });
    });
    yamahaEl.querySelectorAll(".yamaha-sched-input-sel").forEach((sel) => {
      const ampId = sel.dataset.ampId;
      const freqRow = document.getElementById(`sched-freq-row-${ampId}`);
      sel.addEventListener("change", () => {
        freqRow?.classList.toggle("hidden", sel.value !== "TUNER");
      });
    });
  }

  if (miboxSchedEl) {
    miboxSchedEl.innerHTML = allMiboxForSchedule.length === 0
      ? `<p class="empty-hint">Brak skonfigurowanych urządzeń MiBox.</p>`
      : allMiboxForSchedule.map((mb) => {
          const existing = existingMibox[mb.id] || {};
          const checked = existing.mibox_id !== undefined ? "checked" : "";
          const power = existing.power || "on";
          const vol = existing.volume !== null && existing.volume !== undefined ? existing.volume : 8;
          return `
            <div class="yamaha-checklist-item">
              <label class="checklist-item">
                <input type="checkbox" class="mibox-sched-cb" name="sched_mibox" value="${mb.id}" ${checked}>
                <span>${mb.name}</span>
              </label>
              <div class="yamaha-sub-controls ${!checked ? "hidden" : ""}">
                <select class="form-select-inline" name="sched_mibox_power_${mb.id}">
                  <option value="on" ${power === "on" ? "selected" : ""}>Włącz przy starcie</option>
                  <option value="standby" ${power === "standby" ? "selected" : ""}>Standby przy starcie</option>
                </select>
                <label class="yamaha-vol-inline">
                  Głośność (0-15): <input type="number" name="sched_mibox_vol_${mb.id}" min="0" max="15" value="${vol}" class="form-select-inline" style="width:5em">
                </label>
              </div>
            </div>
          `;
        }).join("");

    miboxSchedEl.querySelectorAll(".mibox-sched-cb").forEach((cb) => {
      const item = cb.closest(".yamaha-checklist-item");
      const sub = item?.querySelector(".yamaha-sub-controls");
      cb.addEventListener("change", () => sub?.classList.toggle("hidden", !cb.checked));
    });
  }

  openModal(elements.modalScheduleEditor);
}

async function saveScheduleFromForm() {
  const scheduleId = document.getElementById("schedule-editor-id").value;
  const name = document.getElementById("schedule-editor-name").value.trim();
  const roomId = document.getElementById("schedule-editor-room").value;
  const weekDay = document.getElementById("schedule-editor-weekday").value.trim();
  const startType = document.getElementById("schedule-editor-start-type")?.value || "time";
  const startTime = document.getElementById("schedule-editor-start").value;
  const startOffset = parseInt(document.getElementById("schedule-editor-start-offset")?.value || "0", 10);
  const stopType = document.getElementById("schedule-editor-stop-type")?.value || "time";
  const stopTime = document.getElementById("schedule-editor-stop").value;
  const stopOffset = parseInt(document.getElementById("schedule-editor-stop-offset")?.value || "0", 10);
  const startAction = stopType === "none"
    ? (document.getElementById("schedule-editor-start-action")?.value || "on")
    : "on";
  const isEnabled = document.getElementById("schedule-editor-enabled").checked;
  const deviceChecked = Array.from(document.querySelectorAll("#schedule-devices-list input[name='sched_device']:checked"));
  const deviceIds = deviceChecked.map((cb) => {
    const did = Number(cb.value);
    const briCb = document.querySelector(`.sched-bri-cb[data-device="${did}"]`);
    if (briCb && briCb.checked) {
      const bri = Number(document.querySelector(`[name="sched_device_brightness_${did}"]`)?.value || 50);
      return { device_id: did, target_brightness: bri };
    }
    return did;
  });
  const sceneIds = Array.from(document.querySelectorAll("#schedule-scenes-list input:checked")).map((cb) => Number(cb.value));

  const yamahaChecked = document.querySelectorAll("#schedule-yamaha-list .yamaha-sched-amp-cb:checked");
  const yamaha_actions = Array.from(yamahaChecked).map((cb) => {
    const ampId = Number(cb.value);
    const power = document.querySelector(`[name="sched_yamaha_power_${ampId}"]`)?.value || "on";
    const input = document.querySelector(`[name="sched_yamaha_input_${ampId}"]`)?.value || null;
    const volPct = Number(document.querySelector(`[name="sched_yamaha_vol_${ampId}"]`)?.value ?? 50);
    const volApi = Math.round((-800 + 9.6 * volPct) / 5) * 5;
    const tunerFreq = input === "TUNER"
      ? (document.querySelector(`[name="sched_yamaha_freq_${ampId}"]`)?.value || null)
      : null;
    return { amp_id: ampId, power, input, volume: volApi, tuner_freq: tunerFreq };
  });

  const miboxSchedChecked = document.querySelectorAll("#schedule-mibox-list .mibox-sched-cb:checked");
  const mibox_actions = Array.from(miboxSchedChecked).map((cb) => {
    const miboxId = Number(cb.value);
    const power = document.querySelector(`[name="sched_mibox_power_${miboxId}"]`)?.value || "on";
    const vol = document.querySelector(`[name="sched_mibox_vol_${miboxId}"]`)?.value;
    return { mibox_id: miboxId, power, volume: vol !== undefined && vol !== "" ? Number(vol) : null };
  });

  if (!name) {
    showNotice("Nazwa harmonogramu jest wymagana.", "error");
    return;
  }

  const body = {
    name,
    room_id: roomId ? Number(roomId) : null,
    week_day: weekDay || "1-7",
    start_type: startType,
    start_time: startTime || "18:00",
    start_offset: isNaN(startOffset) ? 0 : startOffset,
    start_action: startAction,
    stop_type: stopType,
    stop_time: stopTime || "23:00",
    stop_offset: isNaN(stopOffset) ? 0 : stopOffset,
    is_enabled: isEnabled,
    device_ids: deviceIds,
    scene_ids: sceneIds,
    yamaha_actions,
    mibox_actions,
  };

  try {
    if (scheduleId) {
      await api(`/schedules/${scheduleId}`, { method: "PUT", body: JSON.stringify(body) });
      showNotice("Harmonogram zapisany.", "success");
    } else {
      await api("/schedules", { method: "POST", body: JSON.stringify(body) });
      showNotice("Harmonogram dodany.", "success");
    }
    closeModal(elements.modalScheduleEditor);
    const schedules = await api("/schedules");
    state.schedules = schedules;
    renderSchedules();
  } catch (error) {
    showNotice(`Błąd zapisu harmonogramu: ${error.message}`, "error");
    console.error(error);
  }
}

async function confirmDeleteSchedule(scheduleId) {
  const sch = state.schedules.find((s) => s.id === scheduleId);
  if (!window.confirm(`Usunąć harmonogram „${sch?.name || scheduleId}"?`)) return;
  try {
    await api(`/schedules/${scheduleId}`, { method: "DELETE" });
    showNotice("Harmonogram usunięty.", "success");
    state.schedules = state.schedules.filter((s) => s.id !== scheduleId);
    renderSchedules();
  } catch (error) {
    showNotice(`Błąd usuwania harmonogramu: ${error.message}`, "error");
    console.error(error);
  }
}

// ============================================================
// Group editor
// ============================================================

let allDevicesForGroup = [];

async function openGroupEditor(groupId) {
  try {
    allDevicesForGroup = await api("/devices-list");
  } catch (e) {
    allDevicesForGroup = [];
  }

  const form = document.getElementById("group-editor-form");
  const idInput = document.getElementById("group-editor-id");
  const nameInput = document.getElementById("group-editor-name");
  const titleEl = document.getElementById("group-editor-title");
  const devicesEl = document.getElementById("group-devices-list");

  form.reset();
  idInput.value = groupId || "";

  let selectedDeviceIds = new Set();
  if (groupId) {
    titleEl.textContent = "Edytuj grupę";
    try {
      const group = await api(`/groups/${groupId}`);
      nameInput.value = group.name;
      group.devices.forEach((d) => selectedDeviceIds.add(d.device_id));
    } catch (e) {
      showNotice("Błąd pobierania danych grupy.", "error");
      return;
    }
  } else {
    titleEl.textContent = "Nowa grupa urządzeń";
  }

  devicesEl.innerHTML = allDevicesForGroup.map((d) => `
    <label class="checklist-item">
      <input type="checkbox" name="group_device" value="${d.id}" ${selectedDeviceIds.has(d.id) ? "checked" : ""}>
      <span>${d.name}</span>
    </label>
  `).join("") || `<p class="empty-hint">Brak dostępnych urządzeń.</p>`;

  openModal(elements.modalGroupEditor);
}

async function saveGroupFromForm() {
  const groupId = document.getElementById("group-editor-id").value;
  const name = document.getElementById("group-editor-name").value.trim();
  const deviceIds = Array.from(document.querySelectorAll("#group-devices-list input[type=checkbox]:checked")).map((cb) => Number(cb.value));

  if (!name || deviceIds.length === 0) {
    showNotice("Podaj nazwę i wybierz co najmniej jedno urządzenie.", "error");
    return;
  }

  try {
    if (groupId) {
      await api(`/groups/${groupId}`, { method: "PUT", body: JSON.stringify({ name, device_ids: deviceIds }) });
      showNotice("Grupa zapisana.", "success");
    } else {
      await api("/groups", { method: "POST", body: JSON.stringify({ name, device_ids: deviceIds }) });
      showNotice("Grupa dodana.", "success");
    }
    closeModal(elements.modalGroupEditor);
    await bootstrapDashboard();
  } catch (error) {
    showNotice(`Błąd zapisu grupy: ${error.message}`, "error");
    console.error(error);
  }
}

async function confirmDeleteGroup(groupId) {
  const group = state.groups.find((g) => g.id === groupId);
  if (!window.confirm(`Usunąć grupę „${group?.name || groupId}"?`)) return;
  try {
    await api(`/groups/${groupId}`, { method: "DELETE" });
    showNotice("Grupa usunięta.", "success");
    await bootstrapDashboard();
  } catch (error) {
    showNotice(`Błąd usuwania grupy: ${error.message}`, "error");
    console.error(error);
  }
}

// ============================================================
//  AKCJE (automatyzacje)
// ============================================================

const TRIGGER_LABELS = {
  device_on: "Urządzenie włączone",
  device_off: "Urządzenie wyłączone",
  temp_above: "Temp. >",
  temp_below: "Temp. <",
  meter_above: "Miernik >",
  meter_below: "Miernik <",
};

function renderAutomations() {
  if (!elements.automationsList) return;
  elements.automationsList.innerHTML = state.automations.length === 0
    ? `<p class="empty-hint">Brak akcji. Kliknij „+ Dodaj akcję".</p>`
    : state.automations.map((auto) => {
        const triggerLabel = TRIGGER_LABELS[auto.trigger_type] || auto.trigger_type;
        const valueStr = (auto.trigger_type === "temp_above" || auto.trigger_type === "temp_below")
          ? ` ${auto.trigger_value ?? ""}°C`
          : (auto.trigger_type === "meter_above" || auto.trigger_type === "meter_below")
            ? ` ${auto.trigger_value ?? ""}`
            : "";
        const actionsStr = (auto.actions || []).map((a) => `${a.device_name || "?"} → ${a.target_state === "on" ? "wł." : "wył."}`).join(", ");
        const delayStr = [
          auto.start_delay > 0 ? `start: ${auto.start_delay}s` : "",
          auto.stop_delay > 0 ? `stop: ${auto.stop_delay}s po końcu` : "",
        ].filter(Boolean).join(", ");
        return `
        <div class="scene-row">
          <div class="scene-chip-trigger automation-chip ${auto.is_enabled ? "" : "automation-disabled"}">
            <span class="automation-name">${auto.name}</span>
            <small class="automation-details">GDY ${auto.trigger_device_name || "?"}: ${triggerLabel}${valueStr} → ${actionsStr || "brak akcji"}${delayStr ? ` ⏱ ${delayStr}` : ""}</small>
          </div>
          <div class="scene-actions">
            ${hasPermission('can_edit_automations') ? `
            <button class="small-button ghost" data-edit-automation="${auto.id}" title="Edytuj">✏️</button>
            <button class="small-button ghost danger" data-delete-automation="${auto.id}" title="Usuń">🗑️</button>
            ` : ''}
          </div>
        </div>`;
      }).join("");

  elements.automationsList.querySelectorAll("[data-edit-automation]").forEach((btn) => {
    btn.addEventListener("click", () => openAutomationEditor(Number(btn.dataset.editAutomation)));
  });

  elements.automationsList.querySelectorAll("[data-delete-automation]").forEach((btn) => {
    btn.addEventListener("click", () => confirmDeleteAutomation(Number(btn.dataset.deleteAutomation)));
  });
}

async function openAutomationEditor(autoId) {
  let allDevices = [];
  try {
    allDevices = await api("/all-devices-list");
  } catch (e) {
    allDevices = [];
  }

  const form = document.getElementById("automation-editor-form");
  const idInput = document.getElementById("automation-editor-id");
  const nameInput = document.getElementById("automation-editor-name");
  const enabledInput = document.getElementById("automation-editor-enabled");
  const titleEl = document.getElementById("automation-editor-title");
  const triggerTypeSelect = document.getElementById("automation-trigger-type");
  const triggerDeviceSelect = document.getElementById("automation-trigger-device");
  const triggerValueInput = document.getElementById("automation-trigger-value");
  const triggerValueGroup = document.getElementById("automation-trigger-value-group");
  const actionsListEl = document.getElementById("automation-actions-list");
  const startDelayInput = document.getElementById("automation-start-delay");
  const stopDelayInput = document.getElementById("automation-stop-delay");

  form.reset();
  idInput.value = autoId || "";
  enabledInput.checked = true;
  startDelayInput.value = 0;
  stopDelayInput.value = 0;

  // Wypełnij listę urządzeń źródłowych (trigger)
  triggerDeviceSelect.innerHTML = allDevices.map((d) => `<option value="${d.id}">${d.name} (${labelForType(d.type)})</option>`).join("");

  let selectedActions = new Map(); // device_id -> target_state
  if (autoId) {
    titleEl.textContent = "Edytuj akcję";
    try {
      const auto = await api(`/automations/${autoId}`);
      nameInput.value = auto.name;
      enabledInput.checked = auto.is_enabled;
      triggerTypeSelect.value = auto.trigger_type;
      startDelayInput.value = auto.start_delay || 0;
      stopDelayInput.value = auto.stop_delay || 0;
      triggerDeviceSelect.value = auto.trigger_device_id;
      triggerValueInput.value = auto.trigger_value ?? 22;
      (auto.actions || []).forEach((a) => selectedActions.set(a.device_id, a.target_state));
    } catch (e) {
      showNotice("Błąd pobierania danych akcji.", "error");
      return;
    }
  } else {
    titleEl.textContent = "Nowa akcja (automatyzacja)";
  }

  // Pokaż/ukryj pole wartości progowej
  const isTemp = triggerTypeSelect.value === "temp_above" || triggerTypeSelect.value === "temp_below";
  const isMeter = triggerTypeSelect.value === "meter_above" || triggerTypeSelect.value === "meter_below";
  triggerValueGroup.hidden = !(isTemp || isMeter);
  const triggerValueLabel = document.getElementById("automation-trigger-value-label");
  if (triggerValueLabel) triggerValueLabel.textContent = isTemp ? "Wartość progowa (°C)" : "Wartość progowa";

  // Wypełnij listę urządzeń docelowych (akcje) z osobnym selectem on/off
  actionsListEl.innerHTML = allDevices
    .filter((d) => d.type !== "temperature_sensor" && d.type !== "analog_sensor")
    .map((d) => {
      const checked = selectedActions.has(d.id);
      const targetState = selectedActions.get(d.id) || "on";
      const isDimmer = d.meta?.button_mode === "smooth";
      const isBri = targetState.startsWith("brightness:");
      const briVal = isBri ? parseInt(targetState.split(":")[1], 10) : 50;
      const selState = isBri ? "brightness" : targetState;
      return `
      <label class="checklist-item automation-action-item">
        <input type="checkbox" name="auto_action_device" value="${d.id}" ${checked ? "checked" : ""}>
        <span>${d.name}</span>
        <select name="auto_action_state_${d.id}" class="form-select form-select-inline auto-action-state-sel" data-device="${d.id}">
          <option value="on" ${selState === "on" ? "selected" : ""}>Włącz</option>
          <option value="off" ${selState === "off" ? "selected" : ""}>Wyłącz</option>
          ${isDimmer ? `<option value="brightness" ${selState === "brightness" ? "selected" : ""}>Jasność</option>` : ""}
        </select>
        ${isDimmer ? `
          <span class="brightness-slider-wrap ${selState === "brightness" ? "" : "hidden"}" data-auto-bri-wrap="${d.id}">
            <input type="range" min="1" max="100" value="${briVal}" name="auto_action_brightness_${d.id}" class="brightness-inline-slider">
            <span class="brightness-val">${briVal}%</span>
          </span>
        ` : ""}
      </label>`;
    }).join("") || `<p class="empty-hint">Brak dostępnych urządzeń.</p>`;

  actionsListEl.querySelectorAll(".auto-action-state-sel").forEach((sel) => {
    const wrap = actionsListEl.querySelector(`[data-auto-bri-wrap="${sel.dataset.device}"]`);
    if (!wrap) return;
    sel.addEventListener("change", () => wrap.classList.toggle("hidden", sel.value !== "brightness"));
  });
  actionsListEl.querySelectorAll(".brightness-inline-slider").forEach((slider) => {
    const valEl = slider.nextElementSibling;
    slider.addEventListener("input", () => { if (valEl) valEl.textContent = `${slider.value}%`; });
  });

  openModal(elements.modalAutomationEditor);
}

async function saveAutomationFromForm() {
  const autoId = document.getElementById("automation-editor-id").value;
  const name = document.getElementById("automation-editor-name").value.trim();
  const isEnabled = document.getElementById("automation-editor-enabled").checked;
  const triggerType = document.getElementById("automation-trigger-type").value;
  const triggerDeviceId = Number(document.getElementById("automation-trigger-device").value);
  const triggerValue = (triggerType === "temp_above" || triggerType === "temp_below" || triggerType === "meter_above" || triggerType === "meter_below")
    ? parseFloat(document.getElementById("automation-trigger-value").value) : null;

  const checkedDevices = Array.from(document.querySelectorAll("#automation-actions-list input[type=checkbox]:checked"));
  const actions = checkedDevices.map((cb) => {
    const stateVal = document.querySelector(`select[name="auto_action_state_${cb.value}"]`)?.value || "on";
    let target_state;
    if (stateVal === "brightness") {
      const bri = document.querySelector(`[name="auto_action_brightness_${cb.value}"]`)?.value || "50";
      target_state = `brightness:${bri}`;
    } else {
      target_state = stateVal;
    }
    return { device_id: Number(cb.value), target_state };
  });

  if (!name) {
    showNotice("Podaj nazwę akcji.", "error");
    return;
  }
  if (actions.length === 0) {
    showNotice("Wybierz co najmniej jedno urządzenie docelowe.", "error");
    return;
  }

  const body = { name, is_enabled: isEnabled, trigger_type: triggerType, trigger_device_id: triggerDeviceId, trigger_value: triggerValue, actions,
    start_delay: Math.max(0, parseInt(document.getElementById("automation-start-delay").value, 10) || 0),
    stop_delay: Math.max(0, parseInt(document.getElementById("automation-stop-delay").value, 10) || 0),
  };

  try {
    if (autoId) {
      await api(`/automations/${autoId}`, { method: "PUT", body: JSON.stringify(body) });
      showNotice("Akcja zapisana.", "success");
    } else {
      await api("/automations", { method: "POST", body: JSON.stringify(body) });
      showNotice("Akcja dodana.", "success");
    }
    closeModal(elements.modalAutomationEditor);
    await bootstrapDashboard();
  } catch (error) {
    showNotice(`Błąd zapisu akcji: ${error.message}`, "error");
    console.error(error);
  }
}

async function confirmDeleteAutomation(autoId) {
  const auto = state.automations.find((a) => a.id === autoId);
  if (!window.confirm(`Usunąć akcję „${auto?.name || autoId}"?`)) return;
  try {
    await api(`/automations/${autoId}`, { method: "DELETE" });
    showNotice("Akcja usunięta.", "success");
    await bootstrapDashboard();
  } catch (error) {
    showNotice(`Błąd usuwania akcji: ${error.message}`, "error");
    console.error(error);
  }
}

function nudgeDimmer(deviceId, delta) {
  const key = String(deviceId);
  const device = findDeviceById(key);
  if (!device) {
    return;
  }

  const nextBrightness = Math.max(1, Math.min(100, getRenderedBrightness(device) + delta));
  dimmerPreviewBrightness.set(key, nextBrightness);
  renderRooms();
  flushDimmerSend(key, nextBrightness, { refreshDashboard: true }).catch((error) => {
    showNotice(`Nie udało się ustawić jasności: ${error.message}`, "error");
    console.error(error);
    bootstrapDashboard();
  });
}

function findDeviceById(deviceId) {
  for (const room of state.rooms) {
    const device = room.devices.find((entry) => String(entry.id) === String(deviceId));
    if (device) {
      return device;
    }
  }
  return null;
}

function findDeviceInState(deviceId) {
  for (const room of state.rooms) {
    const found = room.devices.find((d) => d.id === deviceId);
    if (found) return found;
  }
  return null;
}

function upsertDevice(device) {
  // Niemutowalna aktualizacja: podmieniamy tylko urządzenie o pasującym id.
  state.rooms = state.rooms.map((room) => ({
    ...room,
    devices: room.devices.map((entry) => (entry.id === device.id ? device : entry)),
  }));

  // Recompute group is_on based on actual device states in state.rooms.
  state.groups = state.groups.map((group) => {
    if (!group.devices || group.devices.length === 0) return group;
    const isOn = group.devices.every((m) => {
      const d = findDeviceInState(m.device_id);
      return d && d.type !== "temperature_sensor" && d.last_state === "on";
    });
    return { ...group, is_on: isOn };
  });

  // Recompute scene is_active based on actual device states in state.rooms.
  state.scenes = state.scenes.map((scene) => {
    const switchable = (scene.devices || []).filter((link) => {
      const d = findDeviceInState(link.device_id);
      return d && d.type !== "temperature_sensor";
    });
    const isActive = switchable.length > 0 && switchable.every((link) => {
      const d = findDeviceInState(link.device_id);
      return d && d.last_state === (link.target_state || "on");
    });
    return { ...scene, is_active: isActive };
  });

  renderRooms();
  renderGroups();
  renderScenes();
}

function prependLog(log) {
  // Dodanie logu na początek i ograniczenie listy do 12 wpisów.
  state.logs = [log, ...state.logs].slice(0, 12);
  renderLogs();
}

function formatDate(value) {
  return new Date(value).toLocaleString("pl-PL");
}

function formatState(device) {
  // Dla czujnika pokazujemy wartość z jednostką, dla reszty etykietę stanu.
  if (device.type === "temperature_sensor") {
    return `${device.last_state}°C`;
  }
  if (device.type === "analog_sensor") {
    const unit = device.meta?.value_unit || "";
    return unit ? `${device.last_state} ${unit}` : device.last_state;
  }
  return device.last_state === "on" ? "Włączone" : "Wyłączone";
}

function labelForType(type) {
  // Słownik nazw technicznych -> etykiety przyjazne użytkownikowi.
  const map = {
    light: "Oświetlenie",
    fan: "Wentylacja",
    heater: "CO",
    temperature_sensor: "Czujnik",
    analog_sensor: "Miernik",
    stove: "Piec"
  };
  return map[type] || type;
}

function setWsStatus(status) {
  const el = elements.wsStatus;
  if (!el) return;
  const map = {
    connected: { cls: "ws-connected", label: "● OK" },
    disconnected: { cls: "ws-disconnected", label: "● brak" },
    error: { cls: "ws-error", label: "● błąd" },
  };
  const entry = map[status] || map.disconnected;
  el.className = `ws-status ${entry.cls}`;
  el.textContent = entry.label;
}

function connectSocket() {
  if (typeof window.io !== "function") {
    console.warn("[Socket.IO] Biblioteka window.io niedostępna – brak aktualizacji czasu rzeczywistego.");
    setWsStatus("error");
    return;
  }

  const socketOrigin = new URL(config.API_BASE_URL).origin;
  // Zdarzenia czasu rzeczywistego odświeżają kafelki urządzeń, logi i statystyki między pełnymi bootstrapami.
  const socket = window.io(socketOrigin, {
    transports: ["websocket", "polling"],
    reconnectionAttempts: Infinity,
    reconnectionDelay: 2000,
  });

  socket.on("connect", () => {
    setWsStatus("connected");
    console.info("[Socket.IO] Połączono (transport:", socket.io.engine.transport.name, ")");
  });

  socket.on("disconnect", (reason) => {
    setWsStatus("disconnected");
    console.warn("[Socket.IO] Rozłączono:", reason);
  });

  socket.on("connect_error", (err) => {
    setWsStatus("error");
    console.error("[Socket.IO] Błąd połączenia:", err.message);
  });

  // Gdy backend wyśle zdarzenie, aktualizujemy tylko potrzebny fragment UI.
  socket.on("device:update", (device) => {
    // Nie podmieniaj kafelka podczas aktywnego przytrzymania monostabilnego,
    // bo re-render może wywołać pointercancel i przedwcześnie zwolnić przycisk.
    if (isMomentaryPressed(device.id)) {
      return;
    }
    upsertDevice(device);
  });
  socket.on("log:created", (log) => prependLog(log));
  socket.on("dashboard:stats", (stats) => {
    state.stats = stats;
    renderStats();
  });
  socket.on("yamaha:update", (amp) => {
    upsertYamahaAmp(amp);
  });
  socket.on("mibox:update", (device) => {
    upsertMiBox(device);
  });
  socket.on("weather:update", (weather) => {
    state.weather = weather;
    renderWeatherWidget(weather);
  });
}

function hasActiveControlInteraction() {
  return activeMomentaryButtons.size > 0 || activeDimmers.size > 0 || dimmerRequestTimers.size > 0;
}

async function pollDeviceStates() {
  if (document.hidden || hasActiveControlInteraction() || deviceStatePollInFlight) {
    return;
  }

  if (Date.now() - lastManualControlAt < DEVICE_STATE_POLL_COOLDOWN_AFTER_CONTROL_MS) {
    return;
  }

  deviceStatePollInFlight = true;
  try {
    const result = await api("/devices/sync-states", {
      method: "POST",
      body: JSON.stringify({}),
    });

    const updatedDevices = Array.isArray(result?.updated_devices) ? result.updated_devices : [];
    updatedDevices.forEach((device) => upsertDevice(device));

    if (result?.stats) {
      state.stats = result.stats;
      renderStats();
    }

    if (result?.generated_at) {
      elements.lastSync.textContent = formatDate(result.generated_at);
    }
  } finally {
    deviceStatePollInFlight = false;
  }
}

function initSocketIO() {
  try {
    connectSocket();
  } catch (err) {
    console.error("[Socket.IO] Krytyczny błąd inicjalizacji:", err);
    setWsStatus("error");
  }
}

function startDeviceStatePoll() {
  setInterval(() => {
    pollDeviceStates().catch((error) => {
      console.error("Nie udało się odświeżyć stanów urządzeń", error);
    });
  }, DEVICE_STATE_POLL_INTERVAL_MS);
  setInterval(() => {
    if (!document.hidden && !hasActiveControlInteraction() && !deviceStatePollInFlight) {
      bootstrapDashboard();
    }
  }, FULL_DASHBOARD_REFRESH_INTERVAL_MS);
}

document.getElementById("home-name").addEventListener("click", () => {
  // Kliknięcie w nazwę domu — brak akcji (jeden dom per serwer)
});

// ============================================================
// Zdarzenia domowe (HomeEvent)
// ============================================================

function escapeHtml(str) {
  return String(str)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

async function openHomeEventsModal() {
  const modalEl = document.getElementById("modal-home-events");
  openModal(modalEl);
  await loadHomeEventsList();
}

async function loadHomeEventsList() {
  const listEl = document.getElementById("home-events-list");
  if (!listEl) return;
  listEl.innerHTML = `<p class="empty-hint">Ładowanie…</p>`;
  try {
    const events = await api("/events");
    if (events.length === 0) {
      listEl.innerHTML = `<p class="empty-hint">Brak zdarzeń. Kliknij &laquo;+ Dodaj&raquo;, aby dodać pierwsze zdarzenie.</p>`;
      return;
    }
    listEl.innerHTML = events.map((ev) => {
      const dateStr = ev.event_date ? `<span class="log-date">${ev.event_date}</span>` : "";
      const catStr = ev.category ? `<span class="log-source">${escapeHtml(ev.category)}</span>` : "";
      const descStr = ev.description ? `<p style="margin:0.25rem 0 0; font-size:0.82rem; color:#9ca3af; white-space:pre-wrap;">${escapeHtml(ev.description)}</p>` : "";
      const attCount = ev.attachments ? ev.attachments.length : 0;
      const attBadge = attCount > 0 ? `<span title="${attCount} załącznik(ów)" style="font-size:0.8rem; color:#60a5fa;">📎 ${attCount}</span>` : "";
      return `
        <article class="log-entry" style="cursor:default;">
          <div style="display:flex; justify-content:space-between; align-items:flex-start; gap:0.5rem; flex-wrap:wrap;">
            <div>
              <strong>${escapeHtml(ev.title)}</strong>
              ${catStr} ${attBadge}
              ${descStr}
            </div>
            <div style="display:flex; gap:0.4rem; align-items:center; flex-shrink:0;">
              ${dateStr}
              <button class="ghost-button ghost-button-sm" onclick="openHomeEventEditor(${ev.id})">✏️</button>
              <button class="ghost-button ghost-button-sm" style="color:#ef4444;" onclick="deleteHomeEvent(${ev.id})">🗑</button>
            </div>
          </div>
        </article>`;
    }).join("");
  } catch (err) {
    listEl.innerHTML = `<p class="empty-hint">Błąd: ${escapeHtml(err.message)}</p>`;
  }
}

async function openHomeEventEditor(eventId) {
  const titleEl = document.getElementById("home-event-editor-title");
  const idInput = document.getElementById("home-event-editor-id");
  const titleInput = document.getElementById("home-event-title");
  const categoryInput = document.getElementById("home-event-category");
  const dateInput = document.getElementById("home-event-date");
  const descInput = document.getElementById("home-event-description");
  const attSection = document.getElementById("home-event-attachments-section");
  const statusEl = document.getElementById("home-event-upload-status");

  // Reset
  idInput.value = "";
  titleInput.value = "";
  categoryInput.value = "";
  dateInput.value = "";
  descInput.value = "";
  if (attSection) attSection.hidden = true;
  if (statusEl) statusEl.textContent = "";

  if (eventId) {
    titleEl.textContent = "Edycja zdarzenia";
    try {
      const ev = await api(`/events/${eventId}`);
      idInput.value = ev.id;
      titleInput.value = ev.title;
      categoryInput.value = ev.category || "";
      dateInput.value = ev.event_date || "";
      descInput.value = ev.description || "";
      if (attSection) {
        attSection.hidden = false;
        renderAttachmentsList(ev.attachments || [], ev.id);
      }
    } catch (err) {
      showNotice(`Błąd ładowania zdarzenia: ${err.message}`, "error");
      return;
    }
  } else {
    titleEl.textContent = "Nowe zdarzenie";
  }

  openModal(document.getElementById("modal-home-event-editor"));
}

function renderAttachmentsList(attachments, eventId) {
  const listEl = document.getElementById("home-event-attachments-list");
  if (!listEl) return;
  if (attachments.length === 0) {
    listEl.innerHTML = `<p style="font-size:0.82rem; color:#6b7280; margin:0;">Brak załączników.</p>`;
    return;
  }
  listEl.innerHTML = attachments.map((att) => {
    const sizeStr = att.file_size > 0 ? formatFileSize(att.file_size) : "";
    return `<div style="display:flex; align-items:center; gap:0.5rem; margin-bottom:0.3rem; font-size:0.82rem; flex-wrap:wrap;">
      <a href="#" class="att-download-link" style="color:#60a5fa; word-break:break-all;"
         data-att-id="${att.id}" data-att-name="${escapeHtml(att.original_name)}"
      >${escapeHtml(att.original_name)}</a>
      ${sizeStr ? `<span style="color:#6b7280;">(${sizeStr})</span>` : ""}
      <button class="ghost-button ghost-button-sm att-delete-btn" style="color:#ef4444; padding:0 0.3rem;"
        data-att-id="${att.id}" data-event-id="${eventId}">✕</button>
    </div>`;
  }).join("");

  // Event delegation: download
  listEl.querySelectorAll(".att-download-link").forEach((a) => {
    a.addEventListener("click", (e) => {
      e.preventDefault();
      downloadAttachment(Number(a.dataset.attId), a.dataset.attName);
    });
  });
  // Event delegation: delete
  listEl.querySelectorAll(".att-delete-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      deleteAttachmentFromEditor(Number(btn.dataset.attId), Number(btn.dataset.eventId));
    });
  });
}

async function downloadAttachment(attId, originalName) {
  try {
    const serverBase = config.API_BASE_URL.replace(/\/api$/, "");
    const resp = await fetch(`${serverBase}/api/attachments/${attId}`, {
      headers: { "X-API-Key": config.API_KEY },
    });
    if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
    const blob = await resp.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = originalName;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  } catch (err) {
    showNotice(`Błąd pobierania: ${err.message}`, "error");
  }
}

async function deleteAttachmentFromEditor(attId, eventId) {
  if (!confirm("Usunąć załącznik?")) return;
  try {
    await api(`/attachments/${attId}`, { method: "DELETE" });
    const ev = await api(`/events/${eventId}`);
    renderAttachmentsList(ev.attachments || [], eventId);
    showNotice("Załącznik usunięty.", "success");
  } catch (err) {
    showNotice(`Błąd: ${err.message}`, "error");
  }
}

async function saveHomeEventFromForm() {
  const idVal = document.getElementById("home-event-editor-id").value;
  const title = document.getElementById("home-event-title").value.trim();
  const category = document.getElementById("home-event-category").value.trim();
  const eventDate = document.getElementById("home-event-date").value;
  const description = document.getElementById("home-event-description").value.trim();

  if (!title) { showNotice("Tytuł jest wymagany.", "error"); return; }

  const payload = { title, category, event_date: eventDate || null, description };

  try {
    let ev;
    if (idVal) {
      ev = await api(`/events/${idVal}`, {
        method: "PUT",
        body: JSON.stringify(payload),
      });
    } else {
      ev = await api("/events", {
        method: "POST",
        body: JSON.stringify(payload),
      });
    }
    // Po zapisie pokaż sekcję załączników dla nowo utworzonego zdarzenia
    const idInput = document.getElementById("home-event-editor-id");
    const attSection = document.getElementById("home-event-attachments-section");
    idInput.value = ev.id;
    if (attSection) {
      attSection.hidden = false;
      renderAttachmentsList(ev.attachments || [], ev.id);
    }
    document.getElementById("home-event-editor-title").textContent = "Edycja zdarzenia";
    showNotice("Zdarzenie zapisane.", "success");
    await loadHomeEventsList();
  } catch (err) {
    showNotice(`Błąd zapisu: ${err.message}`, "error");
  }
}

async function deleteHomeEvent(eventId) {
  if (!confirm("Usunąć zdarzenie i wszystkie jego załączniki?")) return;
  try {
    await api(`/events/${eventId}`, { method: "DELETE" });
    showNotice("Zdarzenie usunięte.", "success");
    await loadHomeEventsList();
  } catch (err) {
    showNotice(`Błąd: ${err.message}`, "error");
  }
}

async function handleHomeEventFileUpload(files) {
  const eventId = document.getElementById("home-event-editor-id").value;
  if (!eventId) {
    showNotice("Najpierw zapisz zdarzenie, aby dodać załączniki.", "error");
    return;
  }
  const statusEl = document.getElementById("home-event-upload-status");
  let successCount = 0;
  for (const file of files) {
    if (statusEl) statusEl.textContent = `Przesyłanie: ${file.name}…`;
    const formData = new FormData();
    formData.append("file", file);
    try {
      const serverBase = config.API_BASE_URL.replace(/\/api$/, "");
      const resp = await fetch(`${serverBase}/api/events/${eventId}/attachments`, {
        method: "POST",
        headers: { "X-API-Key": config.API_KEY },
        body: formData,
      });
      if (!resp.ok) {
        const errData = await resp.json().catch(() => ({}));
        throw new Error(errData.error || `HTTP ${resp.status}`);
      }
      successCount++;
    } catch (err) {
      showNotice(`Błąd przesyłania ${file.name}: ${err.message}`, "error");
    }
  }
  if (statusEl) statusEl.textContent = "";
  if (successCount > 0) {
    // Odśwież listę załączników i zdarzenia
    const ev = await api(`/events/${eventId}`);
    renderAttachmentsList(ev.attachments || [], Number(eventId));
    showNotice(`Przesłano ${successCount} plik(ów).`, "success");
    await loadHomeEventsList();
  }
}

function formatFileSize(bytes) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

// Rejestracja listenerów dla Zdarzeń domowych
document.getElementById("nav-home-events").addEventListener("click", () => openHomeEventsModal());
document.getElementById("add-home-event-button").addEventListener("click", () => openHomeEventEditor(null));
document.getElementById("home-event-editor-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  await saveHomeEventFromForm();
});
document.getElementById("home-event-file-input").addEventListener("change", async (e) => {
  if (e.target.files.length > 0) {
    await handleHomeEventFileUpload(Array.from(e.target.files));
    e.target.value = ""; // reset input
  }
});

// ============================================================
// Inicjalizacja: sprawdź sesję lub pokaż login
// ============================================================
if (getSession()) {
  showApp();
  bootstrapDashboard();
  initSocketIO();
  startDeviceStatePoll();
} else {
  showLogin();
}
