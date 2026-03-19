from __future__ import annotations

import time
from typing import Any

import requests

from . import comm_logger as _cl


MODEL_STATE_PATHS = {
    "switchBox": ["/state", "/api/switchBox/state", "/api/switch/state"],
    "switchBoxD": ["/state", "/api/switchBox/state", "/api/switch/state"],
    "tempSensor": ["/state", "/api/tempSensor/state", "/api/tempsensor/state"],
}


class BleBoxClient:
    def __init__(self, timeout: float = 2.5) -> None:
        self.timeout = timeout
        self.session = requests.Session()

    def read_state(self, device) -> str:
        for path in MODEL_STATE_PATHS.get(device.controller_model, ["/state"]):
            url = self._build_url(device, path)
            try:
                response = self.session.get(url, timeout=self.timeout)
                response.raise_for_status()
                payload = response.json()
                parsed = self._extract_state(payload, device)
                if parsed is not None:
                    _cl.log_read_ok("blebox", device, parsed)
                    return parsed
            except requests.RequestException:
                continue
            except ValueError:
                continue
        _cl.log_read_err("blebox", device, "Nie udało się odczytać stanu (wszystkie URL kandydaci zawiodły)")
        raise RuntimeError(f"Nie udało się odczytać stanu urządzenia {device.name}")

    def write_state(self, device, target_state: str) -> str:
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
                # Polecenie przyjęte (HTTP 2xx) – to właściwy format URL dla tego urządzenia.
                # Nie próbuj kolejnych kandydatów, żeby nie wysłać sprzecznego polecenia
                # (np. /s/0 na switchBoxD może być interpretowane jako toggle przekaźnika 0).
                if self._confirm_switch_state(device, target_state):
                    _cl.log_write_ok("blebox", device, target_state, target_state)
                    return target_state
                break  # polecenie wysłane, ale stan nie potwierdził się – nie ryzykuj kolejnym URL
            except requests.RequestException as exc:
                last_error = exc
                continue

        reason = f" ({last_error})" if last_error else ""
        error_msg = f"Nie udało się ustawić stanu urządzenia {device.name}{reason}"
        _cl.log_write_err("blebox", device, target_state, error_msg)
        raise RuntimeError(error_msg)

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
        # 10 prób × 0.25 s = 2.5 s – wystarczające okno dla wolniejszego sprzętu
        for _ in range(10):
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
