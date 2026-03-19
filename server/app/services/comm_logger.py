"""comm_logger — logowanie komunikacji ze sprzętem do plików.

Każdy protokół dostaje własny plik w server/logs/:
  blebox.log, modbus.log, tuya.log, yeelight.log, yamaha.log

Rotacja: 5 MB / 5 kopii zapasowych.
Format wpisu:
  2026-03-19 19:44:11 | READ  | switchBoxD | Halospoty lewe (192.168.1.10:80) | OK: on
  2026-03-19 19:44:11 | WRITE | switchBoxD | Halospoty lewe (192.168.1.10:80) | off -> ERR: ...
"""

from __future__ import annotations

import logging
import os
from logging.handlers import RotatingFileHandler
from pathlib import Path

# server/logs/ — obok server/instance/
_LOGS_DIR = Path(__file__).resolve().parents[3] / "server" / "logs"

_PROTOCOLS = ("blebox", "modbus", "tuya", "yeelight", "yamaha")

_loggers: dict[str, logging.Logger] = {}


def _ensure_logger(protocol: str) -> logging.Logger:
    if protocol in _loggers:
        return _loggers[protocol]

    _LOGS_DIR.mkdir(parents=True, exist_ok=True)
    log_path = _LOGS_DIR / f"{protocol}.log"

    logger = logging.getLogger(f"comm.{protocol}")
    logger.setLevel(logging.DEBUG)
    logger.propagate = False  # nie duplikuj w Flask/root loggera

    if not logger.handlers:
        handler = RotatingFileHandler(
            log_path,
            maxBytes=5 * 1024 * 1024,  # 5 MB
            backupCount=5,
            encoding="utf-8",
        )
        handler.setFormatter(logging.Formatter("%(asctime)s | %(message)s", datefmt="%Y-%m-%d %H:%M:%S"))
        logger.addHandler(handler)

    _loggers[protocol] = logger
    return logger


def _device_label(device) -> str:
    """Zwraca 'NazwaUrządzenia (ip:port)' lub 'ip:port' jeśli brak nazwy."""
    name = getattr(device, "name", None) or ""
    ip = getattr(device, "ip_address", "?")
    port = getattr(device, "port", "?")
    return f"{name} ({ip}:{port})" if name else f"{ip}:{port}"


def _model_label(device) -> str:
    return getattr(device, "controller_model", None) or getattr(device, "protocol", "?") or "?"


# ---------------------------------------------------------------------------
# Publiczne API — używane w klientach protokołów
# ---------------------------------------------------------------------------

def log_read_ok(protocol: str, device, result: str) -> None:
    """Loguje udany odczyt stanu urządzenia."""
    _ensure_logger(protocol).info(
        "READ  | %-20s | %-40s | OK: %s",
        _model_label(device),
        _device_label(device),
        result,
    )


def log_read_err(protocol: str, device, error) -> None:
    """Loguje błąd odczytu stanu urządzenia."""
    _ensure_logger(protocol).error(
        "READ  | %-20s | %-40s | ERR: %s",
        _model_label(device),
        _device_label(device),
        error,
    )


def log_write_ok(protocol: str, device, target: str, actual: str) -> None:
    """Loguje udany zapis stanu urządzenia."""
    _ensure_logger(protocol).info(
        "WRITE | %-20s | %-40s | %s -> OK: %s",
        _model_label(device),
        _device_label(device),
        target,
        actual,
    )


def log_write_err(protocol: str, device, target: str, error) -> None:
    """Loguje błąd zapisu (polecenia) do urządzenia."""
    _ensure_logger(protocol).error(
        "WRITE | %-20s | %-40s | %s -> ERR: %s",
        _model_label(device),
        _device_label(device),
        target,
        error,
    )


def log_connect_err(protocol: str, device, error) -> None:
    """Loguje błąd połączenia z urządzeniem (niższy poziom niż write/read)."""
    _ensure_logger(protocol).error(
        "CONN  | %-20s | %-40s | ERR: %s",
        _model_label(device),
        _device_label(device),
        error,
    )


def log_yamaha_cmd(amp_label: str, cmd_snippet: str, response_snippet: str, ok: bool) -> None:
    """Loguje komendę XML do amplitunera Yamaha."""
    status = "OK" if ok else "ERR"
    _ensure_logger("yamaha").info(
        "CMD   | %-40s | %s | CMD: %s | RSP: %s",
        amp_label,
        status,
        cmd_snippet[:100],
        response_snippet[:120],
    )
