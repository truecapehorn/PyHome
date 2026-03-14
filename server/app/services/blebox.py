from __future__ import annotations

import importlib
import json
import socket
import time
from typing import Any

import requests

try:
    _yeelight_module = importlib.import_module("yeelight")
    Bulb = getattr(_yeelight_module, "Bulb", None)
except Exception:  # pragma: no cover - optional dependency fallback
    Bulb = None


MODEL_STATE_PATHS = {
    "switchBox": ["/state", "/api/switchBox/state", "/api/switch/state"],
    "switchBoxD": ["/state", "/api/switchBox/state", "/api/switch/state"],
    "tempSensor": ["/state", "/api/tempSensor/state", "/api/tempsensor/state"],
}

YEELIGHT_MODELS = {
    "Yeelight LED Bulb 1S",
}


class BleBoxClient:
    def __init__(self, timeout: float = 2.5) -> None:
        self.timeout = timeout
        self.session = requests.Session()

    def read_state(self, device) -> str:
        if device.controller_model in YEELIGHT_MODELS:
            return self._read_yeelight_state(device)

        for path in MODEL_STATE_PATHS.get(device.controller_model, ["/state"]):
            url = self._build_url(device, path)
            try:
                response = self.session.get(url, timeout=self.timeout)
                response.raise_for_status()
                payload = response.json()
                parsed = self._extract_state(payload, device)
                if parsed is not None:
                    return parsed
            except requests.RequestException:
                continue
            except ValueError:
                continue
        raise RuntimeError(f"Nie udało się odczytać stanu urządzenia {device.name}")

    def write_state(self, device, target_state: str) -> str:
        if device.controller_model in YEELIGHT_MODELS:
            return self._write_yeelight_state(device, target_state)

        numeric_state = 1 if target_state == "on" else 0
        candidates = [
            f"/s/{device.address_index}/{numeric_state}",
            f"/s/{numeric_state}",
            f"/api/{device.controller_model}/set?channel={device.address_index}&state={numeric_state}",
        ]
        last_error = None
        for path in candidates:
            url = self._build_url(device, path)
            try:
                response = self.session.get(url, timeout=self.timeout)
                response.raise_for_status()
                if self._confirm_switch_state(device, target_state):
                    return target_state
            except requests.RequestException as exc:
                last_error = exc
                continue

        reason = f" ({last_error})" if last_error else ""
        raise RuntimeError(f"Nie udało się ustawić stanu urządzenia {device.name}{reason}")

    def _build_url(self, device, path: str) -> str:
        return f"http://{device.ip_address}:{device.port}{path}"

    def _extract_state(self, payload: Any, device) -> str | None:
        if getattr(device, "type", None) == "temperature_sensor":
            return self._extract_temperature(payload)

        if isinstance(payload, dict):
            relays = payload.get("relays")
            if isinstance(relays, list) and device.address_index < len(relays):
                relay = relays[device.address_index]
                if isinstance(relay, dict) and "state" in relay:
                    return self._normalize_value(relay["state"])

            for key in ["state", "value", "temperature", "temp", "currentState"]:
                if key in payload:
                    return self._normalize_value(payload[key])

            for value in payload.values():
                parsed = self._extract_state(value, device)
                if parsed is not None:
                    return parsed

        if isinstance(payload, list):
            if device.address_index < len(payload):
                return self._normalize_value(payload[device.address_index])
            for item in payload:
                parsed = self._extract_state(item, device)
                if parsed is not None:
                    return parsed

        return None

    def _extract_temperature(self, payload: Any) -> str | None:
        if isinstance(payload, dict):
            temp_sensor = payload.get("tempSensor")
            if isinstance(temp_sensor, dict):
                sensors = temp_sensor.get("sensors")
                if isinstance(sensors, list) and sensors:
                    first = sensors[0]
                    if isinstance(first, dict) and "value" in first:
                        return self._format_temperature(first["value"])

            if "temperature" in payload:
                return self._format_temperature(payload["temperature"])
            if "temp" in payload:
                return self._format_temperature(payload["temp"])
            if "value" in payload and payload.get("type") == "temperature":
                return self._format_temperature(payload["value"])

            for value in payload.values():
                parsed = self._extract_temperature(value)
                if parsed is not None:
                    return parsed

        if isinstance(payload, list):
            for item in payload:
                parsed = self._extract_temperature(item)
                if parsed is not None:
                    return parsed
        return None

    def _format_temperature(self, raw_value: Any) -> str:
        try:
            value = float(raw_value)
        except (TypeError, ValueError):
            return str(raw_value)

        if abs(value) >= 1000:
            value = value / 100.0
        elif abs(value) >= 200:
            value = value / 10.0

        return f"{value:.1f}"

    def _confirm_switch_state(self, device, expected_state: str) -> bool:
        state_url = self._build_url(device, "/state")
        for _ in range(3):
            try:
                response = self.session.get(state_url, timeout=self.timeout)
                response.raise_for_status()
                payload = response.json()
                parsed = self._extract_state(payload, device)
                if parsed == expected_state:
                    return True
            except requests.RequestException:
                pass
            time.sleep(0.25)
        return False

    def _normalize_value(self, value: Any) -> str:
        if isinstance(value, bool):
            return "on" if value else "off"
        if isinstance(value, (int, float)):
            if value in (0, 1):
                return "on" if value == 1 else "off"
            return f"{value}"
        return str(value)

    def _write_yeelight_state(self, device, target_state: str) -> str:
        normalized = str(target_state).strip().lower()
        if normalized.startswith("brightness:"):
            try:
                brightness_value = int(normalized.split(":", 1)[1])
            except ValueError as exc:
                raise RuntimeError(f"Nieobsługiwana wartość jasności dla Yeelight: {target_state}") from exc

            brightness = max(1, min(100, brightness_value))
            if self._write_yeelight_with_library(device, brightness=brightness):
                return "on"

            self._send_yeelight_command(device, "set_power", ["on", "smooth", 300])
            self._send_yeelight_command(device, "set_bright", [brightness, "smooth", 300])
            return "on"

        if normalized in {"on", "off"}:
            if self._write_yeelight_with_library(device, power=normalized):
                return normalized
            self._send_yeelight_command(device, "set_power", [normalized, "smooth", 300])
            return normalized

        try:
            brightness = int(normalized)
        except ValueError as exc:
            raise RuntimeError(f"Nieobsługiwana wartość stanu dla Yeelight: {target_state}") from exc

        brightness = max(1, min(100, brightness))
        if self._write_yeelight_with_library(device, brightness=brightness):
            return "on"
        self._send_yeelight_command(device, "set_power", ["on", "smooth", 300])
        self._send_yeelight_command(device, "set_bright", [brightness, "smooth", 300])
        return "on"

    def _read_yeelight_state(self, device) -> str:
        if Bulb is not None:
            try:
                bulb = self._create_yeelight_bulb(device)
                power = str(bulb.get_properties(["power"]).get("power", "")).strip().lower()
                if power in {"on", "off"}:
                    return power
            except Exception:
                pass

        response = self._send_yeelight_command(device, "get_prop", ["power", "bright"])
        result = response.get("result")
        if isinstance(result, list) and result:
            power = str(result[0]).strip().lower()
            if power in {"on", "off"}:
                return power
        raise RuntimeError(f"Nie udało się odczytać stanu Yeelight: {device.name}")

    def _write_yeelight_with_library(self, device, *, power: str | None = None, brightness: int | None = None) -> bool:
        if Bulb is None:
            return False

        try:
            bulb = self._create_yeelight_bulb(device)
            if power in {"on", "off"}:
                if power == "on":
                    bulb.turn_on(duration=300)
                else:
                    bulb.turn_off(duration=300)

            if brightness is not None:
                bulb.turn_on(duration=300)
                bulb.set_brightness(brightness, duration=300)
            return True
        except Exception:
            return False

    def _create_yeelight_bulb(self, device):
        if Bulb is None:
            raise RuntimeError("Biblioteka yeelight nie jest dostępna")
        port = int(getattr(device, "port", 55443) or 55443)
        return Bulb(device.ip_address, port=port, effect="smooth", duration=300, auto_on=True)

    def _send_yeelight_command(self, device, method: str, params: list[Any]) -> dict[str, Any]:
        command = {"id": 1, "method": method, "params": params}
        encoded = (json.dumps(command, separators=(",", ":")) + "\r\n").encode("utf-8")
        port = int(getattr(device, "port", 55443) or 55443)

        with socket.create_connection((device.ip_address, port), timeout=self.timeout) as sock:
            sock.settimeout(self.timeout)
            sock.sendall(encoded)
            chunks: list[bytes] = []
            while True:
                data = sock.recv(4096)
                if not data:
                    break
                chunks.append(data)
                if b"\n" in data:
                    break

        raw_response = b"".join(chunks).decode("utf-8", errors="ignore").strip()
        if not raw_response:
            raise RuntimeError(f"Brak odpowiedzi z Yeelight: {device.name}")

        first_line = raw_response.splitlines()[0].strip()
        try:
            payload = json.loads(first_line)
        except json.JSONDecodeError as exc:
            raise RuntimeError(f"Nieprawidłowa odpowiedź z Yeelight: {first_line}") from exc

        if "error" in payload:
            raise RuntimeError(f"Yeelight zwrócił błąd: {payload['error']}")
        return payload
