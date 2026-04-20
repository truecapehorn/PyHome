import os
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent.parent
INSTANCE_DIR = BASE_DIR / "instance"


class Config:
    SECRET_KEY = os.getenv("MYHOME_SECRET_KEY", os.getenv("PYHOME_SECRET_KEY", "myhome-dev-secret"))
    SQLALCHEMY_DATABASE_URI = os.getenv(
        "MYHOME_DATABASE_URI",
        os.getenv("PYHOME_DATABASE_URI", f"sqlite:///{INSTANCE_DIR / 'myhome.db'}"),
    )
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    API_KEY = os.getenv("MYHOME_API_KEY", os.getenv("PYHOME_API_KEY", "myhome-local-key"))
    # HOST = os.getenv("MYHOME_HOST", "127.0.0.1")
    HOST = os.getenv("MYHOME_HOST", os.getenv("PYHOME_HOST", "0.0.0.0"))
    PORT = int(os.getenv("MYHOME_PORT", os.getenv("PYHOME_PORT", "5000")))
    DEVICE_BRIDGE_MODE = os.getenv("MYHOME_DEVICE_BRIDGE_MODE", os.getenv("PYHOME_DEVICE_BRIDGE_MODE", "mock")).strip().lower()
    BLEBOX_TIMEOUT = float(os.getenv("MYHOME_BLEBOX_TIMEOUT", os.getenv("PYHOME_BLEBOX_TIMEOUT", "2.5")))
    MODBUS_TIMEOUT = float(os.getenv("MYHOME_MODBUS_TIMEOUT", os.getenv("PYHOME_MODBUS_TIMEOUT", "2.5")))
    # Timeout używany wyłącznie podczas cyklicznego pollingu urządzeń.
    # Musi być krótszy niż interwał pollingu (DEVICE_STATE_POLL_INTERVAL),
    # żeby cykle nie nachodziły na siebie przy niedostępnych urządzeniach.
    DEVICE_POLL_TIMEOUT = float(os.getenv("MYHOME_DEVICE_POLL_TIMEOUT", os.getenv("PYHOME_DEVICE_POLL_TIMEOUT", "1.5")))
    CORS_ORIGINS = os.getenv("MYHOME_CORS_ORIGINS", os.getenv("PYHOME_CORS_ORIGINS", "*"))
    # Jak często (w sekundach) serwer odpytuje sprzęt w trybie live i pushuje zmiany przez Socket.IO.
    DEVICE_STATE_POLL_INTERVAL = int(os.getenv("MYHOME_DEVICE_STATE_POLL_INTERVAL", os.getenv("PYHOME_DEVICE_STATE_POLL_INTERVAL", "2")))
