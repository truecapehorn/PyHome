// Automatyczne wykrywanie platformy i ustawianie API_BASE_URL
let apiUrl = "http://127.0.0.1:5000/api";
const isRaspberryPi = navigator.userAgent.includes("arm") || navigator.userAgent.includes("Raspberry") || window.location.hostname === "192.168.1.101";
if (isRaspberryPi) {
  apiUrl = "http://192.168.1.101:5000/api";
}
window.PYHOME_CONFIG = {
  API_BASE_URL: apiUrl,
  API_KEY: "pyhome-local-key",
};
