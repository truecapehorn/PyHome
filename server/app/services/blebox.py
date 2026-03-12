from __future__ import annotations

from typing import Any

import requests


MODEL_STATE_PATHS = {
    "switchBox": ["/api/switchBox/state", "/api/switch/state", "/state"],
    "switchBoxD": ["/api/switchBox/state", "/api/switch/state", "/state"],
    "tempSensor": ["/api/tempSensor/state", "/api/tempsensor/state", "/state"],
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
                    return parsed
            except requests.RequestException:
                continue
            except ValueError:
                continue
        raise RuntimeError(f"Nie udało się odczytać stanu urządzenia {device.name}")

    def write_state(self, device, target_state: str) -> str:
        numeric_state = 1 if target_state == "on" else 0
        candidates = [
            f"/s/{device.address_index}/{numeric_state}",
            f"/s/{numeric_state}",
            f"/api/{device.controller_model}/set?channel={device.address_index}&state={numeric_state}",
        ]
        for path in candidates:
            url = self._build_url(device, path)
            try:
                response = self.session.get(url, timeout=self.timeout)
                response.raise_for_status()
                return target_state
            except requests.RequestException:
                continue
        raise RuntimeError(f"Nie udało się ustawić stanu urządzenia {device.name}")

    def _build_url(self, device, path: str) -> str:
        return f"http://{device.ip_address}:{device.port}{path}"

    def _extract_state(self, payload: Any, device) -> str | None:
        if isinstance(payload, dict):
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

    def _normalize_value(self, value: Any) -> str:
        if isinstance(value, bool):
            return "on" if value else "off"
        if isinstance(value, (int, float)):
            if value in (0, 1):
                return "on" if value == 1 else "off"
            return f"{value}"
        return str(value)
