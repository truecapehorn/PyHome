from __future__ import annotations

import threading
from datetime import datetime

from flask import current_app

from ..extensions import db, socketio
from ..models import Automation, AutomationAction, Device, DeviceGroup, DeviceLog, MiBox, Room, Scene, SceneMiboxAction, SceneYamahaAction, Schedule, ScheduleMiboxAction, ScheduleYamahaAction, YamahaAmp
from .blebox import BleBoxClient
from .modbus import ModbusTcpClient
from .yeelight import YeelightClient, is_yeelight_device
from . import yamaha as yamaha_service
from . import comm_logger


def _get_config_int(key: str, default: int) -> int:
    """Odczytuje wartość int z Config DB; fallback na default."""
    from ..models import Config as ConfigModel
    cfg = ConfigModel.query.filter_by(key=key).first()
    if cfg and cfg.value.isdigit():
        return int(cfg.value)
    return default


def get_blebox_client() -> BleBoxClient:
    return BleBoxClient(timeout=current_app.config["BLEBOX_TIMEOUT"])


def get_modbus_client() -> ModbusTcpClient:
    return ModbusTcpClient(timeout=current_app.config["MODBUS_TIMEOUT"])


def get_yeelight_client() -> YeelightClient:
    return YeelightClient(timeout=current_app.config["BLEBOX_TIMEOUT"])


# Mapa marka -> zbiór możliwych wartości pola controller_model
_BRAND_MODELS: dict[str, set[str]] = {
    "BleBox": {
        "wLightBox", "wLightBoxS", "dimmerBox", "switchBox", "switchBoxD",
        "switchBox Light", "shutterBox", "shutterBoxDC", "gateBox", "gateBoxPro",
        "doorBox", "airSensor", "tempSensor", "humiditySensor", "rainSensor",
        "windSensor", "proximitySensor", "openSensor", "inputSensor", "inBox",
        "actionBox", "uRemote", "sRemote", "µWiFi", "BleBox",
    },
    "Yeelight": {"Yeelight LED Bulb 1S", "Yeelight"},
    "Fatek PLC": {"Sterownik PLC", "Fatek PLC"},
}


def _device_brand_enabled(device: Device, brand_flags: dict) -> bool:
    model = device.controller_model or ""
    for brand, models in _BRAND_MODELS.items():
        if model in models:
            key = brand.lower().replace(" ", "_") + "_enabled"
            return brand_flags.get(key, True)
    return True


def build_device_payload(device: Device) -> dict:
    return {
        "id": device.id,
        "room_id": device.room_id,
        "name": device.name,
        "type": device.type,
        "protocol": device.protocol,
        "ip_address": device.ip_address,
        "port": device.port,
        "address_index": device.address_index,
        "last_state": device.last_state,
        "priority": device.priority,
        "controller_model": device.controller_model,
        "controller_name": device.controller_name,
        "capabilities": device.capabilities,
        "meta": device.meta,
        "updated_at": device.updated_at.isoformat() + "Z",
    }


def build_room_payload(room: Room, brand_flags: dict | None = None) -> dict:
    bf = brand_flags or {}
    filtered = [d for d in room.devices if d.enabled and _device_brand_enabled(d, bf)]
    return {
        "id": room.id,
        "name": room.name,
        "type": room.type,
        "devices": [build_device_payload(device) for device in sorted(filtered, key=lambda item: item.name)],
    }


def build_group_payload(group: DeviceGroup) -> dict:
    member_devices = [m.device for m in group.members if m.device.enabled and m.device.type != "temperature_sensor"]
    is_on = bool(member_devices) and all(d.last_state == "on" for d in member_devices)
    return {
        "id": group.id,
        "name": group.name,
        "is_on": is_on,
        "device_count": len(member_devices),
        "devices": [
            {"device_id": m.device_id, "device_name": m.device.name}
            for m in group.members
            if m.device.enabled
        ],
    }


def build_scene_payload(scene: Scene) -> dict:
    linked_devices = [link.device for link in scene.devices if link.device.enabled]
    switchable_devices = [device for device in linked_devices if device.type != "temperature_sensor"]
    is_active = bool(switchable_devices) and all(device.last_state == "on" for device in switchable_devices)

    return {
        "id": scene.id,
        "name": scene.name,
        "is_active": is_active,
        "devices": [
            {
                "device_id": link.device_id,
                "device_name": link.device.name,
                "target_state": link.target_state,
            }
            for link in scene.devices
            if link.device.enabled
        ],
        "yamaha_actions": [
            {
                "amp_id": action.amp_id,
                "amp_name": action.amp.name,
                "power": action.power,
                "input": action.input,
                "volume": action.volume,
                "tuner_freq": action.tuner_freq,
            }
            for action in scene.yamaha_actions
        ],
        "mibox_actions": [
            {
                "mibox_id": action.mibox_id,
                "mibox_name": action.mibox.name,
                "power": action.power,
                "volume": action.volume,
            }
            for action in scene.mibox_actions
        ],
    }


def build_yamaha_payload(amp: YamahaAmp) -> dict:
    return {
        "id": amp.id,
        "name": amp.name,
        "ip_address": amp.ip_address,
        "port": amp.port,
        "last_power": amp.last_power,
        "last_volume": amp.last_volume,
        "last_volume_pct": yamaha_service._api_to_pct(amp.last_volume),
        "last_input": amp.last_input,
        "last_mute": amp.last_mute,
        "last_tuner_freq": getattr(amp, "last_tuner_freq", "100.0") or "100.0",
        "tuner_presets": getattr(amp, "tuner_presets", []) or [],
    }


def build_mibox_payload(device: MiBox) -> dict:
    return {
        "id": device.id,
        "name": device.name,
        "ip_address": device.ip_address,
        "port": device.port,
        "last_power": device.last_power,
        "last_volume": getattr(device, "last_volume", 7),
        "kind": device.kind,
        "volume_max": device.volume_max,
    }


def build_schedule_payload(schedule: Schedule) -> dict:
    return {
        "id": schedule.id,
        "name": schedule.name,
        "week_day": schedule.week_day,
        "start_type": getattr(schedule, "start_type", "time"),
        "start_time": schedule.start_time,
        "start_offset": getattr(schedule, "start_offset", 0),
        "stop_type": getattr(schedule, "stop_type", "time"),
        "stop_time": schedule.stop_time,
        "stop_offset": getattr(schedule, "stop_offset", 0),
        "start_action": getattr(schedule, "start_action", "on") or "on",
        "is_enabled": schedule.is_enabled,
        "room_id": schedule.room_id,
        "room_name": schedule.room.name if schedule.room else None,
        "devices": [
            {
                "device_id": link.device_id,
                "device_name": link.device.name,
                "target_brightness": link.target_brightness,
            }
            for link in schedule.devices
            if link.device.enabled
        ],
        "scenes": [
            {"scene_id": link.scene_id, "scene_name": link.scene.name}
            for link in schedule.scenes
        ],
        "yamaha_actions": [
            {
                "amp_id": action.amp_id,
                "amp_name": action.amp.name,
                "power": action.power,
                "input": action.input,
                "volume": action.volume,
                "tuner_freq": action.tuner_freq,
            }
            for action in schedule.yamaha_actions
        ],
        "mibox_actions": [
            {
                "mibox_id": action.mibox_id,
                "mibox_name": action.mibox.name,
                "power": action.power,
                "volume": action.volume,
            }
            for action in schedule.mibox_actions
        ],
    }


def build_log_payload(log: DeviceLog) -> dict:
    return {
        "id": log.id,
        "device_id": log.device_id,
        "device_name": log.device.name if log.device else "(usunięte)",
        "value": log.value,
        "source": log.source,
        "timestamp": log.timestamp.isoformat() + "Z",
    }


def build_dashboard_payload() -> dict:
    rooms = Room.query.order_by(Room.name.asc()).all()
    device_ids = set()
    for room in rooms:
        for d in room.devices:
            if d.enabled:
                device_ids.add(d.id)

    all_scenes = Scene.query.order_by(Scene.name.asc()).all()
    scenes = [s for s in all_scenes if any(link.device_id in device_ids for link in s.devices)] if device_ids else all_scenes

    all_groups = DeviceGroup.query.order_by(DeviceGroup.name.asc()).all()
    groups = [g for g in all_groups if any(m.device_id in device_ids for m in g.members)] if device_ids else all_groups

    schedules = Schedule.query.order_by(Schedule.name.asc()).all()

    all_automations = Automation.query.order_by(Automation.name.asc()).all()
    automations = [a for a in all_automations if a.trigger_device_id in device_ids] if device_ids else []

    logs = DeviceLog.query.filter(DeviceLog.device_id.in_(device_ids)).order_by(
        DeviceLog.timestamp.desc()
    ).limit(_get_config_int("dashboard_logs_limit", 12)).all() if device_ids else []
    amps = YamahaAmp.query.order_by(YamahaAmp.name.asc()).all()

    devices = [d for room in rooms for d in room.devices if d.enabled]
    active_lights = sum(1 for device in devices if device.type == "light" and device.last_state == "on")
    temperatures = [
        float(device.last_state)
        for device in devices
        if device.type == "temperature_sensor" and _is_float(device.last_state)
    ]

    miboxes = MiBox.query.order_by(MiBox.name.asc()).all()

    from ..models import Config as _Config
    yamaha_cfg = _Config.query.filter_by(key="yamaha_enabled").first()
    yamaha_enabled = (yamaha_cfg.value == "1") if yamaha_cfg else True

    mibox_cfg = _Config.query.filter_by(key="mibox_enabled").first()
    mibox_enabled = (mibox_cfg.value == "1") if mibox_cfg else True

    blebox_cfg = _Config.query.filter_by(key="blebox_enabled").first()
    blebox_enabled = (blebox_cfg.value == "1") if blebox_cfg else True

    yeelight_cfg = _Config.query.filter_by(key="yeelight_enabled").first()
    yeelight_enabled = (yeelight_cfg.value == "1") if yeelight_cfg else True

    fatek_plc_cfg = _Config.query.filter_by(key="fatek_plc_enabled").first()
    fatek_plc_enabled = (fatek_plc_cfg.value == "1") if fatek_plc_cfg else True

    home_name_cfg       = _Config.query.filter_by(key="home_name").first()
    home_country_cfg    = _Config.query.filter_by(key="home_country").first()
    home_city_cfg       = _Config.query.filter_by(key="home_city").first()
    home_postal_cfg     = _Config.query.filter_by(key="home_postal_code").first()
    home_street_cfg     = _Config.query.filter_by(key="home_street").first()
    home_house_cfg      = _Config.query.filter_by(key="home_house_number").first()
    home_apt_cfg        = _Config.query.filter_by(key="home_apartment").first()

    def _cfg_val(cfg): return (cfg.value or "").strip() if cfg else ""

    # Złóż adres do wyświetlenia na kliencie
    street_part = " ".join(p for p in [_cfg_val(home_street_cfg), _cfg_val(home_house_cfg)] if p)
    if street_part and _cfg_val(home_apt_cfg):
        street_part = f"{street_part}/{_cfg_val(home_apt_cfg)}"
    _home_address_parts = [p for p in [
        street_part or None,
        _cfg_val(home_postal_cfg) or None,
        _cfg_val(home_city_cfg) or None,
        _cfg_val(home_country_cfg) or None,
    ] if p]
    _home_address_display = ", ".join(_home_address_parts)

    brand_flags = {
        "blebox_enabled": blebox_enabled,
        "yeelight_enabled": yeelight_enabled,
        "fatek_plc_enabled": fatek_plc_enabled,
    }

    from .weather import get_weather, get_cached_weather
    # Pobierz pogodę z cache lub sciągnij świeże dane jeśli cache pusty
    weather = get_cached_weather()
    if weather is None and _home_address_display:
        weather = get_weather(_home_address_display)

    room_payloads = [build_room_payload(room, brand_flags) for room in rooms]
    room_payloads = [r for r in room_payloads if r["devices"]]

    return {
        "home": {
            "name": _cfg_val(home_name_cfg) or "PyHome",
            "address": _home_address_display,
        },
        "rooms": room_payloads,
        "scenes": [build_scene_payload(scene) for scene in scenes],
        "groups": [build_group_payload(group) for group in groups],
        "schedules": [build_schedule_payload(schedule) for schedule in schedules],
        "logs": [build_log_payload(log) for log in logs],
        "amplifier": [build_yamaha_payload(amp) for amp in amps],
        "miboxes": [build_mibox_payload(m) for m in miboxes],
        "automations": [build_automation_payload(a) for a in automations],
        "yamaha_enabled": yamaha_enabled,
        "mibox_enabled": mibox_enabled,
        "blebox_enabled": blebox_enabled,
        "yeelight_enabled": yeelight_enabled,
        "fatek_plc_enabled": fatek_plc_enabled,
        "weather": weather,
        "stats": {
            "rooms": len(room_payloads),
            "rooms_total": len(rooms),
            "rooms_with_on": sum(
                1 for rp in room_payloads
                if any(d["last_state"] == "on" for d in rp["devices"])
            ),
            "devices": len(devices) + len(amps) + len(miboxes),
            "devices_on": (
                sum(1 for d in devices if d.last_state == "on")
                + sum(1 for a in amps if a.last_power == "on")
                + sum(1 for m in miboxes if m.last_power == "on")
            ),
            "active_lights": active_lights,
            "lights_available": sum(1 for d in devices if d.type == "light"),
            "average_temperature": round(sum(temperatures) / len(temperatures), 1) if temperatures else None,
        },
        "connection_mode": current_app.config["DEVICE_BRIDGE_MODE"],
        "generated_at": datetime.utcnow().isoformat() + "Z",
    }


def create_device_log(device: Device, value: str, source: str = "system") -> DeviceLog | None:
    """Zapisuje wpis w DeviceLog — pomija czujniki temperatury (mają własną tabelę Temperature),
    chyba że value zaczyna się od 'error:' (awaria komunikacji).
    """
    if device.type == "temperature_sensor" and not str(value).startswith("error:"):
        return None
    log = DeviceLog(device_id=device.id, value=str(value), source=source)
    db.session.add(log)
    return log


def create_device_error_log(device: Device, error_msg: str, source: str = "system") -> DeviceLog:
    """Zawsze zapisuje błąd komunikacji jako DeviceLog (niezależnie od typu urządzenia)."""
    value = f"error:{error_msg[:100]}"
    log = DeviceLog(device_id=device.id, value=value, source=source)
    db.session.add(log)
    current_app.logger.error(
        "[DeviceError] '%s' | source=%s | %s", device.name, source, error_msg
    )
    return log


def control_device(device: Device, action: str, value: str | None = None, source: str = "client") -> Device:
    if not getattr(device, "enabled", True):
        raise ValueError(f"Urządzenie '{device.name}' jest wyłączone (tryb serwisowy). Odblokuj je w panelu administracyjnym.")
    target_state = resolve_target_state(device, action, value)
    mode = current_app.config["DEVICE_BRIDGE_MODE"]
    target_brightness = _extract_target_brightness(target_state)
    prev_state = device.last_state

    if mode == "live" and device.type not in ("temperature_sensor",):
        try:
            target_state = _write_live_state(device, target_state)
        except (RuntimeError, ValueError) as exc:
            create_device_error_log(device, str(exc), source=source)
            db.session.commit()
            raise
        _sync_live_device_meta(device)

    if target_brightness is not None:
        device.last_state = "on"
        meta = dict(device.meta or {})
        if prev_state != "on":
            meta["auto_off_turned_on"] = datetime.utcnow().isoformat()
        meta["brightness"] = target_brightness
        device.meta = meta
        create_device_log(device, f"brightness:{target_brightness}", source=source)
        current_app.logger.info(
            "[StateChange] '%s' brightness=%d | prev=%s | source=%s",
            device.name, target_brightness, prev_state, source,
        )
    else:
        device.last_state = target_state
        meta = dict(device.meta or {})
        if target_state == "on" and prev_state != "on":
            meta["auto_off_turned_on"] = datetime.utcnow().isoformat()
            device.meta = meta
        elif target_state in ("off", "standby") and prev_state == "on":
            meta.pop("auto_off_turned_on", None)
            device.meta = meta
        create_device_log(device, target_state, source=source)
        if target_state != prev_state:
            current_app.logger.info(
                "[StateChange] '%s' %s -> %s | source=%s",
                device.name, prev_state, target_state, source,
            )
    db.session.commit()
    emit_device_update(device)
    # Sprawdź automatyzacje wyzwalane zmianą stanu tego urządzenia
    evaluate_automations_for_device(device)
    return device


def _update_auto_off_timestamp(device: Device, prev_state: str) -> bool:
    """Ustawia lub usuwa auto_off_turned_on gdy stan urządzenia zmienił się zewnętrznie.
    Zwraca True jeśli meta zostało zmienione."""
    meta = dict(device.meta or {})
    new_state = device.last_state
    changed = False
    if new_state == "on" and prev_state != "on" and meta.get("auto_off_enabled") and meta.get("auto_off_minutes", 0):
        meta["auto_off_turned_on"] = datetime.utcnow().isoformat()
        device.meta = meta
        changed = True
    elif new_state in ("off", "standby") and prev_state == "on":
        if "auto_off_turned_on" in meta:
            meta.pop("auto_off_turned_on", None)
            device.meta = meta
            changed = True
    return changed


def refresh_device(device: Device, source: str = "refresh") -> Device:
    if current_app.config["DEVICE_BRIDGE_MODE"] != "live":
        if device.type == "temperature_sensor" and _is_float(device.last_state):
            return device
        return device

    prev_state = device.last_state
    try:
        device.last_state = _read_live_state(device)
    except (RuntimeError, ValueError) as exc:
        create_device_error_log(device, str(exc), source=source)
        db.session.commit()
        raise
    _sync_live_device_meta(device)
    _update_auto_off_timestamp(device, prev_state)
    # DeviceLog tylko przy zmianie stanu (nie temp — te mają tabelę Temperature)
    if device.last_state != prev_state:
        create_device_log(device, device.last_state, source=source)
        current_app.logger.info(
            "[StateChange] '%s' %s -> %s | source=%s",
            device.name, prev_state, device.last_state, source,
        )
    db.session.commit()
    emit_device_update(device)
    return device


def sync_live_device_states() -> dict:
    """Synchronize switchable device states from real hardware in best-effort mode."""
    mode = current_app.config["DEVICE_BRIDGE_MODE"]
    if mode != "live":
        return {
            "mode": mode,
            "polled": 0,
            "updated": 0,
            "updated_devices": [],
            "failed": [],
            "generated_at": datetime.utcnow().isoformat() + "Z",
            "stats": build_dashboard_payload()["stats"],
        }

    devices = Device.query.filter(Device.type.notin_(("temperature_sensor", "analog_sensor"))).all()
    updated_devices: list[Device] = []
    failures: list[dict] = []

    # Pre-fetch stanów wszystkich urządzeń równolegle:
    #  • BleBox (HTTP)      → aiohttp (true async I/O)
    #  • Yeelight, Modbus TCP, inne → asyncio.run_in_executor (pula wątków)
    from .async_poller import fetch_all_states
    # Timeout pollingu pochodzi z DB (konfigurowalny przez UI), krótszy niż BLEBOX_TIMEOUT —
    # dzięki temu cykle pollingu nie nachodzą na siebie przy niedostępnych urządzeniach.
    _poll_timeout = float(_get_config_int("device_poll_timeout", 0) or 0) or \
        current_app.config.get("DEVICE_POLL_TIMEOUT", 1.5)
    _modbus_timeout = current_app.config.get("MODBUS_TIMEOUT", 2.5)
    # Klienci pre-zbudowani raz — ich metody mogą być wywołane z wątków executora
    # bez konieczności posiadania Flask app context.
    _blebox_cl = BleBoxClient(timeout=_poll_timeout)
    _yeelight_cl = YeelightClient(timeout=_poll_timeout)
    _modbus_cl = ModbusTcpClient(timeout=min(_poll_timeout, _modbus_timeout))
    _enabled = [d for d in devices if getattr(d, "enabled", True)]
    _http_devices = [
        d for d in _enabled
        if not is_yeelight_device(d)
        and _normalize_protocol(d.protocol) not in ("modbus_tcp",)
    ]
    _sync_pairs = (
        [(d, _yeelight_cl.read_status) for d in _enabled if is_yeelight_device(d)]
        + [(d, _modbus_cl.read_state) for d in _enabled
           if _normalize_protocol(d.protocol) == "modbus_tcp"]
    )
    _async_states: dict = fetch_all_states(_http_devices, _sync_pairs, _poll_timeout)

    for device in devices:
        try:
            state_changed = False
            meta_changed = False

            # Pomijaj urządzenia wyłączone (tryb serwisowy)
            if not getattr(device, "enabled", True):
                continue

            prev_state = device.last_state
            live_brightness: int | None = None

            # Użyj pre-fetched wyniku (async); fallback na sync jeśli brak
            if device.id in _async_states:
                _raw = _async_states[device.id]
                if isinstance(_raw, Exception):
                    raise RuntimeError(str(_raw)) from _raw
                if is_yeelight_device(device):
                    live_state = str(_raw["power"])
                    live_brightness = int(_raw["brightness"])
                else:
                    live_state = _raw
            else:
                if is_yeelight_device(device):
                    _status = _yeelight_cl.read_status(device)
                    live_state = str(_status["power"])
                    live_brightness = int(_status["brightness"])
                else:
                    live_state = _read_live_state(device)

            # Podwójne sprawdzenie przed zaakceptowaniem zmiany stanu
            # (chroni przed fałszywymi odczytami przy chwilowym glitchu sprzętu)
            if live_state != device.last_state:
                if live_state in ("off", "standby") and device.last_state == "on":
                    confirm = (_yeelight_cl.read_state(device) if is_yeelight_device(device)
                               else _read_live_state(device))
                    if confirm not in ("off", "standby"):
                        live_state = confirm
                elif live_state == "on" and device.last_state in ("off", "standby"):
                    confirm = (_yeelight_cl.read_state(device) if is_yeelight_device(device)
                               else _read_live_state(device))
                    if confirm != "on":
                        live_state = confirm
                if live_state != device.last_state:
                    device.last_state = live_state
                    state_changed = True

            # Zmiana jasności (tylko Yeelight)
            if live_brightness is not None:
                current_brightness = _get_device_brightness(device)
                if live_brightness != current_brightness:
                    device.meta = {
                        **(device.meta or {}),
                        "brightness": live_brightness,
                    }
                    meta_changed = True

            if state_changed:
                if _update_auto_off_timestamp(device, prev_state):
                    meta_changed = True
                # Zmiana stanu z zewnątrz (fizyczny przełącznik / inna aplikacja)
                create_device_log(device, device.last_state, source="poller:external")
                current_app.logger.info(
                    "[StateChange] '%s' %s -> %s | source=poller:external",
                    device.name, prev_state, device.last_state,
                )

            if state_changed or meta_changed:
                updated_devices.append(device)
        except (RuntimeError, ValueError) as exc:
            failures.append(
                {
                    "device_id": device.id,
                    "device_name": device.name,
                    "error": str(exc),
                }
            )
            current_app.logger.warning(
                "[Poller] Błąd odczytu '%s': %s", device.name, exc
            )

    if updated_devices:
        db.session.commit()
        for device in updated_devices:
            socketio.emit("device:update", build_device_payload(device))
            # Gdy urządzenie zmieniło stan zewnętrznie (włącznik, inna apka),
            # sprawdź i odpal powiązane automatyzacje.
            evaluate_automations_for_device(device)
        socketio.emit("dashboard:stats", build_dashboard_payload()["stats"])

    return {
        "mode": mode,
        "polled": len(devices),
        "updated": len(updated_devices),
        "updated_devices": [build_device_payload(device) for device in updated_devices],
        "failed": failures,
        "generated_at": datetime.utcnow().isoformat() + "Z",
        "stats": build_dashboard_payload()["stats"],
    }


def _execute_yamaha_actions(actions, source: str) -> list:
    """Wykonuje akcje Yamaha (zasilanie, wejście, głośność) i zwraca listę błędów."""
    failures = []
    for action in actions:
        amp = action.amp
        try:
            import time
            mode = current_app.config.get("DEVICE_BRIDGE_MODE", "mock")
            if mode == "live":
                if action.power == "on":
                    # Ustaw głośność PRZED włączeniem – amp w network standby akceptuje HTTP.
                    # Dzięki temu uruchamia się już z właściwą głośnością, a nie ostatnią zapisaną.
                    if action.volume is not None:
                        try:
                            yamaha_service.set_volume(amp, yamaha_service._api_to_pct(action.volume))
                        except Exception:
                            pass  # amp może być w głębokim standby bez sieci – ignoruj
                    yamaha_service.set_power(amp, "on")
                    time.sleep(3.0)  # poczekaj na pełną gotowość amplitunera po włączeniu
                    # Wymuś głośność ponownie po boot + wycisz na czas przełączania wejścia
                    yamaha_service.set_mute(amp, True)
                    if action.volume is not None:
                        yamaha_service.set_volume(amp, yamaha_service._api_to_pct(action.volume))
                    if action.input:
                        yamaha_service.set_input(amp, action.input)
                        if action.input == "TUNER" and getattr(action, "tuner_freq", None):
                            time.sleep(1.5)  # poczekaj na przełączenie wejścia TUNER
                            yamaha_service.set_tuner_freq(amp, action.tuner_freq)
                    yamaha_service.set_mute(amp, False)
                else:
                    yamaha_service.set_power(amp, "standby")
            # Aktualizuj last_* w bazie niezależnie od trybu
            amp.last_power = action.power
            if action.input:
                amp.last_input = action.input
                if action.input == "TUNER" and getattr(action, "tuner_freq", None):
                    amp.last_tuner_freq = str(action.tuner_freq)
            if action.volume is not None:
                amp.last_volume = action.volume
            db.session.commit()
            socketio.emit("yamaha:update", build_yamaha_payload(amp))
        except Exception as exc:
            current_app.logger.warning("[Yamaha] Błąd wykonania akcji dla %s: %s", amp.name, exc)
            failures.append({"amp_id": amp.id, "amp_name": amp.name, "error": str(exc)})
    return failures


def _execute_mibox_actions(actions, source: str) -> list:
    """Wykonuje akcje MiBox (zasilanie, głośność) i zwraca listę błędów."""
    from . import mibox as mibox_service
    failures = []
    for action in actions:
        device = action.mibox
        try:
            mode = current_app.config.get("DEVICE_BRIDGE_MODE", "mock")
            if mode == "live":
                if action.power == "on":
                    mibox_service.turn_on(device)
                    if action.volume is not None:
                        import time
                        time.sleep(1.5)
                        mibox_service.set_volume(device, action.volume)
                else:
                    mibox_service.turn_off(device)
            device.last_power = action.power
            if action.volume is not None:
                device.last_volume = action.volume
            db.session.commit()
            socketio.emit("mibox:update", build_mibox_payload(device))
        except Exception as exc:
            current_app.logger.warning("[MiBox] Błąd wykonania akcji dla %s: %s", device.name, exc)
            failures.append({"mibox_id": device.id, "mibox_name": device.name, "error": str(exc)})
    return failures


def activate_scene(
    scene: Scene, source: str = "scene", override_state: str | None = None) -> dict:
    failures = []
    executed = 0

    for link in scene.devices:
        target_state = override_state or link.target_state
        if link.device.type == "temperature_sensor":
            continue
        if not link.device.enabled:
            continue

        executed += 1
        try:
            control_device(link.device, "set_state", target_state, source=source)
        except (RuntimeError, ValueError) as exc:
            failures.append(
                {
                    "device_id": link.device.id,
                    "device_name": link.device.name,
                    "error": str(exc),
                }
            )

    yamaha_failures = _execute_yamaha_actions(scene.yamaha_actions, source=source)
    failures.extend(yamaha_failures)
    mibox_failures = _execute_mibox_actions(scene.mibox_actions, source=source)
    failures.extend(mibox_failures)

    return {
        "executed_devices": executed,
        "failed_devices": failures,
        "failed_count": len(failures),
    }


def emit_device_update(device: Device) -> None:
    socketio.emit("device:update", build_device_payload(device))
    socketio.emit("log:created", build_log_payload(device.logs[0]))
    socketio.emit("dashboard:stats", build_dashboard_payload()["stats"])


def resolve_target_state(device: Device, action: str, value: str | None) -> str:
    if device.type in ("temperature_sensor", "analog_sensor") and action not in ("refresh", "set_state"):
        raise ValueError("Czujnik nie obsługuje tego typu sterowania")

    if action in {"set_brightness", "dim_up", "dim_down"}:
        current_brightness = _get_device_brightness(device)
        if action == "set_brightness":
            if value is None:
                raise ValueError("Akcja set_brightness wymaga wartości")
            try:
                requested = int(str(value).strip())
            except ValueError as exc:
                raise ValueError("Nieprawidłowa wartość jasności") from exc
            brightness = max(1, min(100, requested))
            return f"brightness:{brightness}"

        step = 10
        if value is not None:
            try:
                step = max(1, min(100, int(str(value).strip())))
            except ValueError:
                step = 10

        if action == "dim_up":
            brightness = min(100, current_brightness + step)
        else:
            brightness = max(1, current_brightness - step)
        return f"brightness:{brightness}"

    if action == "toggle":
        return "off" if device.last_state == "on" else "on"
    if action in {"turn_on", "on"}:
        return "on"
    if action in {"turn_off", "off"}:
        return "off"
    if action == "set_state" and value is not None:
        return str(value)
    if action == "refresh":
        return device.last_state
    raise ValueError(f"Nieobsługiwana akcja: {action}")


def _is_float(value: str) -> bool:
    try:
        float(value)
    except (TypeError, ValueError):
        return False
    return True


def _read_live_state(device: Device) -> str:
    if is_yeelight_device(device):
        return get_yeelight_client().read_state(device)

    protocol = _normalize_protocol(device.protocol)
    if protocol == "modbus_tcp":
        return get_modbus_client().read_state(device)
    return get_blebox_client().read_state(device)


def _write_live_state(device: Device, target_state: str) -> str:
    if is_yeelight_device(device):
        return get_yeelight_client().write_state(device, target_state)

    protocol = _normalize_protocol(device.protocol)
    if protocol == "modbus_tcp":
        return get_modbus_client().write_state(device, target_state)
    return get_blebox_client().write_state(device, target_state)


def _normalize_protocol(raw_value: str | None) -> str:
    return (raw_value or "rest_http").strip().lower().replace(" ", "_")


def _sync_live_device_meta(device: Device) -> None:
    if not is_yeelight_device(device):
        return

    status = get_yeelight_client().read_status(device)
    device.last_state = str(status["power"])
    device.meta = {
        **(device.meta or {}),
        "brightness": int(status["brightness"]),
    }


def _extract_target_brightness(target_state: str) -> int | None:
    value = str(target_state).strip().lower()
    if not value.startswith("brightness:"):
        return None
    try:
        brightness = int(value.split(":", 1)[1])
    except (IndexError, ValueError):
        return None
    return max(1, min(100, brightness))


def _get_device_brightness(device: Device) -> int:
    meta_value = (device.meta or {}).get("brightness")
    try:
        parsed = int(str(meta_value).strip())
    except (TypeError, ValueError):
        return 50
    return max(1, min(100, parsed))


# ============================================================
# Automatyzacje (Akcje warunkowe) — payload + silnik ewaluacji
# ============================================================

def build_automation_payload(auto: Automation) -> dict:
    return {
        "id": auto.id,
        "name": auto.name,
        "is_enabled": auto.is_enabled,
        "is_active": auto.is_active,
        "trigger_type": auto.trigger_type,
        "trigger_device_id": auto.trigger_device_id,
        "trigger_device_name": auto.trigger_device.name if auto.trigger_device else None,
        "trigger_value": auto.trigger_value,
        "start_delay": auto.start_delay or 0,
        "stop_delay": auto.stop_delay or 0,
        "last_triggered_at": (auto.last_triggered_at.isoformat() + "Z") if auto.last_triggered_at else None,
        "actions": [
            {
                "device_id": a.device_id,
                "device_name": a.device.name if a.device else None,
                "target_state": a.target_state,
            }
            for a in auto.actions
            if a.device and a.device.enabled
        ],
    }


# Domyślny cooldown dla wyzwalaczy temperaturowych (fallback gdy brak wpisu w Config)
_TEMP_TRIGGER_COOLDOWN_DEFAULT = 300
# Domyślny cooldown dla wyzwalaczy miernikowych (fallback gdy brak wpisu w Config)
_METER_TRIGGER_COOLDOWN_DEFAULT = 30


def _get_temp_cooldown() -> int:
    return _get_config_int("automation_temp_cooldown", _TEMP_TRIGGER_COOLDOWN_DEFAULT)


def _get_meter_cooldown() -> int:
    return _get_config_int("automation_meter_cooldown", _METER_TRIGGER_COOLDOWN_DEFAULT)


def evaluate_automations_for_device(device: Device) -> None:
    """Sprawdza i wykonuje automatyzacje wyzwalane przez zmianę stanu danego urządzenia."""
    automations = Automation.query.filter_by(is_enabled=True, trigger_device_id=device.id).all()
    if not automations:
        return

    for auto in automations:
        if _should_fire(auto, device):
            _fire_automation(auto)
        elif _should_stop_device(auto, device) and auto.is_active and (auto.stop_delay or 0) > 0:
            _schedule_reverse(auto)


def evaluate_automations_for_temperature(device: Device, temperature: float) -> None:
    """Sprawdza i wykonuje automatyzacje wyzwalane przez zmianę temperatury lub wartości miernika."""
    automations = Automation.query.filter(
        Automation.is_enabled == True,
        Automation.trigger_device_id == device.id,
        Automation.trigger_type.in_(["temp_above", "temp_below", "meter_above", "meter_below"]),
    ).all()
    if not automations:
        return

    for auto in automations:
        if _should_fire_temperature(auto, temperature):
            is_meter = auto.trigger_type in ("meter_above", "meter_below")
            typ_pl = "powyżej" if auto.trigger_type in ("temp_above", "meter_above") else "poniżej"
            unit_label = (device.meta or {}).get("value_unit", "°C" if not is_meter else "") if not is_meter else (device.meta or {}).get("value_unit", "")
            trigger_desc = f"czujnik '{device.name}' = {temperature:.1f}{unit_label} (próg: {typ_pl} {auto.trigger_value or 0:.1f})"
            current_app.logger.info("[Akcja] Wyzwolono '%s': %s", auto.name, trigger_desc)
            comm_logger.log_auto_trigger(auto.name, trigger_desc)
            _fire_automation(auto)
        elif _should_stop_temperature(auto, temperature) and auto.is_active and (auto.stop_delay or 0) > 0:
            current_app.logger.info("[Akcja] Koniec wyzwolenia '%s': wartość=%s wróciła poza próg", auto.name, temperature)
            _schedule_reverse(auto)


def _should_fire(auto: Automation, device: Device) -> bool:
    """Sprawdza czy automatyzacja powinna się wyzwolić na podstawie stanu urządzenia."""
    if auto.trigger_type == "device_on" and device.last_state == "on":
        return True
    if auto.trigger_type == "device_off" and device.last_state == "off":
        return True
    return False


def _should_stop_device(auto: Automation, device: Device) -> bool:
    """Sprawdza czy warunek wyzwolenia się zakończył (urządzenie zmieniło stan na przeciwny)."""
    if auto.trigger_type == "device_on" and device.last_state == "off":
        return True
    if auto.trigger_type == "device_off" and device.last_state == "on":
        return True
    return False


def _should_stop_temperature(auto: Automation, temperature: float) -> bool:
    """Sprawdza czy warunek temperaturowy/miernikowy odwrócił się (wartość wróciła za próg)."""
    if auto.trigger_value is None:
        return False
    if auto.trigger_type in ("temp_above", "meter_above") and temperature <= auto.trigger_value:
        return True
    if auto.trigger_type in ("temp_below", "meter_below") and temperature >= auto.trigger_value:
        return True
    return False


def _should_fire_temperature(auto: Automation, temperature: float) -> bool:
    """Sprawdza czy automatyzacja temperaturowa/miernikowa powinna się wyzwolić (z cooldownem)."""
    if auto.trigger_value is None:
        return False

    # Wybierz właściwy cooldown: miernik lub temperatura
    is_meter = auto.trigger_type in ("meter_above", "meter_below")
    cooldown = _get_meter_cooldown() if is_meter else _get_temp_cooldown()

    if auto.last_triggered_at:
        elapsed = (datetime.utcnow() - auto.last_triggered_at).total_seconds()
        if elapsed < cooldown:
            comm_logger.log_auto_cooldown(auto.name, elapsed, cooldown)
            return False

    if auto.trigger_type in ("temp_above", "meter_above") and temperature > auto.trigger_value:
        return True
    if auto.trigger_type in ("temp_below", "meter_below") and temperature < auto.trigger_value:
        return True
    return False


def _fire_automation(auto: Automation) -> None:
    """Wykonuje wszystkie akcje danej automatyzacji (z opcjonalnym opóźnieniem startu)."""
    actions_snapshot = [
        {
            "id": a.id,
            "device_id": a.device_id,
            "target_state": a.target_state,
        }
        for a in auto.actions
    ]
    auto_name = auto.name
    start_delay = auto.start_delay or 0

    auto.last_triggered_at = datetime.utcnow()
    auto.is_active = True
    db.session.commit()

    app = current_app._get_current_object()

    def _execute_actions():
        with app.app_context():
            for snap in actions_snapshot:
                target_device = Device.query.get(snap["device_id"])
                if not target_device:
                    reason = f"brak urządzenia docelowego (device_id={snap['device_id']})"
                    app.logger.warning("[Akcja] '%s' → pomijam akcję id=%s: %s", auto_name, snap["id"], reason)
                    comm_logger.log_auto_action_skip(auto_name, snap["id"], reason)
                    continue
                if not target_device.enabled:
                    reason = f"urządzenie docelowe '{target_device.name}' jest nieaktywne (enabled=False)"
                    app.logger.info("[Akcja] '%s' → pomijam akcję id=%s: %s", auto_name, snap["id"], reason)
                    comm_logger.log_auto_action_skip(auto_name, snap["id"], reason)
                    continue
                if target_device.type in ("temperature_sensor", "analog_sensor"):
                    reason = f"urządzenie docelowe '{target_device.name}' to czujnik (typ={target_device.type})"
                    app.logger.info("[Akcja] '%s' → pomijam akcję id=%s: %s", auto_name, snap["id"], reason)
                    comm_logger.log_auto_action_skip(auto_name, snap["id"], reason)
                    continue
                app.logger.info(
                    "[Akcja] '%s' → wykonywanie akcji id=%s: urządzenie '%s' (id=%s) -> %s",
                    auto_name, snap["id"], target_device.name, target_device.id, snap["target_state"],
                )
                try:
                    control_device(target_device, "set_state", snap["target_state"], source="automation")
                    app.logger.info(
                        "[Akcja] '%s' → OK akcja id=%s: urządzenie '%s' ustawione na '%s'",
                        auto_name, snap["id"], target_device.name, snap["target_state"],
                    )
                    comm_logger.log_auto_action_ok(auto_name, snap["id"], target_device.name, snap["target_state"])
                except Exception as exc:
                    app.logger.warning(
                        "[Akcja] '%s' → BŁĄD akcji id=%s urządzenia '%s': %s",
                        auto_name, snap["id"], target_device.name, exc,
                    )
                    comm_logger.log_auto_action_err(auto_name, snap["id"], target_device.name, exc)

    if start_delay > 0:
        app.logger.info("[Akcja] '%s' → zaplanowano start za %ss", auto_name, start_delay)
        t = threading.Timer(start_delay, _execute_actions)
        t.daemon = True
        t.start()
    else:
        _execute_actions()


def _schedule_reverse(auto: Automation) -> None:
    """Planuje odwrócenie akcji po stop_delay sekundach od zakończenia wyzwalacza."""
    stop_delay = auto.stop_delay or 0
    if stop_delay == 0:
        return

    actions_snapshot = [
        {
            "id": a.id,
            "device_id": a.device_id,
            "target_state": "off" if a.target_state == "on" else ("on" if a.target_state == "off" else "off"),
        }
        for a in auto.actions
    ]
    auto_name = auto.name

    # Oznacz jako nieaktywne natychmiast — zapobiega wielokrotnemu planowaniu odwrócenia
    auto.is_active = False
    db.session.commit()

    app = current_app._get_current_object()

    def _run_reverse():
        with app.app_context():
            for snap in actions_snapshot:
                target_device = Device.query.get(snap["device_id"])
                if not target_device:
                    continue
                if target_device.type in ("temperature_sensor", "analog_sensor"):
                    continue
                app.logger.info(
                    "[Akcja-Stop] '%s' → zatrzymanie: urządzenie '%s' -> %s",
                    auto_name, target_device.name, snap["target_state"],
                )
                try:
                    control_device(target_device, "set_state", snap["target_state"], source="automation_stop")
                    comm_logger.log_auto_action_ok(auto_name, snap["id"], target_device.name, snap["target_state"])
                except Exception as exc:
                    app.logger.warning("[Akcja-Stop] '%s' → BŁĄD urządzenia '%s': %s", auto_name, target_device.name, exc)

    app.logger.info("[Akcja] '%s' → zaplanowano stop za %ss (koniec wyzwalacza)", auto_name, stop_delay)
    t = threading.Timer(stop_delay, _run_reverse)
    t.daemon = True
    t.start()
