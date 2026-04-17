"""Serwis pogodowy – pobiera aktualną pogodę i 5-dniową prognozę.

Używa:
  • Nominatim (OpenStreetMap) do geokodowania adresu domu (bez klucza API).
  • Open-Meteo API do pobierania danych pogodowych (darmowe, bez klucza API).

Dane są cachowane w pamięci przez _CACHE_TTL sekund.
Serwer odpytuje API co określony czas i pushuje aktualizacje przez Socket.IO.
"""
from __future__ import annotations

import logging
import threading
import time
from datetime import datetime
from typing import Any

import requests

log = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Konfiguracja
# ---------------------------------------------------------------------------
_NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
_OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"
_USER_AGENT = "PyHome/1.0 (smart-home-controller; local-use)"
_TIMEOUT = 10.0
_CACHE_TTL = 30 * 60  # 30 minut

# ---------------------------------------------------------------------------
# Stan wewnętrzny (cache)
# ---------------------------------------------------------------------------
_cache_lock = threading.Lock()
# Cache per-adres: adres → dane pogodowe
_weather_cache: dict[str, dict[str, Any]] = {}
_geo_cache: dict[str, tuple[float, float]] = {}  # adres → (lat, lon)
# Znaczniki czasu ostatniego pobrania per-adres
_last_fetch_ts: dict[str, float] = {}

# ---------------------------------------------------------------------------
# Kody pogody WMO (Weather interpretation codes)
# ---------------------------------------------------------------------------
_WMO: dict[int, tuple[str, str]] = {
    0:  ("Bezchmurnie", "☀️"),
    1:  ("Głównie pogodnie", "🌤️"),
    2:  ("Częściowe zachmurzenie", "⛅"),
    3:  ("Zachmurzenie", "☁️"),
    45: ("Mgła", "🌫️"),
    48: ("Mgła szronowa", "🌫️"),
    51: ("Mżawka słaba", "🌦️"),
    53: ("Mżawka umiarkowana", "🌦️"),
    55: ("Mżawka gęsta", "🌦️"),
    61: ("Deszcz słaby", "🌧️"),
    63: ("Deszcz umiarkowany", "🌧️"),
    65: ("Deszcz silny", "🌧️"),
    71: ("Śnieg słaby", "🌨️"),
    73: ("Śnieg umiarkowany", "🌨️"),
    75: ("Śnieg silny", "🌨️"),
    77: ("Ziarenka śnieżne", "🌨️"),
    80: ("Przelotny deszcz", "🌦️"),
    81: ("Przelotny deszcz umiarkowany", "🌦️"),
    82: ("Gwałtowny deszcz", "🌧️"),
    85: ("Śnieżyca słaba", "🌨️"),
    86: ("Śnieżyca silna", "🌨️"),
    95: ("Burza", "⛈️"),
    96: ("Burza z gradem", "⛈️"),
    99: ("Burza z silnym gradem", "⛈️"),
}


def _wmo_desc(code: int) -> str:
    return _WMO.get(code, ("Nieznane", "❓"))[0]


def _wmo_icon(code: int) -> str:
    return _WMO.get(code, ("Nieznane", "❓"))[1]


# ---------------------------------------------------------------------------
# Geokodowanie adresu
# ---------------------------------------------------------------------------
def _geocode(address: str) -> tuple[float, float] | None:
    """Zwraca (lat, lon) dla podanego adresu. Wynik jest cachowany."""
    with _cache_lock:
        if address in _geo_cache:
            return _geo_cache[address]
    try:
        resp = requests.get(
            _NOMINATIM_URL,
            params={"q": address, "format": "json", "limit": 1},
            headers={"User-Agent": _USER_AGENT},
            timeout=_TIMEOUT,
        )
        resp.raise_for_status()
        data = resp.json()
        if not data:
            log.warning("[Weather] Geokodowanie – nie znaleziono adresu: %s", address)
            return None
        lat = float(data[0]["lat"])
        lon = float(data[0]["lon"])
        with _cache_lock:
            _geo_cache[address] = (lat, lon)
        log.info("[Weather] Geokodowanie: %s → %.4f, %.4f", address, lat, lon)
        return (lat, lon)
    except Exception as exc:
        log.warning("[Weather] Błąd geokodowania: %s", exc)
        return None


# ---------------------------------------------------------------------------
# Pobieranie danych Open-Meteo
# ---------------------------------------------------------------------------
def _fetch_open_meteo(lat: float, lon: float) -> dict | None:
    """Pobiera aktualną pogodę i prognozę na 6 dni z Open-Meteo."""
    try:
        resp = requests.get(
            _OPEN_METEO_URL,
            params={
                "latitude": lat,
                "longitude": lon,
                "current": (
                    "temperature_2m,apparent_temperature,relative_humidity_2m,"
                    "weather_code,wind_speed_10m,precipitation"
                ),
                "daily": (
                    "weather_code,temperature_2m_max,temperature_2m_min,"
                    "precipitation_sum,wind_speed_10m_max,sunrise,sunset"
                ),
                "forecast_days": 6,
                "timezone": "auto",
                "wind_speed_unit": "kmh",
            },
            headers={"User-Agent": _USER_AGENT},
            timeout=_TIMEOUT,
        )
        resp.raise_for_status()
        raw = resp.json()
    except Exception as exc:
        log.warning("[Weather] Błąd pobierania Open-Meteo: %s", exc)
        return None

    cur = raw.get("current", {})
    daily = raw.get("daily", {})
    dates: list[str] = daily.get("time", [])

    def _safe(key, i, round_to=1):
        arr = daily.get(key) or []
        return round(arr[i], round_to) if i < len(arr) and arr[i] is not None else None

    def _parse_sun_time(raw: str | None) -> str | None:
        """Wyciąga HH:MM z formatu 'YYYY-MM-DDTHH:MM' zwracanego przez Open-Meteo."""
        try:
            return raw[11:16] if raw else None
        except (IndexError, TypeError):
            return None

    # Budowa prognozy: indeks 0 = dzisiaj, 1-5 = kolejne 5 dni
    all_days = []
    for i in range(min(6, len(dates))):
        code = (daily.get("weather_code") or [])[i] if daily.get("weather_code") else 0
        all_days.append({
            "date": dates[i],
            "description": _wmo_desc(code),
            "icon": _wmo_icon(code),
            "temp_max": _safe("temperature_2m_max", i),
            "temp_min": _safe("temperature_2m_min", i),
            "precipitation": _safe("precipitation_sum", i) or 0.0,
            "wind_max": _safe("wind_speed_10m_max", i),
        })

    sun_rise = _parse_sun_time((daily.get("sunrise") or [None])[0])
    sun_set = _parse_sun_time((daily.get("sunset") or [None])[0])

    cur_code = cur.get("weather_code", 0)
    return {
        "current": {
            "temperature": round(cur.get("temperature_2m", 0), 1),
            "apparent": round(cur.get("apparent_temperature", 0), 1),
            "humidity": int(round(cur.get("relative_humidity_2m", 0))),
            "description": _wmo_desc(cur_code),
            "icon": _wmo_icon(cur_code),
            "wind_speed": round(cur.get("wind_speed_10m", 0), 1),
            "precipitation": round(cur.get("precipitation", 0), 1),
        },
        # today = all_days[0], forecast = następne 5 dni
        "today": all_days[0] if all_days else None,
        "forecast": all_days[1:6],
        "sun_rise": sun_rise,   # HH:MM wschodu słońca dzisiaj (czas lokalny)
        "sun_set": sun_set,     # HH:MM zachodu słońca dzisiaj (czas lokalny)
        "updated_at": datetime.utcnow().isoformat() + "Z",
    }


# ---------------------------------------------------------------------------
# Publiczne API
# ---------------------------------------------------------------------------
def get_weather(address: str) -> dict | None:
    """Zwraca pogodę z cache lub pobiera nową, jeśli cache jest nieaktualny.

    Cache jest per-adres – każdy dom ma niezależny cache pogodowy.
    """
    with _cache_lock:
        cached = dict(_weather_cache.get(address, {}))
        last_ts = _last_fetch_ts.get(address, 0.0)

    if cached and (time.time() - last_ts) < _CACHE_TTL:
        return cached

    coords = _geocode(address)
    if coords is None:
        return cached or None

    data = _fetch_open_meteo(coords[0], coords[1])
    if data is None:
        return cached or None

    with _cache_lock:
        _weather_cache[address] = data
        _last_fetch_ts[address] = time.time()

    log.info("[Weather] Zaktualizowano pogodę dla: %s", address)
    return data


def get_cached_weather(address: str | None = None) -> dict | None:
    """Zwraca ostatnio pobrane dane pogodowe bez wykonywania żądań HTTP.

    Jeśli podano adres – zwraca cache dla tego adresu.
    Bez adresu – zwraca pierwszy dostępny wpis (kompatybilność wsteczna).
    """
    with _cache_lock:
        if address:
            data = _weather_cache.get(address)
            return dict(data) if data else None
        # fallback – pierwszy dostępny wpis
        if _weather_cache:
            return dict(next(iter(_weather_cache.values())))
        return None


def get_sun_times_today(address: str | None = None) -> dict | None:
    """Zwraca dict z kluczami 'sunrise' i 'sunset' (format HH:MM) lub None.

    Dane są czerpane z cache pogodowego pobieranego przez Open-Meteo.
    Jeśli podano adres – używa cache dla tego adresu; bez adresu – pierwszy dostępny.
    """
    with _cache_lock:
        if address:
            entry = _weather_cache.get(address, {})
        else:
            entry = next(iter(_weather_cache.values()), {})
        sr = entry.get("sun_rise")
        ss = entry.get("sun_set")
    if sr and ss:
        return {"sunrise": sr, "sunset": ss}
    return None


def invalidate_cache(address: str | None = None) -> None:
    """Wymusza pobranie pogody przy następnym wywołaniu get_weather().

    Jeśli podano adres – czyści cache tylko dla tego adresu; inaczej czyści wszystkie.
    """
    with _cache_lock:
        if address:
            _last_fetch_ts.pop(address, None)
        else:
            _last_fetch_ts.clear()
