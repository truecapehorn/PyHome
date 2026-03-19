from __future__ import annotations

import importlib

from . import comm_logger as _cl


YEELIGHT_MODELS = {
    "Yeelight LED Bulb 1S",
    "Yeelight",
    "yeelight",
    "YeelightBulb",
    "Yeelight Bulb",
}

try:
    _yeelight_module = importlib.import_module("yeelight")
    Bulb = getattr(_yeelight_module, "Bulb", None)
except Exception:  # pragma: no cover - dependency is optional during static analysis
    Bulb = None


def is_yeelight_device(device) -> bool:
    return getattr(device, "controller_model", None) in YEELIGHT_MODELS


class YeelightClient:
    def __init__(self, timeout: float = 2.5) -> None:
        self.timeout = timeout

    def read_state(self, device) -> str:
        return self.read_status(device)["power"]

    def read_status(self, device) -> dict[str, int | str]:
        bulb = self._create_bulb(device)
        try:
            props = bulb.get_properties(["power", "bright"])
        except Exception as exc:
            _cl.log_read_err("yeelight", device, exc)
            raise RuntimeError(f"Nie udało się odczytać stanu Yeelight: {device.name} ({exc})") from exc

        power = str(props.get("power", "")).strip().lower()
        if power not in {"on", "off"}:
            _cl.log_read_err("yeelight", device, f"Nieprawidłowy stan zasilania: {power!r}")
            raise RuntimeError(f"Yeelight zwrócił nieprawidłowy stan zasilania: {power}")

        brightness = self._parse_brightness(props.get("bright"), default=(device.meta or {}).get("brightness", 50))
        _cl.log_read_ok("yeelight", device, f"power={power} brightness={brightness}")
        return {"power": power, "brightness": brightness}

    def write_state(self, device, target_state: str) -> str:
        status = self.write_status(device, target_state)
        return str(status["power"])

    def write_status(self, device, target_state: str) -> dict[str, int | str]:
        bulb = self._create_bulb(device)
        normalized = str(target_state).strip().lower()

        if normalized.startswith("brightness:"):
            try:
                brightness = int(normalized.split(":", 1)[1])
            except ValueError as exc:
                raise RuntimeError(f"Nieprawidłowa wartość jasności Yeelight: {target_state}") from exc

            brightness = max(1, min(100, brightness))
            try:
                bulb.turn_on(duration=300)
                bulb.set_brightness(brightness, duration=180)
            except Exception as exc:
                _cl.log_write_err("yeelight", device, target_state, exc)
                raise RuntimeError(f"Nie udało się ustawić jasności Yeelight: {device.name} ({exc})") from exc
            _cl.log_write_ok("yeelight", device, target_state, f"on brightness={brightness}")
            return {"power": "on", "brightness": brightness}

        if normalized == "on":
            try:
                bulb.turn_on(duration=300)
            except Exception as exc:
                _cl.log_write_err("yeelight", device, target_state, exc)
                raise RuntimeError(f"Nie udało się włączyć Yeelight: {device.name} ({exc})") from exc
            self._verify_yeelight_state(bulb, device, "on")
            _cl.log_write_ok("yeelight", device, target_state, "on")
            return {
                "power": "on",
                "brightness": self._parse_brightness((device.meta or {}).get("brightness"), default=50),
            }

        if normalized == "off":
            try:
                bulb.turn_off(duration=300)
            except Exception as exc:
                _cl.log_write_err("yeelight", device, target_state, exc)
                raise RuntimeError(f"Nie udało się wyłączyć Yeelight: {device.name} ({exc})") from exc
            self._verify_yeelight_state(bulb, device, "off")
            _cl.log_write_ok("yeelight", device, target_state, "off")
            return {
                "power": "off",
                "brightness": self._parse_brightness((device.meta or {}).get("brightness"), default=50),
            }

        raise RuntimeError(f"Nieobsługiwany stan Yeelight: {target_state}")

    def _create_bulb(self, device):
        if Bulb is None:
            raise RuntimeError("Brakuje biblioteki yeelight w środowisku Python")

        port = int(getattr(device, "port", 55443) or 55443)
        return Bulb(device.ip_address, port=port, effect="smooth", duration=300, auto_on=True)

    def _parse_brightness(self, raw_value, *, default: int) -> int:
        try:
            parsed = int(str(raw_value).strip())
        except (TypeError, ValueError):
            parsed = int(default)
        return max(1, min(100, parsed))

    def _verify_yeelight_state(self, bulb, device, expected: str) -> None:
        """Weryfikuje stan po wysłaniu komendy. Daje żarówce 0.5 s, potem odczytuje."""
        import time as _time
        _time.sleep(0.5)
        try:
            props = bulb.get_properties(["power"])
            actual = str(props.get("power", "")).strip().lower()
            if actual in ("on", "off") and actual != expected:
                raise RuntimeError(
                    f"Yeelight '{device.name}' nie zmieniło stanu "
                    f"(oczekiwano: {expected}, odczytano: {actual})"
                )
        except RuntimeError:
            raise
        except Exception:
            # Błąd odczytu weryfikacji — nie blokuj operacji
            pass