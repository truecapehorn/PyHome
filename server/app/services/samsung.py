"""Sterowanie telewizorem Samsung (Tizen) w sieci lokalnej, np. UE65M86HAUXXH.

Klawisze: WebSocket wss://TV:8002 (samsungtvws), stan: REST :8001/api/v2/,
głośność: UPnP :9197, włączanie z głębokiego uśpienia: Wake-on-LAN.
"""
from __future__ import annotations

import logging
import re
import socket
import time
from pathlib import Path

import requests

from . import comm_logger as _cl

_log = logging.getLogger(__name__)

try:
    from samsungtvws import SamsungTVWS
except ImportError:
    SamsungTVWS = None

_UPNP = "urn:schemas-upnp-org:service:RenderingControl:1"


def _token_file(tv) -> str:
    from . import mibox  # katalog instance/ ustawiany w create_app()
    return str(Path(mibox._get_key_path()).parent / f"samsung_token_{tv.id}.txt")


def _info(tv) -> dict | None:
    try:
        r = requests.get(f"http://{tv.ip_address}:8001/api/v2/", timeout=2)
        r.raise_for_status()
        return r.json().get("device", {})
    except (requests.RequestException, ValueError):
        return None


def _is_on(info) -> bool:
    return info is not None and info.get("PowerState", "on") == "on"


def send_keys(tv, keys: list[str], timeout: float = 10) -> None:
    if SamsungTVWS is None:
        raise RuntimeError("Brak biblioteki samsungtvws (pip install samsungtvws)")
    label = f"{tv.name} ({tv.ip_address}:{tv.port})"
    remote = SamsungTVWS(host=tv.ip_address, port=tv.port, token_file=_token_file(tv),
                         timeout=timeout, name="PyHome")
    try:
        for key in keys:
            remote.send_key(key, key_press_delay=0.15)
        _cl.log_mibox_cmd(label, " ".join(keys[:8]), "OK", ok=True)
    except Exception as exc:
        _cl.log_mibox_cmd(label, " ".join(keys[:8]), str(exc), ok=False)
        raise
    finally:
        remote.close()


def pair(tv) -> None:
    """Paruje z włączonym TV (na ekranie trzeba wybrać "Zezwól") i pobiera MAC."""
    info = _info(tv)
    if info is None:
        raise RuntimeError("Telewizor nie odpowiada - włącz go i sprawdź adres IP")
    tv.mac_address = tv.mac_address or info.get("wifiMac")
    send_keys(tv, ["KEY_VOLUP", "KEY_VOLDOWN"], timeout=30)


def _wake(mac: str, ip: str) -> None:
    raw = bytes.fromhex(re.sub(r"[^0-9A-Fa-f]", "", mac))
    if len(raw) != 6:
        raise RuntimeError(f"Niepoprawny adres MAC: {mac}")
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        for target in ("255.255.255.255", ip.rsplit(".", 1)[0] + ".255"):
            sock.sendto(b"\xff" * 6 + raw * 16, (target, 9))


def turn_on(tv) -> None:
    info = _info(tv)
    if _is_on(info):
        return
    if info is not None:
        send_keys(tv, ["KEY_POWER"])
    elif tv.mac_address:
        _wake(tv.mac_address, tv.ip_address)
    else:
        raise RuntimeError("TV uśpiony - uzupełnij adres MAC (Wake-on-LAN)")
    # czekamy na start, żeby sceny mogły od razu ustawić głośność
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        if _is_on(_info(tv)):
            return
        time.sleep(1)


def turn_off(tv) -> None:
    if _is_on(_info(tv)):
        send_keys(tv, ["KEY_POWER"])


def toggle_power(tv) -> None:
    turn_off(tv) if _is_on(_info(tv)) else turn_on(tv)


def _soap(tv, action: str, extra: str = "") -> str:
    body = ('<?xml version="1.0"?><s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/" '
            's:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/"><s:Body>'
            f'<u:{action} xmlns:u="{_UPNP}"><InstanceID>0</InstanceID><Channel>Master</Channel>'
            f'{extra}</u:{action}></s:Body></s:Envelope>')
    r = requests.post(f"http://{tv.ip_address}:9197/upnp/control/RenderingControl1", data=body,
                      headers={"Content-Type": 'text/xml; charset="utf-8"',
                               "SOAPAction": f'"{_UPNP}#{action}"'}, timeout=3)
    r.raise_for_status()
    return r.text


def _get_volume(tv) -> int | None:
    try:
        match = re.search(r"<CurrentVolume>(\d+)</CurrentVolume>", _soap(tv, "GetVolume"))
        return int(match.group(1)) if match else None
    except requests.RequestException:
        return None


def set_volume(tv, target: int) -> int:
    target = max(0, min(100, int(target)))
    try:
        _soap(tv, "SetVolume", f"<DesiredVolume>{target}</DesiredVolume>")
    except requests.RequestException:
        # brak UPnP: dochodzimy klawiszami od ostatnio znanej wartości
        current = _get_volume(tv)
        delta = target - (tv.last_volume if current is None else current)
        if delta:
            send_keys(tv, ["KEY_VOLUP" if delta > 0 else "KEY_VOLDOWN"] * abs(delta))
    return target


def volume_mute(tv) -> None:
    send_keys(tv, ["KEY_MUTE"])


def get_status(tv) -> dict:
    info = _info(tv)
    if info is None:
        return {"power": "standby", "volume": tv.last_volume, "unreachable": True}
    volume = _get_volume(tv) if _is_on(info) else None
    return {"power": "on" if _is_on(info) else "standby",
            "volume": tv.last_volume if volume is None else volume}
