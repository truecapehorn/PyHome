from __future__ import annotations

import time
from typing import Any

from . import comm_logger as _cl

try:
    from pyModbusTCP.client import ModbusClient
except ImportError:  # pragma: no cover - handled at runtime in live mode only
    ModbusClient = None  # type: ignore[assignment]


AREA_RANGES = {
    "coil": (1, 9999),
    "discrete_input": (10001, 19999),
    "input_register": (30001, 39999),
    "holding_register": (40001, 49999),
}


class ModbusTcpClient:
    _RETRY_COUNT = 2        # łączna liczba prób = 1 + _RETRY_COUNT
    _RETRY_DELAY = 0.4      # sekund między próbami

    def __init__(self, timeout: float = 2.5) -> None:
        self.timeout = timeout

    def read_state(self, device) -> str:
        last_exc: Exception | None = None
        for attempt in range(1 + self._RETRY_COUNT):
            try:
                return self._read_state_once(device)
            except RuntimeError as exc:
                last_exc = exc
                if attempt < self._RETRY_COUNT:
                    time.sleep(self._RETRY_DELAY)
        assert last_exc is not None
        _cl.log_read_err("modbus", device, last_exc)
        raise last_exc

    def _read_state_once(self, device) -> str:
        client = self._create_client(device)
        if not client.open():
            _cl.log_connect_err("modbus", device, "client.open() zwrócił False")
            raise RuntimeError(f"Nie udało się połączyć z urządzeniem Modbus {device.name}")

        try:
            area, offset = self._resolve_area_and_offset(device)
            if area == "coil":
                payload = client.read_coils(offset, 1)
                result = self._normalize_binary(payload, device)
            elif area == "discrete_input":
                payload = client.read_discrete_inputs(offset, 1)
                result = self._normalize_binary(payload, device)
            elif area == "input_register":
                payload = client.read_input_registers(offset, 1)
                result = self._normalize_register(payload, device)
            elif area == "holding_register":
                payload = client.read_holding_registers(offset, 1)
                result = self._normalize_register(payload, device)
            else:
                raise RuntimeError(f"Nieobsługiwany obszar Modbus: {area}")
            return result
        except Exception:
            raise
        finally:
            client.close()

    def write_state(self, device, target_state: str) -> str:
        client = self._create_client(device)
        if not client.open():
            _cl.log_connect_err("modbus", device, "client.open() zwrócił False")
            raise RuntimeError(f"Nie udało się połączyć z urządzeniem Modbus {device.name}")

        try:
            area, offset = self._resolve_area_and_offset(device)

            if area == "discrete_input":
                raise ValueError("Discrete Inputs (10001-19999) obsługują tylko odczyt")
            if area == "input_register":
                raise ValueError("Input Registers (30001-39999) obsługują tylko odczyt")

            if area == "coil":
                value = self._target_to_binary(target_state)
                result = client.write_single_coil(offset, value == 1)
                if not result:
                    raise RuntimeError(f"Błąd zapisu Coils dla urządzenia {device.name}")
                actual = "on" if value == 1 else "off"
                _cl.log_write_ok("modbus", device, target_state, actual)
                return actual

            if area == "holding_register":
                register_value = self._target_to_register(target_state)
                result = client.write_single_register(offset, register_value)
                if not result:
                    raise RuntimeError(f"Błąd zapisu Holding Registers dla urządzenia {device.name}")
                if register_value in (0, 1) and device.type != "temperature_sensor":
                    actual = "on" if register_value == 1 else "off"
                else:
                    actual = str(register_value)
                _cl.log_write_ok("modbus", device, target_state, actual)
                return actual

            raise RuntimeError(f"Nieobsługiwany obszar Modbus: {area}")
        except Exception as exc:
            _cl.log_write_err("modbus", device, target_state, exc)
            raise
        finally:
            client.close()

    def _create_client(self, device) -> Any:
        if ModbusClient is None:
            raise RuntimeError("Brak pakietu pyModbusTCP. Zainstaluj zależności z server/requirements.txt")

        return ModbusClient(
            host=device.ip_address,
            port=int(device.port or 502),
            unit_id=self._read_unit_id(device),
            auto_open=False,
            auto_close=False,
            timeout=self.timeout,
        )

    def _resolve_area_and_offset(self, device) -> tuple[str, int]:
        address = int(device.address_index or 0)
        meta = device.meta or {}

        area = str(meta.get("modbus_area") or "").strip().lower()
        if area in AREA_RANGES:
            offset = self._address_to_offset(address, area)
            return area, offset

        inferred = self._infer_area_from_address(address)
        if inferred is not None:
            return inferred, self._address_to_offset(address, inferred)

        default_area = "input_register" if device.type in ("temperature_sensor", "analog_sensor") else "coil"
        return default_area, max(address, 0)

    def _address_to_offset(self, address: int, area: str) -> int:
        start, end = AREA_RANGES[area]
        if start <= address <= end:
            return address - start
        if address < 0:
            raise ValueError(f"Nieprawidłowy adres Modbus: {address}")
        return address

    def _infer_area_from_address(self, address: int) -> str | None:
        for area, (start, end) in AREA_RANGES.items():
            if start <= address <= end:
                return area
        return None

    def _normalize_binary(self, payload: list[Any] | None, device) -> str:
        if not payload:
            raise RuntimeError(f"Brak danych binarnych z urządzenia {device.name}")
        return "on" if bool(payload[0]) else "off"

    def _normalize_register(self, payload: list[Any] | None, device) -> str:
        if not payload:
            raise RuntimeError(f"Brak danych rejestru z urządzenia {device.name}")

        raw_value = int(payload[0])
        is_sensor = device.type in ("temperature_sensor", "analog_sensor")
        if raw_value in (0, 1) and not is_sensor:
            return "on" if raw_value == 1 else "off"

        meta = device.meta or {}
        scale_default = 0.1 if device.type == "temperature_sensor" else 1.0
        scale = self._to_float(meta.get("modbus_scale"), default=scale_default)
        offset = self._to_float(meta.get("modbus_offset"), default=0.0)
        value = (raw_value * scale) + offset

        precision = int(meta.get("value_precision", 1) if is_sensor else 3)
        return f"{value:.{precision}f}".rstrip("0").rstrip(".")

    def _target_to_binary(self, target_state: str) -> int:
        normalized = str(target_state).strip().lower()
        if normalized in {"on", "1", "true"}:
            return 1
        if normalized in {"off", "0", "false"}:
            return 0
        raise ValueError(f"Nieprawidłowy stan dla wyjścia binarnego: {target_state}")

    def _target_to_register(self, target_state: str) -> int:
        normalized = str(target_state).strip().lower()
        if normalized in {"on", "off", "true", "false"}:
            return 1 if normalized in {"on", "true"} else 0

        try:
            value = int(float(str(target_state).strip()))
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Nieprawidłowa wartość rejestru: {target_state}") from exc

        if value < 0 or value > 65535:
            raise ValueError("Wartość rejestru Holding musi być w zakresie 0-65535")
        return value

    def _read_unit_id(self, device) -> int:
        meta = device.meta or {}
        unit_id = meta.get("modbus_unit_id", 1)
        try:
            parsed = int(unit_id)
        except (TypeError, ValueError):
            return 1
        return max(1, min(247, parsed))

    def _to_float(self, value: Any, default: float) -> float:
        try:
            return float(value)
        except (TypeError, ValueError):
            return default
