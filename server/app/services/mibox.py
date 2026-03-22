"""Serwis do sterowania odtwarzaczem Xiaomi MI Box S przez ADB over WiFi.

Wymagania:
    pip install adb-shell rsa

Urządzenie musi mieć włączone „Debugowanie USB" (Wi-Fi ADB) i zatwierdzić klucz
przy pierwszym połączeniu.  Klucz RSA jest generowany automatycznie w katalogu
instance/ serwera (lub ~/.android/adbkey jeśli instancja nie jest ustawiona).
"""
from __future__ import annotations

import logging
import os
from pathlib import Path

_log = logging.getLogger(__name__)

# Ścieżka do klucza ADB – ustawiana przez create_app() na podstawie INSTANCE_DIR.
_ADB_KEY_PATH: str | None = None

try:
    from adb_shell.adb_device import AdbDeviceTcp
    from adb_shell.auth.sign_pythonrsa import PythonRSASigner
    ADB_AVAILABLE = True
except ImportError:
    ADB_AVAILABLE = False
    _log.warning(
        "[MiBox] Biblioteka adb-shell nie jest zainstalowana. "
        "Zainstaluj: pip install adb-shell rsa"
    )

# Android keycodes
KEYCODE_POWER = 26
KEYCODE_WAKEUP = 224
KEYCODE_SLEEP = 223
KEYCODE_VOLUME_UP = 24
KEYCODE_VOLUME_DOWN = 25
KEYCODE_VOLUME_MUTE = 164

# Zakres głośności Android TV (0 = wyciszone, 15 = maksimum)
VOLUME_MIN = 0
VOLUME_MAX = 15


def _get_key_path() -> str:
    if _ADB_KEY_PATH:
        return _ADB_KEY_PATH
    return str(Path.home() / ".android" / "adbkey")


def _get_signer():
    """Zwraca sygnatariusza RSA (tworzy klucz jeśli nie istnieje)."""
    if not ADB_AVAILABLE:
        raise RuntimeError("adb-shell nie jest zainstalowany")
    key_path = _get_key_path()
    if not os.path.exists(key_path):
        _ensure_parent(key_path)
        from adb_shell.auth.keygen import keygen
        keygen(key_path)
        _log.info("[MiBox] Wygenerowano klucz ADB: %s", key_path)
    return PythonRSASigner.FromRSAKeyPath(key_path)


def _ensure_parent(path: str) -> None:
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)


def _connect(mibox):
    """Nawiązuje połączenie ADB TCP i zwraca urządzenie."""
    signer = _get_signer()
    device = AdbDeviceTcp(mibox.ip_address, mibox.port, default_transport_timeout_s=9.0)
    device.connect(rsa_keys=[signer], auth_timeout_s=10.0)
    return device


def send_keyevents(mibox, keycodes: list[int]) -> None:
    """Wysyła listę keyeventów w jednym połączeniu ADB.

    Wszystkie kody wysyłane są jako jedno polecenie `input keyevent K1 K2 …`,
    co jest znacznie szybsze niż oddzielne połączenia.
    """
    if not ADB_AVAILABLE:
        _log.warning("[MiBox] adb-shell nie zainstalowany – keyevents pominięte")
        return
    if not keycodes:
        return
    try:
        device = _connect(mibox)
        try:
            cmd = "input keyevent " + " ".join(str(k) for k in keycodes)
            device.shell(cmd)
        finally:
            device.close()
        _log.info("[MiBox] %s keyevents %s OK", mibox.ip_address, keycodes[:5])
    except Exception as exc:
        _log.error("[MiBox] %s keyevents błąd: %s", mibox.ip_address, exc)
        raise


def send_keyevent(mibox, keycode: int, repeat: int = 1) -> None:
    """Wysyła keyevent `repeat` razy w jednym połączeniu ADB."""
    send_keyevents(mibox, [keycode] * repeat)


def turn_on(mibox) -> None:
    send_keyevent(mibox, KEYCODE_WAKEUP)


def turn_off(mibox) -> None:
    send_keyevent(mibox, KEYCODE_SLEEP)


def toggle_power(mibox) -> None:
    send_keyevent(mibox, KEYCODE_POWER)


def set_volume(mibox, target: int) -> int:
    """Ustawia głośność na podany poziom (0–15).

    Oblicza deltę od ostatnio zapisanego poziomu i wysyła odpowiednią liczbę
    klawiszy VOLUME_UP / VOLUME_DOWN w jednym połączeniu ADB.
    Zwraca faktycznie ustawiony poziom.
    """
    target = max(VOLUME_MIN, min(VOLUME_MAX, int(target)))
    current = max(VOLUME_MIN, min(VOLUME_MAX, int(mibox.last_volume)))
    delta = target - current
    if delta == 0:
        return target
    keycode = KEYCODE_VOLUME_UP if delta > 0 else KEYCODE_VOLUME_DOWN
    send_keyevents(mibox, [keycode] * abs(delta))
    return target


def volume_mute(mibox) -> None:
    send_keyevent(mibox, KEYCODE_VOLUME_MUTE)


def get_status(mibox) -> dict:
    """Sprawdza stan zasilania urządzenia. Zwraca {'power': 'on'|'standby'}."""
    if not ADB_AVAILABLE:
        return {"power": mibox.last_power}
    try:
        device = _connect(mibox)
        try:
            result = device.shell("dumpsys power | grep 'mWakefulness='").strip()
            is_awake = "Awake" in result
            return {"power": "on" if is_awake else "standby"}
        finally:
            device.close()
    except Exception as exc:
        _log.warning("[MiBox] get_status błąd %s:%d – %s", mibox.ip_address, mibox.port, exc)
        return {"power": mibox.last_power}

import logging
import os
from pathlib import Path

_log = logging.getLogger(__name__)

# Ścieżka do klucza ADB – ustawiana przez create_app() na podstawie INSTANCE_DIR.
_ADB_KEY_PATH: str | None = None

try:
    from adb_shell.adb_device import AdbDeviceTcp
    from adb_shell.auth.sign_pythonrsa import PythonRSASigner
    ADB_AVAILABLE = True
except ImportError:
    ADB_AVAILABLE = False
    _log.warning(
        "[MiBox] Biblioteka adb-shell nie jest zainstalowana. "
        "Zainstaluj: pip install adb-shell rsa"
    )

# Android keycodes
KEYCODE_POWER = 26
KEYCODE_WAKEUP = 224
KEYCODE_SLEEP = 223
KEYCODE_VOLUME_UP = 24
KEYCODE_VOLUME_DOWN = 25
KEYCODE_VOLUME_MUTE = 164


def _get_key_path() -> str:
    if _ADB_KEY_PATH:
        return _ADB_KEY_PATH
    return str(Path.home() / ".android" / "adbkey")


def _get_signer():
    """Zwraca sygnatariusza RSA (tworzy klucz jeśli nie istnieje)."""
    if not ADB_AVAILABLE:
        raise RuntimeError("adb-shell nie jest zainstalowany")
    key_path = _get_key_path()
    if not os.path.exists(key_path):
        _ensure_parent(key_path)
        from adb_shell.auth.keygen import keygen
        keygen(key_path)
        _log.info("[MiBox] Wygenerowano klucz ADB: %s", key_path)
    return PythonRSASigner.FromRSAKeyPath(key_path)


def _ensure_parent(path: str) -> None:
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)


def _connect(mibox):
    """Nawiązuje połączenie ADB TCP i zwraca urządzenie."""
    signer = _get_signer()
    device = AdbDeviceTcp(mibox.ip_address, mibox.port, default_transport_timeout_s=9.0)
    device.connect(rsa_keys=[signer], auth_timeout_s=10.0)
    return device


def send_keyevent(mibox, keycode: int, repeat: int = 1) -> None:
    """Wysyła keyevent do urządzenia przez ADB."""
    if not ADB_AVAILABLE:
        _log.warning("[MiBox] adb-shell nie zainstalowany – keyevent %d pominięty", keycode)
        return
    try:
        device = _connect(mibox)
        try:
            for _ in range(repeat):
                device.shell(f"input keyevent {keycode}")
        finally:
            device.close()
        _log.info("[MiBox] %s keyevent %d ×%d OK", mibox.ip_address, keycode, repeat)
    except Exception as exc:
        _log.error("[MiBox] %s keyevent %d błąd: %s", mibox.ip_address, keycode, exc)
        raise


def turn_on(mibox) -> None:
    """Wybudza urządzenie (KEYCODE_WAKEUP)."""
    send_keyevent(mibox, KEYCODE_WAKEUP)


def turn_off(mibox) -> None:
    """Usypia urządzenie (KEYCODE_SLEEP)."""
    send_keyevent(mibox, KEYCODE_SLEEP)


def toggle_power(mibox) -> None:
    """Przełącza zasilanie (KEYCODE_POWER)."""
    send_keyevent(mibox, KEYCODE_POWER)


def volume_up(mibox, steps: int = 1) -> None:
    """Zwiększa głośność o `steps` kroków."""
    send_keyevent(mibox, KEYCODE_VOLUME_UP, steps)


def volume_down(mibox, steps: int = 1) -> None:
    """Zmniejsza głośność o `steps` kroków."""
    send_keyevent(mibox, KEYCODE_VOLUME_DOWN, steps)


def volume_mute(mibox) -> None:
    """Wycisza/odcisza urządzenie."""
    send_keyevent(mibox, KEYCODE_VOLUME_MUTE)


def get_status(mibox) -> dict:
    """Sprawdza stan zasilania urządzenia. Zwraca {'power': 'on'|'standby'}."""
    if not ADB_AVAILABLE:
        return {"power": mibox.last_power}
    try:
        device = _connect(mibox)
        try:
            result = device.shell("dumpsys power | grep 'mWakefulness='").strip()
            is_awake = "Awake" in result
            return {"power": "on" if is_awake else "standby"}
        finally:
            device.close()
    except Exception as exc:
        _log.warning("[MiBox] get_status błąd %s:%d – %s", mibox.ip_address, mibox.port, exc)
        return {"power": mibox.last_power}
