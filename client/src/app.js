const config = window.PYHOME_CONFIG;
// Jeden obiekt stanu dla całego dashboardu (prosty model bez frameworka).
const state = {
  rooms: [],
  scenes: [],
  schedules: [],
  logs: [],
  stats: {},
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

// Cache referencji do elementów DOM, żeby nie wyszukiwać ich wielokrotnie.
const elements = {
  shell: document.querySelector(".shell"),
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

let noticeTimer = null;
const noticeElement = createNoticeElement();
let deviceStatePollInFlight = false;
let lastManualControlAt = 0;

window.addEventListener("pointerup", (event) => releaseMomentaryPointer(event.pointerId));
window.addEventListener("pointercancel", (event) => releaseMomentaryPointer(event.pointerId));
window.addEventListener("blur", () => releaseAllMomentaryButtons());
document.addEventListener("visibilitychange", () => {
  if (document.hidden) {
    releaseAllMomentaryButtons();
  }
});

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
    showNotice(`Błąd połączenia z serwerem: ${error.message}`, "error");
    console.error(error);
  }
}

function renderStats() {
  // Przygotowanie danych kart, potem zamiana na HTML przez map().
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
  // Render wszystkich pomieszczeń i ich urządzeń.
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

  bindRoomControls();
}

function renderDevice(device) {
  // Flagi sterują klasami CSS i typem dostępnych akcji.
  const active = device.last_state === "on";
  const sensor = device.type === "temperature_sensor";

  return `
    <article class="device-card ${active ? "is-on" : ""} ${sensor ? "is-sensor" : ""}">
      <div>
        <strong>${device.name}</strong>
        <p>${labelForType(device.type)} • ${device.controller_name}</p>
      </div>
      <div class="device-footer ${sensor ? "has-status" : "is-control-only"}">
        ${sensor ? `<span class="state-pill">${formatState(device)}</span>${renderSensorActions(device)}` : renderRelayActions(device)}
      </div>
    </article>
  `;
}

function renderSensorActions(device) {
  // Czujnik ma tylko ręczne odświeżenie pomiaru.
  return `
    <button class="small-button" data-device-id="${device.id}" data-action="refresh">Odśwież</button>
  `;
}

function renderRelayActions(device) {
  const buttonMode = getButtonMode(device);
  if (buttonMode === "smooth") {
    const brightness = getRenderedBrightness(device);
    const active = device.last_state === "on";
    const fillWidth = active ? brightness : 0;
    const statusLabel = active ? `Wł. • ${brightness}%` : `Wył. • ${brightness}%`;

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
            <span class="dimmer-device">${device.controller_name}</span>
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
        await controlDevice(button.dataset.deviceId, action, button.dataset.value, {
          refreshDashboard: !liveSyncAction,
          syncDevice: liveSyncAction,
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
    .map(
      (scene) => {
        return `
        <button
          type="button"
          class="device-toggle scene-chip scene-chip-trigger"
          data-scene-id="${scene.id}"
          aria-pressed="false"
        >
          <span>${scene.name}</span>
          <small>${scene.devices.length} urządzeń</small>
        </button>
      `;
      },
    )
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
}

function renderSchedules() {
  // Harmonogramy są tylko podglądem (bez akcji z poziomu tego widoku).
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
    status.textContent = `${isOn ? "Wł." : "Wył."} • ${normalized}%`;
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

function upsertDevice(device) {
  // Niemutowalna aktualizacja: podmieniamy tylko urządzenie o pasującym id.
  state.rooms = state.rooms.map((room) => ({
    ...room,
    devices: room.devices.map((entry) => (entry.id === device.id ? device : entry)),
  }));
  renderRooms();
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
  // Dla czujnika pokazujemy wartość temperatury, dla reszty etykietę stanu.
  if (device.type === "temperature_sensor") {
    return `${device.last_state}°C`;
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
    stove: "Piec"
  };
  return map[type] || type;
}

function connectSocket() {
  const socketOrigin = new URL(config.API_BASE_URL).origin;
  // Zdarzenia czasu rzeczywistego odświeżają kafelki urządzeń, logi i statystyki między pełnymi bootstrapami.
  const socket = window.io(socketOrigin, {
    transports: ["websocket", "polling"],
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

bootstrapDashboard();
connectSocket();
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
