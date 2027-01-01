"""Serwis do sterowania odtwarzaczem Xiaomi MI Box S przez ADB over WiFi.

Wymagania:
    pip install adb-shell rsa

Urzadzenie musi miec wlaczone Debugowanie USB (Wi-Fi ADB) i zatwierdzic klucz
przy pierwszym polaczeniu.  Klucz RSA jest generowany automatycznie w katalogu
instance/ serwera (lub ~/.android/adbkey jesli instancja nie jest ustawiona).
"""
from __future__ import annotations

import logging
import os
from pathlib import Path

from . import comm_logger as _cl
from . import samsung as _tv

_log = logging.getLogger(__name__)

# Sciezka do klucza ADB - ustawiana przez create_app() na podstawie INSTANCE_DIR.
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

# Zakres glosnosci Android TV (0 = wyciszone, 15 = maksimum)
VOLUME_MIN = 0
VOLUME_MAX = 15


def _get_key_path() -> str:
    if _ADB_KEY_PATH:
        return _ADB_KEY_PATH
    return str(Path.home() / ".android" / "adbkey")


def _get_signer():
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
    signer = _get_signer()
    device = AdbDeviceTcp(mibox.ip_address, mibox.port, default_transport_timeout_s=9.0)
    device.connect(rsa_keys=[signer], auth_timeout_s=10.0)
    return device


def _device_label(mibox) -> str:
    name = getattr(mibox, "name", None) or mibox.ip_address
    return f"{name} ({mibox.ip_address}:{mibox.port})"


def send_keyevents(mibox, keycodes: list[int]) -> None:
    if not ADB_AVAILABLE:
        _log.warning("[MiBox] adb-shell nie zainstalowany - keyevents pominiete")
        return
    if not keycodes:
        return
    label = _device_label(mibox)
    cmd_str = "keyevent " + " ".join(str(k) for k in keycodes[:8])
    try:
        device = _connect(mibox)
        try:
            cmd = "input keyevent " + " ".join(str(k) for k in keycodes)
            device.shell(cmd)
        finally:
            device.close()
        _log.info("[MiBox] %s keyevents %s OK", mibox.ip_address, keycodes[:5])
        _cl.log_mibox_cmd(label, cmd_str, "OK", ok=True)
    except Exception as exc:
        _log.error("[MiBox] %s keyevents blad: %s", mibox.ip_address, exc)
        _cl.log_mibox_cmd(label, cmd_str, str(exc), ok=False)
        raise


def send_keyevent(mibox, keycode: int, repeat: int = 1) -> None:
    send_keyevents(mibox, [keycode] * repeat)


def turn_on(mibox) -> None:
    if mibox.kind == "samsung":
        return _tv.turn_on(mibox)
    send_keyevent(mibox, KEYCODE_WAKEUP)


def turn_off(mibox) -> None:
    if mibox.kind == "samsung":
        return _tv.turn_off(mibox)
    send_keyevent(mibox, KEYCODE_SLEEP)


def toggle_power(mibox) -> None:
    if mibox.kind == "samsung":
        return _tv.toggle_power(mibox)
    send_keyevent(mibox, KEYCODE_POWER)


def set_volume(mibox, target: int) -> int:
    if mibox.kind == "samsung":
        return _tv.set_volume(mibox, target)
    target = max(VOLUME_MIN, min(VOLUME_MAX, int(target)))
    current = max(VOLUME_MIN, min(VOLUME_MAX, int(mibox.last_volume)))
    delta = target - current
    if delta == 0:
        return target
    keycode = KEYCODE_VOLUME_UP if delta > 0 else KEYCODE_VOLUME_DOWN
    label = _device_label(mibox)
    try:
        send_keyevents(mibox, [keycode] * abs(delta))
        _cl.log_mibox_cmd(label, f"SET Volume={target} (delta={delta:+d})", f"{current}->{target}", ok=True)
    except Exception as exc:
        _cl.log_mibox_cmd(label, f"SET Volume={target}", str(exc), ok=False)
        raise
    return target


def volume_mute(mibox) -> None:
    if mibox.kind == "samsung":
        return _tv.volume_mute(mibox)
    send_keyevent(mibox, KEYCODE_VOLUME_MUTE)


def get_status(mibox, log_ok: bool = True) -> dict:
    if mibox.kind == "samsung":
        return _tv.get_status(mibox)
    if not ADB_AVAILABLE:
        return {"power": mibox.last_power, "volume": mibox.last_volume}
    label = _device_label(mibox)
    try:
        device = _connect(mibox)
        try:
            raw = device.shell(
                "dumpsys power | grep 'Display Power: state='; "
                "media volume --get --stream 3"
            ).strip()
            is_on = "state=ON" in raw
            power = "on" if is_on else "standby"
            import re as _re
            vm = _re.search(r"volume is (\d+)", raw)
            volume = int(vm.group(1)) if vm else mibox.last_volume
        finally:
            device.close()
        if log_ok:
            _cl.log_mibox_cmd(label, "GET Status", f"power={power} vol={volume}", ok=True)
        return {"power": power, "volume": volume}
    except Exception as exc:
        # Błędy niedostępności hosta (EHOSTUNREACH, ECONNREFUSED, timeout) są
        # oczekiwane gdy urządzenie jest wyłączone — logujemy na DEBUG, nie WARNING.
        _log.debug("[MiBox] get_status niedostępny %s:%d - %s", mibox.ip_address, mibox.port, exc)
        _cl.log_mibox_cmd(label, "GET Status", str(exc), ok=False)
        # Brak polaczenia ADB = urzadzenie niedostepne w sieci = standby
        return {"power": "standby", "volume": mibox.last_volume, "unreachable": True}
