const config = window.PYHOME_CONFIG;
const state = {
  rooms: [],
  scenes: [],
  schedules: [],
  logs: [],
  stats: {},
};
const sensorRefreshTimers = new Map();

const elements = {
  homeName: document.getElementById("home-name"),
  homeAddress: document.getElementById("home-address"),
  connectionMode: document.getElementById("connection-mode"),
  lastSync: document.getElementById("last-sync"),
  stats: document.getElementById("stats"),
  roomsGrid: document.getElementById("rooms-grid"),
  scenesList: document.getElementById("scenes-list"),
  schedulesList: document.getElementById("schedules-list"),
  logsList: document.getElementById("logs-list"),
  refreshButton: document.getElementById("refresh-button"),
};

elements.refreshButton.addEventListener("click", () => bootstrapDashboard());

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
    throw new Error(`API ${response.status}`);
  }

  return response.json();
}

async function bootstrapDashboard() {
  try {
    const payload = await api("/bootstrap");
    state.rooms = payload.rooms;
    state.scenes = payload.scenes;
    state.schedules = payload.schedules;
    state.logs = payload.logs;
    state.stats = payload.stats;

    elements.homeName.textContent = payload.home.name || "PyHome";
    elements.homeAddress.textContent = payload.home.address || "";
    elements.connectionMode.textContent = payload.connection_mode;
    elements.lastSync.textContent = formatDate(payload.generated_at);

    renderStats();
    renderRooms();
    renderScenes();
    renderSchedules();
    renderLogs();
    syncSensorRefreshTimers();
  } catch (error) {
    elements.homeName.textContent = "Błąd połączenia";
    elements.homeAddress.textContent = "Sprawdź serwer i klucz API klienta.";
    console.error(error);
  }
}

function renderStats() {
  const cards = [
    { label: "Pomieszczenia", value: state.stats.rooms ?? "-" },
    { label: "Urządzenia", value: state.stats.devices ?? "-" },
    { label: "Aktywne światła", value: state.stats.active_lights ?? "-" },
    {
      label: "Średnia temperatura",
      value: state.stats.average_temperature != null ? `${state.stats.average_temperature}°C` : "brak",
    },
  ];

  elements.stats.innerHTML = cards
    .map(
      (card) => `
        <article class="stat-card">
          <span>${card.label}</span>
          <strong>${card.value}</strong>
        </article>
      `,
    )
    .join("");
}

function renderRooms() {
  elements.roomsGrid.innerHTML = state.rooms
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

  elements.roomsGrid.querySelectorAll("[data-action]").forEach((button) => {
    button.addEventListener("click", async () => {
      const deviceId = button.dataset.deviceId;
      const action = button.dataset.action;
      const value = button.dataset.value;
      await controlDevice(deviceId, action, value);
    });
  });
}

function renderDevice(device) {
  const active = device.last_state === "on";
  const sensor = device.type === "temperature_sensor";

  return `
    <article class="device-card ${active ? "is-on" : ""} ${sensor ? "is-sensor" : ""}">
      <div>
        <strong>${device.name}</strong>
        <p>${labelForType(device.type)} • ${device.controller_name}</p>
      </div>
      <div class="device-footer">
        <span class="state-pill">${formatState(device)}</span>
        ${sensor ? renderSensorActions(device) : renderRelayActions(device)}
      </div>
    </article>
  `;
}

function renderSensorActions(device) {
  return `
    <button class="small-button" data-device-id="${device.id}" data-action="refresh">Odśwież</button>
  `;
}

function renderRelayActions(device) {
  return `
    <div class="inline-actions">
      <button class="small-button" data-device-id="${device.id}" data-action="toggle">Przełącz</button>
      <button class="small-button ghost" data-device-id="${device.id}" data-action="set_state" data-value="on">ON</button>
      <button class="small-button ghost" data-device-id="${device.id}" data-action="set_state" data-value="off">OFF</button>
    </div>
  `;
}

function renderScenes() {
  elements.scenesList.innerHTML = state.scenes
    .map(
      (scene) => `
        <button type="button" class="scene-chip scene-chip-toggle ${scene.is_active ? "is-active" : ""}" data-scene-id="${scene.id}" data-scene-active="${scene.is_active ? "1" : "0"}">
          <span>${scene.name}</span>
          <small>${scene.devices.length} urządzeń</small>
          <small class="scene-status">${scene.is_active ? "Aktywna" : "Nieaktywna"}</small>
        </button>
      `,
    )
    .join("");

  elements.scenesList.querySelectorAll(".scene-chip-toggle[data-scene-id][data-scene-active]").forEach((card) => {
    card.addEventListener("click", async () => {
      const targetState = card.dataset.sceneActive === "1" ? "off" : "on";
      await api(`/scenes/${card.dataset.sceneId}/activate`, {
        method: "POST",
        body: JSON.stringify({ state: targetState }),
      });
      await bootstrapDashboard();
    });
  });
}

function renderSchedules() {
  elements.schedulesList.innerHTML = state.schedules
    .map(
      (schedule) => `
        <article class="schedule-card ${schedule.is_enabled ? "" : "is-disabled"}">
          <strong>${schedule.name}</strong>
          <p>${schedule.room_name || "Globalny"}</p>
          <span>${schedule.week_day} • ${schedule.start_time} - ${schedule.stop_time}</span>
        </article>
      `,
    )
    .join("");
}

function renderLogs() {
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

async function controlDevice(deviceId, action, value) {
  const body = { action };
  if (value !== undefined) {
    body.value = value;
  }

  await api(`/device/${deviceId}/control`, {
    method: "POST",
    body: JSON.stringify(body),
  });

  await bootstrapDashboard();
}

async function refreshTemperatureDevice(deviceId) {
  await api(`/device/${deviceId}/control`, {
    method: "POST",
    body: JSON.stringify({ action: "refresh" }),
  });
}

// Utrzymuje jeden timer odpytywania na czujnik temperatury i synchronizuje je po każdym odświeżeniu dashboardu.
function syncSensorRefreshTimers() {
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
    const desiredMs = desiredIntervals.get(deviceId);
    if (desiredMs === undefined || desiredMs !== entry.intervalMs) {
      clearInterval(entry.timerId);
      sensorRefreshTimers.delete(deviceId);
    }
  });

  desiredIntervals.forEach((intervalMs, deviceId) => {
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

function upsertDevice(device) {
  state.rooms = state.rooms.map((room) => ({
    ...room,
    devices: room.devices.map((entry) => (entry.id === device.id ? device : entry)),
  }));
  renderRooms();
}

function prependLog(log) {
  state.logs = [log, ...state.logs].slice(0, 12);
  renderLogs();
}

function formatDate(value) {
  return new Date(value).toLocaleString("pl-PL");
}

function formatState(device) {
  if (device.type === "temperature_sensor") {
    return `${device.last_state}°C`;
  }
  return device.last_state === "on" ? "Włączone" : "Wyłączone";
}

function labelForType(type) {
  const map = {
    light: "Oświetlenie",
    fan: "Wentylacja",
    heater: "CO",
    temperature_sensor: "Czujnik",
  };
  return map[type] || type;
}

function connectSocket() {
  const socketOrigin = new URL(config.API_BASE_URL).origin;
  // Zdarzenia czasu rzeczywistego odświeżają kafelki urządzeń, logi i statystyki między pełnymi bootstrapami.
  const socket = window.io(socketOrigin, {
    transports: ["websocket", "polling"],
  });

  socket.on("device:update", (device) => upsertDevice(device));
  socket.on("log:created", (log) => prependLog(log));
  socket.on("dashboard:stats", (stats) => {
    state.stats = stats;
    renderStats();
  });
}

bootstrapDashboard();
connectSocket();
setInterval(bootstrapDashboard, 45000); 
