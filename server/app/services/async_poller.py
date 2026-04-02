"""Równoległy odczyt stanów wszystkich urządzeń — wszystkie protokoły naraz.

Strategia per protokół:
 • BleBox (HTTP/REST) — aiohttp, prawdziwe async I/O, brak blokowania wątku.
 • Yeelight (TCP), Modbus TCP, inne — asyncio.run_in_executor (pula wątków),
   transparentne dla dowolnego przyszłego protokołu.

WYKRYWANIE EVENTLET:
 Gdy eventlet.monkey_patch() jest aktywny, asyncio.run() wywołane z zielonego
 wątku (greenlet) zawiesza się — eventlet patchuje selektory I/O używane przez
 asyncio. Rozwiązanie: uruchom asyncio.run() w PRAWDZIWYM natywnym wątku OS
 przez eventlet.tpool.execute(), który działa poza greenletów.
"""
from __future__ import annotations

import asyncio
import logging
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable

try:
    import aiohttp
    _AIOHTTP_AVAILABLE = True
except ImportError:
    _AIOHTTP_AVAILABLE = False

# Wykryj czy eventlet jest aktywny (monkey-patch) — sprawdzamy raz przy imporcie.
try:
    import eventlet.patcher as _ep
    _EVENTLET_PATCHED = _ep.is_monkey_patched('socket')
except ImportError:
    _EVENTLET_PATCHED = False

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

async def _fetch_blebox(
    session: "aiohttp.ClientSession",
    device: Any,
    timeout: "aiohttp.ClientTimeout",
) -> str:
    """aiohttp fetch dla jednego urządzenia BleBox. Próbuje kolejnych URL kandydatów."""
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


async def _run_all(
    http_devices: list[Any],
    sync_pairs: list[tuple[Any, Callable]],
    blebox_timeout: float,
) -> dict[int, Any]:
    """Uruchamia wszystkie zadania równolegle — aiohttp + executor.

    http_devices  — BleBox: równoległe zapytania aiohttp
    sync_pairs    — (device, read_fn): synchroniczne klienty (Yeelight, Modbus, inne)
                    wywoływane równolegle w puli wątków
    """
    loop = asyncio.get_running_loop()
    coros: list = []
    ordered_devices: list = []

    # 1. Zadania BleBox przez aiohttp
    session = None
    if http_devices and _AIOHTTP_AVAILABLE:
        client_timeout = aiohttp.ClientTimeout(total=blebox_timeout)
        connector = aiohttp.TCPConnector(limit=100, limit_per_host=4)
        session = aiohttp.ClientSession(connector=connector)
        for d in http_devices:
            coros.append(_fetch_blebox(session, d, client_timeout))
            ordered_devices.append(d)
    elif http_devices:
        log.warning("[AsyncPoller] aiohttp niedostępny — urządzenia BleBox pominięte w async fetch.")

    # 2. Zadania Yeelight / Modbus / inne — pula wątków.
    #    read_fn jest metodą pre-zbudowanego klienta (bez Flask context w wątku).
    executor = None
    if sync_pairs:
        executor = ThreadPoolExecutor(max_workers=min(32, len(sync_pairs)))
        for d, fn in sync_pairs:
            coros.append(loop.run_in_executor(executor, fn, d))
            ordered_devices.append(d)

    try:
        results = await asyncio.gather(*coros, return_exceptions=True)
    finally:
        if session:
            await session.close()
        if executor:
            executor.shutdown(wait=False)

    return {d.id: r for d, r in zip(ordered_devices, results)}


# ---------------------------------------------------------------------------
# Publiczne API — synchroniczny wrapper
# ---------------------------------------------------------------------------

def fetch_all_states(
    http_devices: list[Any],
    sync_pairs: list[tuple[Any, Callable]],
    blebox_timeout: float = 2.5,
) -> dict[int, Any]:
    """Równoległe pobieranie stanów wszystkich urządzeń.

    Bezpieczne nawet gdy eventlet.monkey_patch() jest aktywny — w tym przypadku
    asyncio.run() jest wywoływane w prawdziwym wątku OS przez eventlet.tpool,
    a nie wewnątrz greenletów gdzie zawieszałoby się na patchowanych selektorach.

    http_devices  — urządzenia BleBox/HTTP (obsługiwane przez aiohttp)
    sync_pairs    — lista (device, read_fn) dla Yeelight, Modbus i każdego
                    przyszłego protokołu (obsługiwane przez executor wątków)

    Zwraca dict device.id → wynik lub Exception.
    Zwraca pusty dict przy błędzie krytycznym lub braku urządzeń.
    """
    if not http_devices and not sync_pairs:
        return {}
    try:
        coro = _run_all(http_devices, sync_pairs, blebox_timeout)
        if _EVENTLET_PATCHED:
            # asyncio.run() wewnątrz greenletów eventeltu zawiesza się.
            # eventlet.tpool uruchamia wywołanie w NATYWNYM wątku OS.
            import eventlet.tpool
            return eventlet.tpool.execute(asyncio.run, coro)
        return asyncio.run(coro)
    except Exception as exc:
        log.warning("[AsyncPoller] Błąd asyncio.run: %s — fallback na polling sekwencyjny.", exc)
        return {}
