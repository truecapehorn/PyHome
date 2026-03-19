from __future__ import annotations

import importlib
from typing import Any

from . import comm_logger as _cl


TUYA_MODELS = {
    "Tuya Smart Switch",
    "Tuya Smart Dimmer",
    "Tuya Smart RGB",
    "Tuya Smart Plug",
    "Tuya Smart Sensor",
}

try:
    _tinytuya = importlib.import_module("tinytuya")
    OutletDevice = getattr(_tinytuya, "OutletDevice", None)
    BulbDevice = getattr(_tinytuya, "BulbDevice", None)
except Exception:
    OutletDevice = None
    BulbDevice = None


def is_tuya_device(device) -> bool:
    return getattr(device, "protocol", None) == "tuya"


class TuyaClient:
    """Klient do sterowania urządzeniami Tuya przez protokół lokalny (tinytuya)."""

    def __init__(self, timeout: float = 3.0) -> None:
        self.timeout = timeout

    def read_state(self, device) -> str:
        if OutletDevice is None:
            raise RuntimeError("Biblioteka tinytuya nie jest zainstalowana.")
        meta = device.meta or {}
        dev_id = meta.get("tuya_device_id", "")
        local_key = meta.get("tuya_local_key", "")
        version = meta.get("tuya_version", "3.3")
        if not dev_id or not local_key:
            raise RuntimeError(
                f"Urządzenie Tuya '{device.name}' nie ma skonfigurowanego "
                "tuya_device_id lub tuya_local_key w polu meta."
            )
        try:
            d = OutletDevice(dev_id=dev_id, address=device.ip_address, local_key=local_key, version=version)
            d.set_socketTimeout(self.timeout)
            status = d.status()
            dps = status.get("dps", {})
            # DPS 1 to standardowy klucz ON/OFF dla większości urządzeń Tuya
            dp_index = str(device.address_index or 1)
            value = dps.get(dp_index, dps.get("1", False))
            result = "on" if value else "off"
            _cl.log_read_ok("tuya", device, result)
            return result
        except Exception as exc:
            _cl.log_read_err("tuya", device, exc)
            raise RuntimeError(f"Błąd odczytu Tuya '{device.name}': {exc}") from exc

    def write_state(self, device, target_state: str) -> str:
        if OutletDevice is None:
            raise RuntimeError("Biblioteka tinytuya nie jest zainstalowana.")
        meta = device.meta or {}
        dev_id = meta.get("tuya_device_id", "")
        local_key = meta.get("tuya_local_key", "")
        version = meta.get("tuya_version", "3.3")
        if not dev_id or not local_key:
            raise RuntimeError(
                f"Urządzenie Tuya '{device.name}' nie ma skonfigurowanego "
                "tuya_device_id lub tuya_local_key w polu meta."
            )
        try:
            d = OutletDevice(dev_id=dev_id, address=device.ip_address, local_key=local_key, version=version)
            d.set_socketTimeout(self.timeout)
            turn_on = target_state == "on"
            dp_index = device.address_index or 1
            d.set_value(dp_index, turn_on)
        except Exception as exc:
            _cl.log_write_err("tuya", device, target_state, exc)
            raise RuntimeError(f"Błąd sterowania Tuya '{device.name}': {exc}") from exc

        # Weryfikacja: odczytaj stan po wysłaniu komendy (daj urządzeniu 0.5 s na reakcję)
        import time as _time
        _time.sleep(0.5)
        try:
            d2 = OutletDevice(dev_id=dev_id, address=device.ip_address, local_key=local_key, version=version)
            d2.set_socketTimeout(self.timeout)
            status = d2.status()
            dps = status.get("dps", {})
            actual = dps.get(str(dp_index), dps.get("1", None))
            if actual is not None and bool(actual) != turn_on:
                err = (
                    f"Urządzenie Tuya '{device.name}' nie zmieniło stanu "
                    f"(oczekiwano: {'on' if turn_on else 'off'}, "
                    f"odczytano: {'on' if actual else 'off'})"
                )
                _cl.log_write_err("tuya", device, target_state, err)
                raise RuntimeError(err)
            _cl.log_write_ok("tuya", device, target_state, target_state)
        except RuntimeError:
            raise
        except Exception:
            # Nie udało się zweryfikować — zakładamy sukces (lepsza obsługa błędu sieciowego)
            _cl.log_write_ok("tuya", device, target_state, "(weryfikacja niedostępna)")

        return target_state
