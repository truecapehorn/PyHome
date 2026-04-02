"""Równoległy asynchroniczny odczyt stanów urządzeń BleBox (HTTP/REST).

Używa aiohttp do wykonania wszystkich żądań HTTP jednocześnie (asyncio.gather),
zamiast sekwencyjnej pętli requests.get(). Wywoływany z kodu synchronicznego
przez asyncio.run(), który tworzy nową pętlę zdarzeń w bieżącym wątku.

Obsługiwane: urządzenia BleBox z protokołem HTTP (REST).
Pomijane:    Yeelight (TCP), Modbus TCP (obsługiwane poza tym modułem).
"""
from __future__ import annotations

import asyncio
import logging
from typing import Any

try:
    import aiohttp
    _AIOHTTP_AVAILABLE = True
except ImportError:
    _AIOHTTP_AVAILABLE = False

log = logging.getLogger(__name__)

# Ścieżki URL kandydaci per model — identyczne jak w BleBoxClient
_MODEL_STATE_PATHS: dict[str, list[str]] = {
    "switchBox":  ["/state", "/api/switchBox/state", "/api/switch/state"],
    "switchBoxD": ["/state", "/api/switchBox/state", "/api/switch/state"],
    "tempSensor": ["/state", "/api/tempSensor/state", "/api/tempsensor/state"],
}


# ---------------------------------------------------------------------------
# Funkcje parsujące (odpowiadają metodom BleBoxClient)
# ---------------------------------------------------------------------------

def _normalize_value(value: Any) -> str:
    if isinstance(value, bool):
        return "on" if value else "off"
    if isinstance(value, (int, float)):
        if value in (0, 1):
            return "on" if value == 1 else "off"
        return f"{value}"
    return str(value)


def _format_temperature(raw_value: Any) -> str:
    try:
        value = float(raw_value)
    except (TypeError, ValueError):
        return str(raw_value)
    if abs(value) >= 1000:
        value = value / 100.0
    elif abs(value) >= 200:
        value = value / 10.0
    return f"{value:.1f}"


def _extract_temperature(payload: Any) -> str | None:
    if isinstance(payload, dict):
        temp_sensor = payload.get("tempSensor")
        if isinstance(temp_sensor, dict):
            sensors = temp_sensor.get("sensors")
            if isinstance(sensors, list) and sensors:
                first = sensors[0]
                if isinstance(first, dict) and "value" in first:
                    return _format_temperature(first["value"])
        if "temperature" in payload:
            return _format_temperature(payload["temperature"])
        if "temp" in payload:
            return _format_temperature(payload["temp"])
        if "value" in payload and payload.get("type") == "temperature":
            return _format_temperature(payload["value"])
        for value in payload.values():
            parsed = _extract_temperature(value)
            if parsed is not None:
                return parsed
    if isinstance(payload, list):
        for item in payload:
            parsed = _extract_temperature(item)
            if parsed is not None:
                return parsed
    return None


def _extract_state(payload: Any, device: Any) -> str | None:
    if getattr(device, "type", None) == "temperature_sensor":
        return _extract_temperature(payload)

    if isinstance(payload, dict):
        relays = payload.get("relays")
        if isinstance(relays, list) and device.address_index < len(relays):
            relay = relays[device.address_index]
            if isinstance(relay, dict) and "state" in relay:
                return _normalize_value(relay["state"])

        for key in ["state", "value", "temperature", "temp", "currentState"]:
            if key in payload:
                return _normalize_value(payload[key])

        for value in payload.values():
            parsed = _extract_state(value, device)
            if parsed is not None:
                return parsed

    if isinstance(payload, list):
        if device.address_index < len(payload):
            return _normalize_value(payload[device.address_index])
        for item in payload:
            parsed = _extract_state(item, device)
            if parsed is not None:
                return parsed

    return None


# ---------------------------------------------------------------------------
# Async core
# ---------------------------------------------------------------------------

async def _fetch_one(
    session: "aiohttp.ClientSession",
    device: Any,
    timeout: "aiohttp.ClientTimeout",
) -> str:
    """Asynchronicznie pobiera stan jednego urządzenia BleBox.

    Próbuje kolejnych ścieżek URL (jak BleBoxClient.read_state).
    Rzuca RuntimeError gdy wszystkie kandydaci zawiodą.
    """
    paths = _MODEL_STATE_PATHS.get(device.controller_model, ["/state"])
    for path in paths:
        url = f"http://{device.ip_address}:{device.port}{path}"
        try:
            async with session.get(url, timeout=timeout) as resp:
                resp.raise_for_status()
                payload = await resp.json(content_type=None)
                parsed = _extract_state(payload, device)
                if parsed is not None:
                    return parsed
        except Exception:
            continue
    raise RuntimeError(f"Nie udało się odczytać stanu urządzenia {device.name}")


async def _fetch_all(
    devices: list[Any],
    timeout_seconds: float,
) -> dict[int, str | Exception]:
    """Pobiera stany wszystkich urządzeń jednocześnie (asyncio.gather).

    Zwraca słownik device.id → wynik (str) lub wyjątek.
    """
    client_timeout = aiohttp.ClientTimeout(total=timeout_seconds)
    connector = aiohttp.TCPConnector(limit=100, limit_per_host=4)
    async with aiohttp.ClientSession(connector=connector) as session:
        tasks = [
            asyncio.create_task(_fetch_one(session, d, client_timeout))
            for d in devices
        ]
        raw = await asyncio.gather(*tasks, return_exceptions=True)

    return {d.id: result for d, result in zip(devices, raw)}


# ---------------------------------------------------------------------------
# Publiczne API — synchroniczny wrapper
# ---------------------------------------------------------------------------

def fetch_blebox_states(
    devices: list[Any],
    timeout: float = 2.5,
) -> dict[int, str | Exception]:
    """Równoległe pobieranie stanów urządzeń BleBox. Wywołuje asyncio.run().

    Bezpieczne do użycia z wątku synchronicznego (Flask/threading).
    Zwraca pusty słownik jeśli aiohttp nie jest zainstalowany lub lista urządzeń jest pusta.
    """
    if not _AIOHTTP_AVAILABLE:
        log.warning(
            "[AsyncPoller] aiohttp nie jest zainstalowany — polling sekwencyjny (fallback)."
        )
        return {}
    if not devices:
        return {}

    try:
        return asyncio.run(_fetch_all(devices, timeout))
    except Exception as exc:
        log.warning("[AsyncPoller] Błąd async fetch: %s — fallback na polling sekwencyjny.", exc)
        return {}
