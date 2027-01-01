const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");
const { Window } = require("happy-dom");

const root = path.resolve(__dirname, "../..");
const clients = [
  {
    name: "web",
    html: path.join(root, "client/index.html"),
    app: path.join(root, "client/src/app.js"),
    config: path.join(root, "client/src/config.js"),
    settings: false,
  },
  {
    name: "mobile",
    html: path.join(root, "MobileApp/www/index.html"),
    app: path.join(root, "MobileApp/www/src/app.js"),
    config: path.join(root, "MobileApp/www/src/config.js"),
    settings: true,
  },
];

function createWindow(client, { config, storage = {}, fetchImpl } = {}) {
  const window = new Window({ url: "http://localhost:5001" });
  const html = fs.readFileSync(client.html, "utf8")
    .replace(/<script\b[^>]*>[\s\S]*?<\/script>/gi, "")
    .replace(/<link\b[^>]*>/gi, "");
  window.document.write(html);
  for (const [key, value] of Object.entries(storage)) {
    window.localStorage.setItem(key, value);
  }
  window.PYHOME_CONFIG = config || {
    API_BASE_URL: "http://server.test/api",
    API_KEY: "local-key",
    ...(client.settings ? { _standalone: true } : {}),
  };

  const requests = [];
  const context = vm.createContext({
    window,
    document: window.document,
    localStorage: window.localStorage,
    fetch: async (url, options) => {
      requests.push({ url, options });
      if (fetchImpl) return fetchImpl(url, options);
      return { ok: true, status: 200, json: async () => ({}) };
    },
    setTimeout,
    clearTimeout,
    setInterval: () => 1,
    clearInterval,
    AbortController,
    URL,
    console: { log() {}, warn() {}, error() {} },
  });

  vm.runInContext(fs.readFileSync(client.app, "utf8"), context, {
    filename: client.app,
  });
  return { window, context, requests };
}

for (const client of clients) {
  test(`${client.name}: login stores session and reveals the dashboard`, async () => {
    const session = {
      username: "operator",
      role: "user",
      api_key: "session-api-key",
      permissions: { can_edit_scenes: true },
    };
    const { window, context, requests } = createWindow(client, {
      fetchImpl: async (url) => ({
        ok: true,
        status: 200,
        json: async () => url.endsWith("/api/auth/login") ? session : { version: "test" },
      }),
    });
    context.bootstrapDashboard = () => {};
    context.initSocketIO = () => {};
    context.startDeviceStatePoll = () => {};
    window.document.getElementById("login-username").value = "operator";
    window.document.getElementById("login-password").value = "secret";

    window.document.getElementById("login-form").dispatchEvent(
      new window.Event("submit", { bubbles: true, cancelable: true }),
    );
    await new Promise((resolve) => setTimeout(resolve, 0));

    assert.equal(window.localStorage.getItem("pyhome_session"), JSON.stringify(session));
    assert.equal(window.PYHOME_CONFIG.API_KEY, "session-api-key");
    assert.equal(window.document.getElementById("login-overlay").hidden, true);
    assert.equal(window.document.getElementById("main-app").hidden, false);
    assert.equal(window.document.getElementById("add-scene-button").hidden, false);
    assert.ok(requests.some((request) => request.url === "http://server.test/api/auth/login"));
  });

  test(`${client.name}: failed login keeps the login form visible`, async () => {
    const { window } = createWindow(client, {
      fetchImpl: async () => ({
        ok: false,
        status: 401,
        json: async () => ({ error: "Nieprawidłowe dane." }),
      }),
    });
    window.document.getElementById("login-username").value = "operator";
    window.document.getElementById("login-password").value = "wrong";

    window.document.getElementById("login-form").dispatchEvent(
      new window.Event("submit", { bubbles: true, cancelable: true }),
    );
    await new Promise((resolve) => setTimeout(resolve, 0));

    assert.equal(window.document.getElementById("login-overlay").hidden, false);
    assert.equal(window.document.getElementById("main-app").hidden, true);
    assert.equal(window.document.getElementById("login-error").textContent, "Nieprawidłowe dane.");
  });

  test(`${client.name}: API requests include the configured API key`, async () => {
    const { context, requests } = createWindow(client);

    await context.api("/devices");

    const request = requests.find((entry) => entry.url.endsWith("/api/devices"));
    assert.equal(request.options.headers["X-API-Key"], "local-key");
    assert.equal(request.options.headers["Content-Type"], "application/json");
  });
}

test("web config uses a saved server URL or derives one from the current host", () => {
  const client = clients[0];
  const window = new Window({ url: "http://house.example:5001" });
  const context = vm.createContext({ window, localStorage: window.localStorage });

  vm.runInContext(fs.readFileSync(client.config, "utf8"), context);
  assert.equal(window.PYHOME_CONFIG.API_BASE_URL, "http://house.example:5000/api");

  window.localStorage.setItem("pyhome_server_url", "https://pyhome.example/");
  window.localStorage.setItem("pyhome_api_key", "saved-key");
  const savedContext = vm.createContext({ window, localStorage: window.localStorage });
  vm.runInContext(fs.readFileSync(client.config, "utf8"), savedContext);
  assert.equal(window.PYHOME_CONFIG.API_BASE_URL, "https://pyhome.example/api");
  assert.equal(window.PYHOME_CONFIG.API_KEY, "saved-key");
});

test("mobile config opens setup when no server has been configured", () => {
  const client = clients[1];
  const { window } = createWindow(client, {
    config: { API_BASE_URL: null, API_KEY: "", _standalone: true },
  });

  assert.equal(window.document.getElementById("login-overlay").hidden, true);
  assert.equal(window.document.getElementById("modal-api-key").hidden, false);
  assert.equal(window.document.getElementById("btn-cancel-settings").hidden, true);
});

test("mobile config restores a saved server URL and API key", () => {
  const client = clients[1];
  const window = new Window();
  window.localStorage.setItem("pyhome_server_url", "http://house.local:5000/");
  window.localStorage.setItem("pyhome_api_key", "saved-key");
  const context = vm.createContext({ window, localStorage: window.localStorage });

  vm.runInContext(fs.readFileSync(client.config, "utf8"), context);

  assert.equal(window.PYHOME_CONFIG.API_BASE_URL, "http://house.local:5000/api");
  assert.equal(window.PYHOME_CONFIG.API_KEY, "saved-key");
  assert.equal(window.PYHOME_CONFIG._standalone, true);
});
