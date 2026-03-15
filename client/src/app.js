const config = window.PYHOME_CONFIG;
// Jeden obiekt stanu dla ca┼éego dashboardu (prosty model bez frameworka).
const state = {
  rooms: [],
  scenes: [],
  schedules: [],
  logs: [],
  stats: {},
};
// Mapa: deviceId -> { timerId, intervalMs }, aby nie tworzy─ç duplikat├│w timer├│w.
const sensorRefreshTimers = new Map();
const deviceActionQueue = new Map();
const activeMomentaryButtons = new Map();
const activeDimmers = new Map();
const dimmerPreviewBrightness = new Map();
const dimmerRequestTimers = new Map();
const DEVICE_STATE_POLL_INTERVAL_MS = 12000; // Interwa┼é odpytywania stan├│w urz─ůdze┼ä (je┼Ťli nie ma aktywnych interakcji).
const FULL_DASHBOARD_REFRESH_INTERVAL_MS = 45000; // Co jaki czas od┼Ťwie┼╝a─ç ca┼éy dashboard, nawet bez zdarze┼ä (np. dla aktualizacji statystyk).
const DEVICE_STATE_POLL_COOLDOWN_AFTER_CONTROL_MS = 1500;

// Cache referencji do element├│w DOM, ┼╝eby nie wyszukiwa─ç ich wielokrotnie.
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
  navSchedulesCount: document.getElementById("nav-schedules-count"),
  modalSchedules: document.getElementById("modal-schedules"),
  modalLogs: document.getElementById("modal-logs"),
  modalTemperature: document.getElementById("modal-temperature"),
  modalSceneEditor: document.getElementById("modal-scene-editor"),
  modalScheduleEditor: document.getElementById("modal-schedule-editor"),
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

// Przyciski szybkiej nawigacji.
document.getElementById("nav-schedules").addEventListener("click", () => openSchedulesModal());
document.getElementById("nav-logs").addEventListener("click", () => openLogsModal());
document.getElementById("add-scene-button").addEventListener("click", () => openSceneEditor(null));
document.getElementById("add-schedule-button").addEventListener("click", () => openScheduleEditor(null));

// Zamkni─Öcie modala przez przycisk ÔťĽ.
document.querySelectorAll(".modal-close[data-close]").forEach((btn) => {
  btn.addEventListener("click", () => closeModal(document.getElementById(btn.dataset.close)));
});

// Zamkni─Öcie modala przez klikni─Öcie t┼éa.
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

// Przyciski zakresu wykresu temperatury.
document.querySelectorAll(".chart-range-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".chart-range-btn").forEach((b) => b.classList.remove("is-active"));
    btn.classList.add("is-active");
    activeTemperatureRange = btn.dataset.range;
    loadTemperatureChart();
  });
});

// Wsp├│lny helper do wszystkich uwierzytelnionych zapyta┼ä do API backendu.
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
      // Brak poprawnego JSON w odpowiedzi - zostaje domy┼Ťlny komunikat.
    }
    throw new Error(errorMessage);
  }

  return response.json();
}

async function bootstrapDashboard() {
  try {
    // Jedno zapytanie zwraca ca┼éy "snapshot" danych potrzebnych do widoku.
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

    if (elements.navSchedulesCount) {
      elements.navSchedulesCount.textContent = state.schedules.length;
    }
  } catch (error) {
    elements.homeName.textContent = "B┼é─ůd po┼é─ůczenia";
    elements.homeAddress.textContent = "Sprawd┼║ serwer i klucz API klienta.";
    showNotice(`B┼é─ůd po┼é─ůczenia z serwerem: ${error.message}`, "error");
    console.error(error);
  }
}

function renderStats() {
  // Przygotowanie danych kart, potem zamiana na HTML przez map().
  const cards = [
    { label: "Pomieszczenia", value: state.stats.rooms ?? "-" },
    { label: "Urz─ůdzenia", value: state.stats.devices ?? "-" },
    { label: "Aktywne ┼Ťwiat┼éa", value: state.stats.active_lights ?? "-" },
    {
      label: "┼Ürednia temperatura",
      value: state.stats.average_temperature != null ? `${state.stats.average_temperature}┬░C` : "brak",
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
  // Render wszystkich pomieszcze┼ä i ich urz─ůdze┼ä.
  elements.roomsGrid.innerHTML = state.rooms
    .map(
      (room) => `
        <section class="room-card">
          <div class="room-header">
            <h3>${room.name}</h3>
            <span>${room.devices.length} urz─ůdze┼ä</span>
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
  // Flagi steruj─ů klasami CSS i typem dost─Öpnych akcji.
  const active = device.last_state === "on";
  const sensor = device.type === "temperature_sensor";

  return `
    <article class="device-card ${active ? "is-on" : ""} ${sensor ? "is-sensor" : ""}">
      <div>
        <strong>${device.name}</strong>
        <p>${labelForType(device.type)} ÔÇó ${device.controller_name}</p>
      </div>
      <div class="device-footer ${sensor ? "has-status" : "is-control-only"}">
        ${sensor ? `<span class="state-pill">${formatState(device)}</span>${renderSensorActions(device)}` : renderRelayActions(device)}
      </div>
    </article>
  `;
}

function renderSensorActions(device) {
  // Czujnik ma r─Öczne od┼Ťwie┼╝enie pomiaru oraz klikni─Öcie otwiera wykres.
  return `
    <button class="small-button sensor-chart-btn" data-device-id="${device.id}" data-device-name="${device.name}" data-action="open-chart" title="Poka┼╝ wykres">­čôł</button>
    <button class="small-button" data-device-id="${device.id}" data-action="refresh">Od┼Ťwie┼╝</button>
  `;
}

function renderRelayActions(device) {
  const buttonMode = getButtonMode(device);
  if (buttonMode === "smooth") {
    const brightness = getRenderedBrightness(device);
    const active = device.last_state === "on";
    const fillWidth = active ? brightness : 0;
    const statusLabel = active ? `W┼é. ÔÇó ${brightness}%` : `Wy┼é. ÔÇó ${brightness}%`;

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
          aria-label="Regulacja jasno┼Ťci ${device.name}"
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
  const label = buttonMode === "monostable" ? "" : illuminated ? "W┼é─ůczone" : "Wy┼é─ůczone";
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

    if (button.dataset.action === "refresh") {
      button.addEventListener("click", async () => {
        try {
          await controlDevice(button.dataset.deviceId, button.dataset.action, button.dataset.value);
        } catch (error) {
          showNotice(`Nie uda┼éo si─Ö wykona─ç akcji: ${error.message}`, "error");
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
        showNotice(`Nie uda┼éo si─Ö wykona─ç akcji: ${error.message}`, "error");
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
      showNotice(`Nie uda┼éo si─Ö wcisn─ů─ç przycisku: ${error.message}`, "error");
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
    showNotice(`Nie uda┼éo si─Ö zwolni─ç przycisku: ${error.message}`, "error");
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
  // Scena dzia┼éa jako akcja chwilowa: uruchamia zapisane stany docelowe urz─ůdze┼ä.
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
            <small>${scene.devices.length} urz─ůdze┼ä</small>
          </button>
          <div class="scene-actions">
            <button class="small-button ghost" data-edit-scene="${scene.id}" title="Edytuj">ÔťĆ´ŞĆ</button>
            <button class="small-button ghost danger" data-delete-scene="${scene.id}" title="Usu┼ä">­čŚĹ´ŞĆ</button>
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
          const details = failedNames ? ` Nie uda┼éo si─Ö: ${failedNames}.` : "";
          showNotice(`Scena uruchomiona cz─Ö┼Ťciowo.${details}`, "warning");
        } else {
          showNotice("Scena zosta┼éa uruchomiona.", "success");
        }

        await bootstrapDashboard();
      } catch (error) {
        showNotice(`Nie uda┼éo si─Ö uruchomi─ç sceny: ${error.message}`, "error");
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
  elements.schedulesList.innerHTML = state.schedules.length === 0
    ? `<p class="empty-hint">Brak harmonogram├│w. Kliknij ÔÇ×+ Dodaj harmonogram".</p>`
    : state.schedules
        .map(
          (schedule) => `
            <article class="schedule-card ${schedule.is_enabled ? "" : "is-disabled"}">
              <div class="schedule-card-body">
                <strong>${schedule.name}</strong>
                <p>${schedule.room_name || "Globalny"}</p>
                <span>${schedule.week_day} ÔÇó ${schedule.start_time} ÔÇô ${schedule.stop_time}</span>
              </div>
              <div class="schedule-card-actions">
                <button class="small-button ghost" data-edit-schedule="${schedule.id}" title="Edytuj">ÔťĆ´ŞĆ</button>
                <button class="small-button ghost danger" data-delete-schedule="${schedule.id}" title="Usu┼ä">­čŚĹ´ŞĆ</button>
              </div>
            </article>
          `,
        )
        .join("");

  elements.schedulesList.querySelectorAll("[data-edit-schedule]").forEach((btn) => {
    btn.addEventListener("click", () => openScheduleEditor(Number(btn.dataset.editSchedule)));
  });

  elements.schedulesList.querySelectorAll("[data-delete-schedule]").forEach((btn) => {
    btn.addEventListener("click", () => confirmDeleteSchedule(Number(btn.dataset.deleteSchedule)));
  });
}

function renderLogs() {
  // Lista ostatnich zdarze┼ä urz─ůdze┼ä.
  elements.logsList.innerHTML = state.logs
    .map(
      (log) => `
        <article class="log-entry">
          <strong>${log.device_name}</strong>
          <span>${log.value}</span>
          <small>${log.source} ÔÇó ${formatDate(log.timestamp)}</small>
        </article>
      `,
    )
    .join("");
}

async function controlDevice(deviceId, action, value, options = {}) {
  // Endpoint sterowania jest wsp├│lny, a szczeg├│┼éy akcji id─ů w body.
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

  // Po zmianie stanu pobieramy ┼Ťwie┼╝e dane ca┼éego dashboardu.
  if (refreshDashboard) {
    await bootstrapDashboard();
  }

  return device;
}

async function refreshTemperatureDevice(deviceId) {
  // Osobna funkcja dla czytelno┼Ťci i obs┼éugi cyklicznego od┼Ťwie┼╝ania czujnik├│w.
  await api(`/device/${deviceId}/control`, {
    method: "POST",
    body: JSON.stringify({ action: "refresh" }),
  });
}

// Utrzymuje jeden timer odpytywania na czujnik temperatury i synchronizuje je po ka┼╝dym od┼Ťwie┼╝eniu dashboardu.
function syncSensorRefreshTimers() {
  // desiredIntervals = "jak powinno by─ç" po ostatnim bootstrapie.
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
    // Usuwamy timery, kt├│re ju┼╝ nie s─ů potrzebne lub maj─ů inny interwa┼é.
    const desiredMs = desiredIntervals.get(deviceId);
    if (desiredMs === undefined || desiredMs !== entry.intervalMs) {
      clearInterval(entry.timerId);
      sensorRefreshTimers.delete(deviceId);
    }
  });

  desiredIntervals.forEach((intervalMs, deviceId) => {
    // Dla brakuj─ůcych timer├│w tworzymy nowe od┼Ťwie┼╝anie cykliczne.
    if (sensorRefreshTimers.has(deviceId)) {
      return;
    }

    const timerId = setInterval(() => {
      refreshTemperatureDevice(deviceId).catch((error) => {
        console.error(`B┼é─ůd od┼Ťwie┼╝ania czujnika ${deviceId}`, error);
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
  // Ogranicza interwa┼é od┼Ťwie┼╝ania do bezpiecznego zakresu, aby unikn─ů─ç zbyt cz─Östych lub zbyt rzadkich aktualizacji.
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
      showNotice(`Nie uda┼éo si─Ö ustawi─ç jasno┼Ťci: ${error.message}`, "error");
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
    status.textContent = `${isOn ? "W┼é." : "Wy┼é."} ÔÇó ${normalized}%`;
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
      showNotice(`Nie uda┼éo si─Ö ustawi─ç jasno┼Ťci: ${error.message}`, "error");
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
// Schedules modal
// ============================================================

function openSchedulesModal() {
  renderSchedules();
  openModal(elements.modalSchedules);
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
      ? `<p class="empty-hint">Brak zdarze┼ä.</p>`
      : logs.map((log) => `
          <article class="log-entry">
            <strong>${log.device_name}</strong>
            <span>${log.value}</span>
            <small>${log.source} ÔÇó ${formatDate(log.timestamp)}</small>
          </article>
        `).join("");
  } catch (error) {
    if (elements.logsList) {
      elements.logsList.innerHTML = `<p class="empty-hint">B┼é─ůd pobierania zdarze┼ä.</p>`;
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

    if (temperatureChart) {
      temperatureChart.data.labels = labels;
      temperatureChart.data.datasets[0].data = values;
      temperatureChart.update();
    } else {
      temperatureChart = new Chart(canvas, {
        type: "line",
        data: {
          labels,
          datasets: [{
            label: `Temperatura (┬░C)`,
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
                label: (ctx) => `${ctx.parsed.y} ┬░C`,
              },
            },
          },
          scales: {
            x: {
              ticks: { color: "#9eb5c8", maxRotation: 45, autoSkip: true, maxTicksLimit: 10 },
              grid: { color: "rgba(162, 210, 255, 0.08)" },
            },
            y: {
              ticks: { color: "#9eb5c8", callback: (v) => `${v}┬░C` },
              grid: { color: "rgba(162, 210, 255, 0.08)" },
            },
          },
        },
      });
    }
  } catch (error) {
    if (noDataEl) noDataEl.hidden = false;
    console.error("B┼é─ůd wykresu temperatury", error);
  }
}

// Zniszcz wykres przy zamkni─Öciu modala.
document.getElementById("modal-temperature").addEventListener("transitionend", () => {});
document.querySelector("[data-close='modal-temperature']").addEventListener("click", () => {
  if (temperatureChart) { temperatureChart.destroy(); temperatureChart = null; }
});

// ============================================================
// Scene editor
// ============================================================

let allDevicesForScene = [];

async function openSceneEditor(sceneId) {
  try {
    allDevicesForScene = await api("/devices-list");
  } catch (e) {
    allDevicesForScene = [];
  }

  const form = document.getElementById("scene-editor-form");
  const idInput = document.getElementById("scene-editor-id");
  const nameInput = document.getElementById("scene-editor-name");
  const titleEl = document.getElementById("scene-editor-title");
  const devicesEl = document.getElementById("scene-devices-list");

  form.reset();
  idInput.value = sceneId || "";

  let existingDevices = {};
  if (sceneId) {
    titleEl.textContent = "Edytuj scen─Ö";
    try {
      const scene = await api(`/scenes/${sceneId}`);
      nameInput.value = scene.name;
      scene.devices.forEach((d) => { existingDevices[d.device_id] = d.target_state; });
    } catch (e) {
      showNotice("B┼é─ůd pobierania danych sceny.", "error");
      return;
    }
  } else {
    titleEl.textContent = "Nowa scena";
  }

  devicesEl.innerHTML = allDevicesForScene.map((d) => {
    const checked = existingDevices[d.id] !== undefined ? "checked" : "";
    const targetOn = (existingDevices[d.id] || "on") === "on";
    return `
      <label class="checklist-item">
        <input type="checkbox" name="scene_device" value="${d.id}" ${checked}>
        <span>${d.name}</span>
        <select class="form-select-inline" name="scene_device_state_${d.id}">
          <option value="on" ${targetOn ? "selected" : ""}>W┼é─ůcz</option>
          <option value="off" ${!targetOn ? "selected" : ""}>Wy┼é─ůcz</option>
        </select>
      </label>
    `;
  }).join("") || `<p class="empty-hint">Brak dost─Öpnych urz─ůdze┼ä.</p>`;

  openModal(elements.modalSceneEditor);
}

async function saveSceneFromForm() {
  const sceneId = document.getElementById("scene-editor-id").value;
  const name = document.getElementById("scene-editor-name").value.trim();
  const checkedBoxes = document.querySelectorAll("#scene-devices-list input[type=checkbox]:checked");
  const devices = Array.from(checkedBoxes).map((cb) => ({
    device_id: Number(cb.value),
    target_state: document.querySelector(`[name="scene_device_state_${cb.value}"]`)?.value || "on",
  }));

  if (!name || devices.length === 0) {
    showNotice("Podaj nazw─Ö i wybierz co najmniej jedno urz─ůdzenie.", "error");
    return;
  }

  try {
    if (sceneId) {
      await api(`/scenes/${sceneId}`, { method: "PUT", body: JSON.stringify({ name, devices }) });
      showNotice("Scena zapisana.", "success");
    } else {
      await api("/scenes", { method: "POST", body: JSON.stringify({ name, devices }) });
      showNotice("Scena dodana.", "success");
    }
    closeModal(elements.modalSceneEditor);
    await bootstrapDashboard();
  } catch (error) {
    showNotice(`B┼é─ůd zapisu sceny: ${error.message}`, "error");
    console.error(error);
  }
}

async function confirmDeleteScene(sceneId) {
  const scene = state.scenes.find((s) => s.id === sceneId);
  if (!window.confirm(`Usun─ů─ç scen─Ö ÔÇ×${scene?.name || sceneId}"?`)) return;
  try {
    await api(`/scenes/${sceneId}`, { method: "DELETE" });
    showNotice("Scena usuni─Öta.", "success");
    await bootstrapDashboard();
  } catch (error) {
    showNotice(`B┼é─ůd usuwania sceny: ${error.message}`, "error");
    console.error(error);
  }
}

// ============================================================
// Schedule editor
// ============================================================

let allDevicesForSchedule = [];
let allScenesForSchedule = [];
let allRoomsForSchedule = [];

async function openScheduleEditor(scheduleId) {
  try {
    [allDevicesForSchedule, allScenesForSchedule, allRoomsForSchedule] = await Promise.all([
      api("/devices-list"),
      api("/schedules").then(() => api("/scenes")),
      api("/rooms-list"),
    ]);
    // api("/scenes") zwraca aktualn─ů list─Ö scen
    allScenesForSchedule = state.scenes;
  } catch (e) {
    allDevicesForSchedule = [];
    allScenesForSchedule = state.scenes;
    allRoomsForSchedule = [];
  }

  const form = document.getElementById("schedule-editor-form");
  const idInput = document.getElementById("schedule-editor-id");
  const nameInput = document.getElementById("schedule-editor-name");
  const roomSelect = document.getElementById("schedule-editor-room");
  const weekdayInput = document.getElementById("schedule-editor-weekday");
  const startInput = document.getElementById("schedule-editor-start");
  const stopInput = document.getElementById("schedule-editor-stop");
  const enabledInput = document.getElementById("schedule-editor-enabled");
  const titleEl = document.getElementById("schedule-editor-title");
  const devicesEl = document.getElementById("schedule-devices-list");
  const scenesEl = document.getElementById("schedule-scenes-list");

  form.reset();
  idInput.value = scheduleId || "";

  // Wype┼énij list─Ö pomieszcze┼ä.
  roomSelect.innerHTML = `<option value="">Globalny</option>` +
    allRoomsForSchedule.map((r) => `<option value="${r.id}">${r.name}</option>`).join("");

  let selDeviceIds = new Set();
  let selSceneIds = new Set();

  if (scheduleId) {
    titleEl.textContent = "Edytuj harmonogram";
    try {
      const sch = await api(`/schedules/${scheduleId}`);
      nameInput.value = sch.name;
      weekdayInput.value = sch.week_day;
      startInput.value = sch.start_time;
      stopInput.value = sch.stop_time;
      enabledInput.checked = sch.is_enabled;
      roomSelect.value = sch.room_id || "";
      sch.devices.forEach((d) => selDeviceIds.add(d.device_id));
      sch.scenes.forEach((s) => selSceneIds.add(s.scene_id));
    } catch (e) {
      showNotice("B┼é─ůd pobierania danych harmonogramu.", "error");
      return;
    }
  } else {
    titleEl.textContent = "Nowy harmonogram";
    weekdayInput.value = "1-7";
    startInput.value = "18:00";
    stopInput.value = "23:00";
    enabledInput.checked = true;
  }

  devicesEl.innerHTML = allDevicesForSchedule.map((d) => `
    <label class="checklist-item">
      <input type="checkbox" name="sched_device" value="${d.id}" ${selDeviceIds.has(d.id) ? "checked" : ""}>
      <span>${d.name}</span>
    </label>
  `).join("") || `<p class="empty-hint">Brak urz─ůdze┼ä.</p>`;

  scenesEl.innerHTML = allScenesForSchedule.map((s) => `
    <label class="checklist-item">
      <input type="checkbox" name="sched_scene" value="${s.id}" ${selSceneIds.has(s.id) ? "checked" : ""}>
      <span>${s.name}</span>
    </label>
  `).join("") || `<p class="empty-hint">Brak scen.</p>`;

  openModal(elements.modalScheduleEditor);
}

async function saveScheduleFromForm() {
  const scheduleId = document.getElementById("schedule-editor-id").value;
  const name = document.getElementById("schedule-editor-name").value.trim();
  const roomId = document.getElementById("schedule-editor-room").value;
  const weekDay = document.getElementById("schedule-editor-weekday").value.trim();
  const startTime = document.getElementById("schedule-editor-start").value;
  const stopTime = document.getElementById("schedule-editor-stop").value;
  const isEnabled = document.getElementById("schedule-editor-enabled").checked;
  const deviceIds = Array.from(document.querySelectorAll("#schedule-devices-list input:checked")).map((cb) => Number(cb.value));
  const sceneIds = Array.from(document.querySelectorAll("#schedule-scenes-list input:checked")).map((cb) => Number(cb.value));

  if (!name) {
    showNotice("Nazwa harmonogramu jest wymagana.", "error");
    return;
  }

  const body = {
    name,
    room_id: roomId ? Number(roomId) : null,
    week_day: weekDay || "1-7",
    start_time: startTime || "18:00",
    stop_time: stopTime || "23:00",
    is_enabled: isEnabled,
    device_ids: deviceIds,
    scene_ids: sceneIds,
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
    if (elements.navSchedulesCount) elements.navSchedulesCount.textContent = state.schedules.length;
  } catch (error) {
    showNotice(`B┼é─ůd zapisu harmonogramu: ${error.message}`, "error");
    console.error(error);
  }
}

async function confirmDeleteSchedule(scheduleId) {
  const sch = state.schedules.find((s) => s.id === scheduleId);
  if (!window.confirm(`Usun─ů─ç harmonogram ÔÇ×${sch?.name || scheduleId}"?`)) return;
  try {
    await api(`/schedules/${scheduleId}`, { method: "DELETE" });
    showNotice("Harmonogram usuni─Öty.", "success");
    state.schedules = state.schedules.filter((s) => s.id !== scheduleId);
    renderSchedules();
    if (elements.navSchedulesCount) elements.navSchedulesCount.textContent = state.schedules.length;
  } catch (error) {
    showNotice(`B┼é─ůd usuwania harmonogramu: ${error.message}`, "error");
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
    showNotice(`Nie uda┼éo si─Ö ustawi─ç jasno┼Ťci: ${error.message}`, "error");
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
  // Niemutowalna aktualizacja: podmieniamy tylko urz─ůdzenie o pasuj─ůcym id.
  state.rooms = state.rooms.map((room) => ({
    ...room,
    devices: room.devices.map((entry) => (entry.id === device.id ? device : entry)),
  }));
  renderRooms();
}

function prependLog(log) {
  // Dodanie logu na pocz─ůtek i ograniczenie listy do 12 wpis├│w.
  state.logs = [log, ...state.logs].slice(0, 12);
  renderLogs();
}

function formatDate(value) {
  return new Date(value).toLocaleString("pl-PL");
}

function formatState(device) {
  // Dla czujnika pokazujemy warto┼Ť─ç temperatury, dla reszty etykiet─Ö stanu.
  if (device.type === "temperature_sensor") {
    return `${device.last_state}┬░C`;
  }
  return device.last_state === "on" ? "W┼é─ůczone" : "Wy┼é─ůczone";
}

function labelForType(type) {
  // S┼éownik nazw technicznych -> etykiety przyjazne u┼╝ytkownikowi.
  const map = {
    light: "O┼Ťwietlenie",
    fan: "Wentylacja",
    heater: "CO",
    temperature_sensor: "Czujnik",
    stove: "Piec"
  };
  return map[type] || type;
}

function connectSocket() {
  const socketOrigin = new URL(config.API_BASE_URL).origin;
  // Zdarzenia czasu rzeczywistego od┼Ťwie┼╝aj─ů kafelki urz─ůdze┼ä, logi i statystyki mi─Ödzy pe┼énymi bootstrapami.
  const socket = window.io(socketOrigin, {
    transports: ["websocket", "polling"],
  });

  // Gdy backend wy┼Ťle zdarzenie, aktualizujemy tylko potrzebny fragment UI.
  socket.on("device:update", (device) => {
    // Nie podmieniaj kafelka podczas aktywnego przytrzymania monostabilnego,
    // bo re-render mo┼╝e wywo┼éa─ç pointercancel i przedwcze┼Ťnie zwolni─ç przycisk.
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
    console.error("Nie uda┼éo si─Ö od┼Ťwie┼╝y─ç stan├│w urz─ůdze┼ä", error);
  });
}, DEVICE_STATE_POLL_INTERVAL_MS);
setInterval(() => {
  if (!document.hidden && !hasActiveControlInteraction() && !deviceStatePollInFlight) {
    bootstrapDashboard();
  }
}, FULL_DASHBOARD_REFRESH_INTERVAL_MS);
