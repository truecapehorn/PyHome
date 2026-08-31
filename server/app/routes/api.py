from __future__ import annotations

import io
import os
import uuid

from flask import Blueprint, abort, current_app, jsonify, request, send_file
from werkzeug.utils import secure_filename

from ..models import Automation, AutomationAction, Device, DeviceGroup, DeviceGroupMember, DeviceLog, HomeEvent, HomeEventAttachment, MiBox, Room, Scene, SceneDevice, SceneMiboxAction, SceneYamahaAction, Schedule, ScheduleDevice, ScheduleMiboxAction, ScheduleScene, ScheduleYamahaAction, Temperature, User, YamahaAmp
from ..extensions import db
from ..config import ALLOWED_ATTACHMENT_EXTENSIONS
from ..services.device_service import (
    activate_scene,
    build_automation_payload,
    build_dashboard_payload,
    build_device_payload,
    build_group_payload,
    build_log_payload,
    build_mibox_payload,
    build_scene_payload,
    build_schedule_payload,
    build_yamaha_payload,
    control_device,
    evaluate_automations_for_temperature,
    refresh_device,
    sync_live_device_states,
)
from ..services import yamaha as yamaha_service
from ..services import mibox as mibox_service
from ..services import weather as weather_service


api_bp = Blueprint("api", __name__, url_prefix="/api")


def _is_valid_target_state(state: str) -> bool:
    """Czy target_state jest poprawny: 'on', 'off' lub 'brightness:N'."""
    if state in {"on", "off"}:
        return True
    if state.startswith("brightness:"):
        try:
            val = int(state.split(":", 1)[1])
            return 1 <= val <= 100
        except (IndexError, ValueError):
            return False
    return False


@api_bp.before_request
def validate_api_key():
    if request.method == "OPTIONS":
        return None
    if request.endpoint in {"api.health", "api.version", "api.export_devices", "api.import_devices", "api.client_login", "api.client_change_password"}:
        return None

    received_key = request.headers.get("X-API-Key")
    if received_key != current_app.config["API_KEY"]:
        abort(401, description="Brak poprawnego klucza API")
    return None


# ============================================================
# Autoryzacja klienta
# ============================================================

@api_bp.post("/auth/login")
def client_login():
    """Logowanie klienta — zwraca dane użytkownika po weryfikacji hasła."""
    data = request.get_json(silent=True) or {}
    username = data.get("username", "").strip()
    password = data.get("password", "")
    if not username or not password:
        return jsonify({"error": "Nazwa użytkownika i hasło są wymagane."}), 400
    user = User.query.filter_by(username=username).first()
    if not user or not user.check_password(password):
        return jsonify({"error": "Nieprawidłowa nazwa użytkownika lub hasło."}), 401
    return jsonify({
        "id": user.id,
        "username": user.username,
        "role": user.role,
        "email": user.email,
        "permissions": user.get_permissions(),
        "api_key": current_app.config["API_KEY"],
    })


@api_bp.post("/auth/change-password")
def client_change_password():
    """Zmiana hasła z poziomu klienta."""
    data = request.get_json(silent=True) or {}
    username = data.get("username", "").strip()
    current_pw = data.get("current_password", "")
    new_pw = data.get("new_password", "")
    if not username or not current_pw or not new_pw:
        return jsonify({"error": "Wszystkie pola są wymagane."}), 400
    user = User.query.filter_by(username=username).first()
    if not user or not user.check_password(current_pw):
        return jsonify({"error": "Nieprawidłowe dane uwierzytelniające."}), 401
    if len(new_pw) < 4:
        return jsonify({"error": "Nowe hasło musi mieć co najmniej 4 znaki."}), 400
    user.set_password(new_pw)
    db.session.commit()
    return jsonify({"status": "ok", "message": "Hasło zostało zmienione."})


@api_bp.get("/health")
def health():
    return jsonify({"status": "ok", "mode": current_app.config["DEVICE_BRIDGE_MODE"]})


@api_bp.get("/version")
def version():
    """Zwraca wersję aplikacji (datę ostatniej zmiany) — nie wymaga autoryzacji."""
    return jsonify({"version": current_app.config.get("LAST_CHANGE_DATE", "n/d")})


@api_bp.get("/weather")
def get_weather():
    """Zwraca dane pogodowe z cache."""
    data = weather_service.get_cached_weather()
    if data is None:
        return jsonify({"error": "Brak danych pogodowych."}), 503
    return jsonify(data)


@api_bp.get("/bootstrap")
def bootstrap():
    return jsonify(build_dashboard_payload())


@api_bp.get("/rooms")
def rooms():
    payload = build_dashboard_payload()
    return jsonify(payload["rooms"])


@api_bp.get("/devices")
def devices():
    records = Device.query.order_by(Device.name.asc()).all()
    return jsonify([build_device_payload(record) for record in records])


@api_bp.post("/devices/sync-states")
def sync_states():
    return jsonify(sync_live_device_states())


@api_bp.get("/device/<int:device_id>")
def get_device(device_id: int):
    device = Device.query.get_or_404(device_id)
    return jsonify(build_device_payload(device))


@api_bp.post("/device/<int:device_id>/control")
def post_device_control(device_id: int):
    device = Device.query.get_or_404(device_id)
    payload = request.get_json(silent=True) or {}
    action = payload.get("action", "toggle")
    value = payload.get("value")

    try:
        if action == "refresh":
            refresh_device(device)
        else:
            control_device(device, action, value)
    except (RuntimeError, ValueError) as exc:
        return jsonify({"error": str(exc), "device_id": device.id, "device_name": device.name}), 502

    return jsonify(build_device_payload(device))


@api_bp.patch("/device/<int:device_id>/timer")
def patch_device_timer(device_id: int):
    """Zapisuje ustawienia auto-wyłączenia (timer) dla urządzenia."""
    device = Device.query.get_or_404(device_id)
    payload = request.get_json(silent=True) or {}
    meta = dict(device.meta or {})

    minutes = payload.get("auto_off_minutes")
    if minutes is not None:
        try:
            meta["auto_off_minutes"] = max(0, int(minutes))
        except (TypeError, ValueError):
            return jsonify({"error": "Nieprawidłowa wartość minut."}), 400

    enabled = payload.get("auto_off_enabled")
    if enabled is not None:
        meta["auto_off_enabled"] = bool(enabled)

    device.meta = meta
    db.session.commit()
    return jsonify(build_device_payload(device))


@api_bp.post("/device/<int:device_id>/temperature")
def post_device_temperature(device_id: int):
    device = Device.query.get_or_404(device_id)
    payload = request.get_json(silent=True) or {}
    value = payload.get("value")
    unit = payload.get("unit", "C")
    if value is None:
        return jsonify({"error": "Brak wartości temperatury."}), 400
    try:
        value = float(value)
    except (TypeError, ValueError):
        return jsonify({"error": "Nieprawidłowa wartość temperatury."}), 400
    from ..models import Temperature
    temp = Temperature(device_id=device.id, value=value, unit=unit)
    from ..extensions import db
    db.session.add(temp)
    db.session.commit()
    # Sprawdź automatyzacje temperaturowe
    evaluate_automations_for_temperature(device, value)
    return jsonify({"status": "ok", "device_id": device.id, "temperature_id": temp.id, "value": temp.value, "unit": temp.unit, "timestamp": temp.timestamp.isoformat() + "Z"})


@api_bp.get("/logs")
def logs():
    limit = min(int(request.args.get("limit", 30)), 100)
    records = DeviceLog.query.order_by(DeviceLog.timestamp.desc()).limit(limit).all()
    return jsonify([build_log_payload(record) for record in records])


@api_bp.get("/sensors/history")
def sensors_history():
    limit = min(int(request.args.get("limit", 50)), 200)
    query = DeviceLog.query.join(Device).filter(Device.type == "temperature_sensor")
    device_id = request.args.get("device_id")
    if device_id:
        query = query.filter(Device.id == int(device_id))
    records = query.order_by(DeviceLog.timestamp.desc()).limit(limit).all()
    return jsonify([build_log_payload(record) for record in records])


@api_bp.post("/scenes/<int:scene_id>/activate")
def activate_scene_route(scene_id: int):
    scene = Scene.query.get_or_404(scene_id)
    payload = request.get_json(silent=True) or {}
    state = payload.get("state")
    if state is not None and state not in {"on", "off"}:
        return jsonify({"error": "Pole state musi mieć wartość 'on' albo 'off'."}), 400

    result = activate_scene(scene, override_state=state)
    status = "partial" if result["failed_count"] else "ok"
    return jsonify({"status": status, "scene": scene.name, "state": state, **result})


@api_bp.get("/schedules")
def schedules():
    records = Schedule.query.order_by(Schedule.name.asc()).all()
    return jsonify([build_schedule_payload(record) for record in records])


@api_bp.get("/schedules/<int:schedule_id>")
def get_schedule(schedule_id: int):
    schedule = Schedule.query.get_or_404(schedule_id)
    return jsonify(build_schedule_payload(schedule))


@api_bp.post("/schedules")
def create_schedule():
    data = request.get_json(silent=True) or {}
    name = (data.get("name") or "").strip()
    if not name:
        return jsonify({"error": "Nazwa jest wymagana."}), 400

    schedule = Schedule(
        name=name,
        room_id=data.get("room_id") or None,
        week_day=data.get("week_day") or "1-7",
        start_type=data.get("start_type") or "time",
        start_time=data.get("start_time") or "18:00",
        start_offset=int(data.get("start_offset") or 0),
        start_action=(data.get("start_action") or "on") if data.get("stop_type") == "none" else "on",
        stop_type=data.get("stop_type") or "time",
        stop_time=data.get("stop_time") or "23:00",
        stop_offset=int(data.get("stop_offset") or 0),
        is_enabled=bool(data.get("is_enabled", True)),
    )
    db.session.add(schedule)
    db.session.flush()

    for item in (data.get("device_ids") or []):
        if isinstance(item, dict):
            did = int(item["device_id"])
            tb = item.get("target_brightness")
        else:
            did = int(item)
            tb = None
        if tb is not None:
            tb = max(1, min(100, int(tb)))
        db.session.add(ScheduleDevice(schedule_id=schedule.id, device_id=did, target_brightness=tb))
    for scene_id in (data.get("scene_ids") or []):
        db.session.add(ScheduleScene(schedule_id=schedule.id, scene_id=int(scene_id)))
    for ya in (data.get("yamaha_actions") or []):
        db.session.add(ScheduleYamahaAction(
            schedule_id=schedule.id,
            amp_id=int(ya["amp_id"]),
            power=ya.get("power", "on"),
            input=ya.get("input") or None,
            volume=ya.get("volume"),
            tuner_freq=ya.get("tuner_freq") or None,
        ))
    for mb in (data.get("mibox_actions") or []):
        db.session.add(ScheduleMiboxAction(
            schedule_id=schedule.id,
            mibox_id=int(mb["mibox_id"]),
            power=mb.get("power", "on"),
            volume=mb.get("volume"),
        ))

    db.session.commit()
    return jsonify(build_schedule_payload(schedule)), 201


@api_bp.put("/schedules/<int:schedule_id>")
def update_schedule(schedule_id: int):
    schedule = Schedule.query.get_or_404(schedule_id)
    data = request.get_json(silent=True) or {}
    name = (data.get("name") or "").strip()
    if not name:
        return jsonify({"error": "Nazwa jest wymagana."}), 400

    schedule.name = name
    schedule.room_id = data.get("room_id") or None
    schedule.week_day = data.get("week_day") or schedule.week_day
    schedule.start_type = data.get("start_type") or getattr(schedule, "start_type", "time")
    schedule.start_time = data.get("start_time") or schedule.start_time
    schedule.start_offset = int(data.get("start_offset") or 0)
    new_stop_type = data.get("stop_type") or getattr(schedule, "stop_type", "time")
    schedule.start_action = (data.get("start_action") or "on") if new_stop_type == "none" else "on"
    schedule.stop_type = new_stop_type
    schedule.stop_time = data.get("stop_time") or schedule.stop_time
    schedule.stop_offset = int(data.get("stop_offset") or 0)
    schedule.is_enabled = bool(data.get("is_enabled", schedule.is_enabled))

    ScheduleDevice.query.filter_by(schedule_id=schedule.id).delete(synchronize_session=False)
    for item in (data.get("device_ids") or []):
        if isinstance(item, dict):
            did = int(item["device_id"])
            tb = item.get("target_brightness")
        else:
            did = int(item)
            tb = None
        if tb is not None:
            tb = max(1, min(100, int(tb)))
        db.session.add(ScheduleDevice(schedule_id=schedule.id, device_id=did, target_brightness=tb))

    ScheduleScene.query.filter_by(schedule_id=schedule.id).delete(synchronize_session=False)
    for scene_id in (data.get("scene_ids") or []):
        db.session.add(ScheduleScene(schedule_id=schedule.id, scene_id=int(scene_id)))

    ScheduleYamahaAction.query.filter_by(schedule_id=schedule.id).delete(synchronize_session=False)
    for ya in (data.get("yamaha_actions") or []):
        db.session.add(ScheduleYamahaAction(
            schedule_id=schedule.id,
            amp_id=int(ya["amp_id"]),
            power=ya.get("power", "on"),
            input=ya.get("input") or None,
            volume=ya.get("volume"),
            tuner_freq=ya.get("tuner_freq") or None,
        ))
    ScheduleMiboxAction.query.filter_by(schedule_id=schedule.id).delete(synchronize_session=False)
    for mb in (data.get("mibox_actions") or []):
        db.session.add(ScheduleMiboxAction(
            schedule_id=schedule.id,
            mibox_id=int(mb["mibox_id"]),
            power=mb.get("power", "on"),
            volume=mb.get("volume"),
        ))

    db.session.commit()
    return jsonify(build_schedule_payload(schedule))


@api_bp.delete("/schedules/<int:schedule_id>")
def delete_schedule(schedule_id: int):
    schedule = Schedule.query.get_or_404(schedule_id)
    db.session.delete(schedule)
    db.session.commit()
    return jsonify({"status": "ok"})


@api_bp.get("/scenes")
def scenes():
    return jsonify(build_dashboard_payload()["scenes"])


@api_bp.get("/scenes/<int:scene_id>")
def get_scene(scene_id: int):
    scene = Scene.query.get_or_404(scene_id)
    return jsonify(build_scene_payload(scene))


@api_bp.post("/scenes")
def create_scene():
    data = request.get_json(silent=True) or {}
    name = (data.get("name") or "").strip()
    devices = data.get("devices") or []
    if not name:
        return jsonify({"error": "Scena wymaga nazwy."}), 400

    scene = Scene(name=name)
    db.session.add(scene)
    db.session.flush()

    for item in devices:
        target_state = item.get("target_state", "on")
        if not _is_valid_target_state(target_state):
            target_state = "on"
        db.session.add(SceneDevice(scene_id=scene.id, device_id=int(item["device_id"]), target_state=target_state))

    for ya in (data.get("yamaha_actions") or []):
        db.session.add(SceneYamahaAction(
            scene_id=scene.id,
            amp_id=int(ya["amp_id"]),
            power=ya.get("power", "on"),
            input=ya.get("input") or None,
            volume=ya.get("volume"),
            tuner_freq=ya.get("tuner_freq") or None,
        ))
    for mb in (data.get("mibox_actions") or []):
        db.session.add(SceneMiboxAction(
            scene_id=scene.id,
            mibox_id=int(mb["mibox_id"]),
            power=mb.get("power", "on"),
            volume=mb.get("volume"),
        ))

    db.session.commit()
    return jsonify(build_scene_payload(scene)), 201


@api_bp.put("/scenes/<int:scene_id>")
def update_scene(scene_id: int):
    scene = Scene.query.get_or_404(scene_id)
    data = request.get_json(silent=True) or {}
    name = (data.get("name") or "").strip()
    devices = data.get("devices") or []
    if not name:
        return jsonify({"error": "Scena wymaga nazwy."}), 400

    scene.name = name
    SceneDevice.query.filter_by(scene_id=scene.id).delete(synchronize_session=False)
    for item in devices:
        target_state = item.get("target_state", "on")
        if not _is_valid_target_state(target_state):
            target_state = "on"
        db.session.add(SceneDevice(scene_id=scene.id, device_id=int(item["device_id"]), target_state=target_state))

    SceneYamahaAction.query.filter_by(scene_id=scene.id).delete(synchronize_session=False)
    for ya in (data.get("yamaha_actions") or []):
        db.session.add(SceneYamahaAction(
            scene_id=scene.id,
            amp_id=int(ya["amp_id"]),
            power=ya.get("power", "on"),
            input=ya.get("input") or None,
            volume=ya.get("volume"),
            tuner_freq=ya.get("tuner_freq") or None,
        ))
    SceneMiboxAction.query.filter_by(scene_id=scene.id).delete(synchronize_session=False)
    for mb in (data.get("mibox_actions") or []):
        db.session.add(SceneMiboxAction(
            scene_id=scene.id,
            mibox_id=int(mb["mibox_id"]),
            power=mb.get("power", "on"),
            volume=mb.get("volume"),
        ))

    db.session.commit()
    return jsonify(build_scene_payload(scene))


@api_bp.delete("/scenes/<int:scene_id>")
def delete_scene_route(scene_id: int):
    scene = Scene.query.get_or_404(scene_id)
    db.session.delete(scene)
    db.session.commit()
    return jsonify({"status": "ok"})


@api_bp.get("/device/<int:device_id>/temperature/history")
def temperature_history(device_id: int):
    from datetime import timedelta
    device = Device.query.get_or_404(device_id)
    range_param = request.args.get("range", "24h")
    ranges = {
        "1h": timedelta(hours=1),
        "24h": timedelta(hours=24),
        "7d": timedelta(days=7),
        "30d": timedelta(days=30),
    }
    from datetime import datetime as dt
    delta = ranges.get(range_param, timedelta(hours=24))
    cutoff = dt.utcnow() - delta
    records = (
        Temperature.query
        .filter(Temperature.device_id == device_id, Temperature.timestamp >= cutoff)
        .order_by(Temperature.timestamp.asc())
        .all()
    )
    return jsonify({
        "device_id": device_id,
        "device_name": device.name,
        "range": range_param,
        "records": [
            {"timestamp": r.timestamp.isoformat() + "Z", "value": r.value, "unit": r.unit}
            for r in records
        ],
    })


@api_bp.get("/rooms-list")
def rooms_list():
    rooms = Room.query.order_by(Room.name.asc()).all()
    return jsonify([{"id": r.id, "name": r.name} for r in rooms])


# ============================================================
# Grupy urządzeń (sterowanie grupowe on/off)
# ============================================================

@api_bp.get("/groups")
def get_groups():
    groups = DeviceGroup.query.order_by(DeviceGroup.name.asc()).all()
    return jsonify([build_group_payload(g) for g in groups])


@api_bp.post("/groups")
def create_group():
    data = request.get_json(silent=True) or {}
    name = (data.get("name") or "").strip()
    if not name:
        return jsonify({"error": "Nazwa grupy jest wymagana."}), 400
    group = DeviceGroup(name=name)
    db.session.add(group)
    db.session.flush()
    for device_id in (data.get("device_ids") or []):
        db.session.add(DeviceGroupMember(group_id=group.id, device_id=int(device_id)))
    db.session.commit()
    return jsonify(build_group_payload(group)), 201


@api_bp.get("/groups/<int:group_id>")
def get_group(group_id: int):
    group = DeviceGroup.query.get_or_404(group_id)
    return jsonify(build_group_payload(group))


@api_bp.put("/groups/<int:group_id>")
def update_group(group_id: int):
    group = DeviceGroup.query.get_or_404(group_id)
    data = request.get_json(silent=True) or {}
    name = (data.get("name") or "").strip()
    if not name:
        return jsonify({"error": "Nazwa grupy jest wymagana."}), 400
    group.name = name
    DeviceGroupMember.query.filter_by(group_id=group.id).delete(synchronize_session=False)
    for device_id in (data.get("device_ids") or []):
        db.session.add(DeviceGroupMember(group_id=group.id, device_id=int(device_id)))
    db.session.commit()
    return jsonify(build_group_payload(group))


@api_bp.delete("/groups/<int:group_id>")
def delete_group(group_id: int):
    group = DeviceGroup.query.get_or_404(group_id)
    db.session.delete(group)
    db.session.commit()
    return jsonify({"status": "ok"})


@api_bp.post("/groups/<int:group_id>/control")
def control_group(group_id: int):
    group = DeviceGroup.query.get_or_404(group_id)
    data = request.get_json(silent=True) or {}
    action = data.get("action", "toggle")
    if action not in {"on", "off", "toggle"}:
        return jsonify({"error": "Akcja musi być: on, off lub toggle."}), 400

    member_devices = [m.device for m in group.members if m.device.enabled and m.device.type != "temperature_sensor"]
    if action == "toggle":
        is_on = bool(member_devices) and all(d.last_state == "on" for d in member_devices)
        action = "off" if is_on else "on"

    failures = []
    for device in member_devices:
        try:
            control_device(device, action, source="group")
        except (RuntimeError, ValueError) as exc:
            failures.append({"device_id": device.id, "device_name": device.name, "error": str(exc)})

    db.session.refresh(group)
    status = "partial" if failures else "ok"
    return jsonify({"status": status, "group": build_group_payload(group), "failures": failures})


@api_bp.get("/devices-list")
def devices_list():
    devices = Device.query.filter(
        Device.type.notin_(("temperature_sensor", "analog_sensor")),
        Device.enabled == True,
    ).order_by(Device.name.asc()).all()
    return jsonify([{"id": d.id, "name": d.name, "room_id": d.room_id, "meta": d.meta or {}} for d in devices])


# ============================================================
# Eksport / Import urządzeń (Excel)
# ============================================================

EXCEL_COLUMNS = [
    "id", "name", "room_name", "type", "protocol", "ip_address", "port",
    "address_index", "priority", "controller_model", "controller_name",
    "last_state", "enabled",
    # pola z meta (rozwinięte — łatwa edycja w Excelu)
    "button_mode", "modbus_area", "refresh_interval_seconds",
    "modbus_scale", "modbus_offset", "value_unit", "value_precision",
]

# Opis nagłówków po polsku (tooltip/komentarz w Excelu)
_EXCEL_HEADER_COMMENTS = {
    "id": "ID urządzenia (tylko odczyt)",
    "room_name": "Nazwa pomieszczenia (musi istnieć w bazie)",
    "enabled": "Czy urządzenie aktywne? TRUE/FALSE",
    "button_mode": "bistable / monostable / smooth",
    "modbus_area": "coil / discrete_input / input_register / holding_register",
    "refresh_interval_seconds": "Interwał odczytu czujnika [s]",
    "modbus_scale": "Mnożnik: wartość = (raw * scale) + offset",
    "modbus_offset": "Offset: wartość = (raw * scale) + offset",
    "value_unit": "Jednostka wartości (np. °C, kWh, A)",
    "value_precision": "Liczba miejsc po przecinku",
}


@api_bp.get("/devices/export")
def export_devices():
    """Eksportuje wszystkie urządzenia do pliku Excel."""
    try:
        import openpyxl
        from openpyxl.styles import Font, PatternFill, Alignment
        from openpyxl.comments import Comment
    except ImportError:
        return jsonify({"error": "Biblioteka openpyxl nie jest zainstalowana."}), 500

    devices = Device.query.order_by(Device.room_id.asc(), Device.name.asc()).all()
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Urządzenia"

    header_fill = PatternFill(start_color="1E3A5F", end_color="1E3A5F", fill_type="solid")
    header_font = Font(color="FFFFFF", bold=True)

    for col_idx, col_name in enumerate(EXCEL_COLUMNS, start=1):
        cell = ws.cell(row=1, column=col_idx, value=col_name)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center")
        if col_name in _EXCEL_HEADER_COMMENTS:
            cell.comment = Comment(_EXCEL_HEADER_COMMENTS[col_name], "PyHome")

    for row_idx, device in enumerate(devices, start=2):
        room_name = device.room.name if device.room else ""
        meta = device.meta or {}
        row = [
            device.id,
            device.name,
            room_name,
            device.type,
            device.protocol,
            device.ip_address,
            device.port,
            device.address_index,
            device.priority,
            device.controller_model,
            device.controller_name,
            device.last_state,
            bool(getattr(device, "enabled", True)),
            # meta — flattened
            meta.get("button_mode", ""),
            meta.get("modbus_area", ""),
            meta.get("refresh_interval_seconds", ""),
            meta.get("modbus_scale", ""),
            meta.get("modbus_offset", ""),
            meta.get("value_unit", ""),
            meta.get("value_precision", ""),
        ]
        for col_idx, value in enumerate(row, start=1):
            ws.cell(row=row_idx, column=col_idx, value=value)

    for col in ws.columns:
        max_len = max((len(str(cell.value or "")) for cell in col), default=10)
        ws.column_dimensions[col[0].column_letter].width = min(max_len + 4, 45)

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return send_file(
        buf,
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        as_attachment=True,
        download_name="urzadzenia.xlsx",
    )


@api_bp.post("/devices/import")
def import_devices():
    """Importuje urządzenia z pliku Excel. Dopasowuje po nazwie — aktualizuje istniejące, dodaje nowe."""
    try:
        import openpyxl
    except ImportError:
        return jsonify({"error": "Biblioteka openpyxl nie jest zainstalowana."}), 500

    if "file" not in request.files:
        return jsonify({"error": "Brak pliku w żądaniu."}), 400

    file = request.files["file"]
    if not file.filename.lower().endswith((".xlsx", ".xls")):
        return jsonify({"error": "Plik musi być w formacie .xlsx lub .xls"}), 400

    try:
        wb = openpyxl.load_workbook(io.BytesIO(file.read()), read_only=True, data_only=True)
    except Exception as exc:
        return jsonify({"error": f"Nie można wczytać pliku Excel: {exc}"}), 400

    ws = wb.active
    rows = list(ws.iter_rows(values_only=True))
    if not rows:
        return jsonify({"error": "Plik jest pusty."}), 400

    header = [str(h).strip().lower() if h else "" for h in rows[0]]

    def col(row, name, default=None):
        try:
            v = row[header.index(name)]
            return v if v is not None else default
        except (ValueError, IndexError):
            return default

    def _safe_int(v, default=0):
        try:
            return int(v) if v is not None else default
        except (TypeError, ValueError):
            return default

    def _safe_float(v):
        if v is None or str(v).strip() == "":
            return None
        try:
            return float(v)
        except (TypeError, ValueError):
            return None

    def _safe_bool(v, default=True):
        if v is None:
            return default
        if isinstance(v, bool):
            return v
        s = str(v).strip().lower()
        return s not in ("false", "0", "nie", "no", "n")

    from ..routes.admin import _build_device_meta, _build_capabilities, _parse_refresh_interval_seconds

    rooms_by_name = {r.name.lower(): r for r in Room.query.all()}
    created, updated, skipped = 0, 0, 0
    errors = []

    for row_num, row in enumerate(rows[1:], start=2):
        name = str(col(row, "name") or "").strip()
        if not name:
            skipped += 1
            continue

        room_name = str(col(row, "room_name") or "").strip()
        room = rooms_by_name.get(room_name.lower())
        if room is None:
            errors.append(f"Wiersz {row_num}: nie znaleziono pomieszczenia '{room_name}' — pominięto.")
            skipped += 1
            continue

        device_type = str(col(row, "type") or "light")
        protocol = str(col(row, "protocol") or "rest_http")
        address_index = _safe_int(col(row, "address_index"), 0)
        refresh_secs = _parse_refresh_interval_seconds(col(row, "refresh_interval_seconds"), default=45)

        meta = _build_device_meta(
            device_type=device_type,
            protocol=protocol,
            name=name,
            address_index=address_index,
            button_mode=col(row, "button_mode"),
            modbus_area=col(row, "modbus_area"),
            refresh_interval_seconds=refresh_secs,
            modbus_scale=col(row, "modbus_scale"),
            modbus_offset=col(row, "modbus_offset"),
            value_unit=str(col(row, "value_unit") or ""),
            value_precision=_safe_int(col(row, "value_precision"), 1),
        )

        device = Device.query.filter_by(name=name, room_id=room.id).first()
        if device is None:
            device = Device(
                name=name,
                room_id=room.id,
                type=device_type,
                protocol=protocol,
                ip_address=str(col(row, "ip_address") or "0.0.0.0"),
                port=_safe_int(col(row, "port"), 80),
                address_index=address_index,
                priority=_safe_int(col(row, "priority"), 5),
                controller_model=str(col(row, "controller_model") or ""),
                controller_name=str(col(row, "controller_name") or ""),
                last_state="unknown",
                enabled=_safe_bool(col(row, "enabled"), True),
                capabilities=_build_capabilities(device_type),
                meta=meta,
            )
            db.session.add(device)
            created += 1
        else:
            device.type = device_type
            device.protocol = protocol
            device.ip_address = str(col(row, "ip_address") or device.ip_address)
            device.port = _safe_int(col(row, "port"), device.port)
            device.address_index = address_index
            device.priority = _safe_int(col(row, "priority"), device.priority)
            device.controller_model = str(col(row, "controller_model") or device.controller_model)
            device.controller_name = str(col(row, "controller_name") or device.controller_name)
            enabled_val = col(row, "enabled")
            if enabled_val is not None:
                device.enabled = _safe_bool(enabled_val, True)
            device.capabilities = _build_capabilities(device.type)
            device.meta = meta
            updated += 1

    db.session.commit()
    return jsonify({
        "status": "ok",
        "created": created,
        "updated": updated,
        "skipped": skipped,
        "errors": errors,
    })


# ============================================================
# Amplituner Yamaha
# ============================================================

@api_bp.get("/yamaha/amps")
def yamaha_amps():
    amps = YamahaAmp.query.order_by(YamahaAmp.name.asc()).all()
    return jsonify([build_yamaha_payload(a) for a in amps])


@api_bp.get("/yamaha/amps-list")
def yamaha_amps_list():
    amps = YamahaAmp.query.order_by(YamahaAmp.name.asc()).all()
    return jsonify([{"id": a.id, "name": a.name} for a in amps])


@api_bp.get("/yamaha/amps/<int:amp_id>")
def yamaha_amp_get(amp_id: int):
    amp = YamahaAmp.query.get_or_404(amp_id)
    try:
        mode = current_app.config.get("DEVICE_BRIDGE_MODE", "mock")
        if mode == "live":
            status = yamaha_service.get_status(amp)
            amp.last_power = status["power"]
            amp.last_volume = status["volume_api"]
            amp.last_input = status["input"]
            amp.last_mute = status["mute"]
            from ..extensions import db as _db
            _db.session.commit()
    except Exception as exc:
        current_app.logger.warning("[Yamaha] Błąd pobierania stanu %s: %s", amp.name, exc)
    return jsonify(build_yamaha_payload(amp))


@api_bp.post("/yamaha/amps/<int:amp_id>/control")
def yamaha_amp_control(amp_id: int):
    amp = YamahaAmp.query.get_or_404(amp_id)
    data = request.get_json(silent=True) or {}
    action = data.get("action")
    value = data.get("value")

    mode = current_app.config.get("DEVICE_BRIDGE_MODE", "mock")

    try:
        if action == "power":
            normalized = "on" if str(value).lower() in {"on", "true", "1"} else "standby"
            if mode == "live":
                yamaha_service.set_power(amp, normalized)
            amp.last_power = normalized
        elif action == "volume":
            from ..services.device_service import _get_config_int
            max_vol = _get_config_int("yamaha_max_volume", 80)
            pct = max(0, min(max_vol, int(value)))
            if mode == "live":
                yamaha_service.set_volume(amp, pct)
            amp.last_volume = yamaha_service._pct_to_api(pct)
        elif action == "input":
            if value not in yamaha_service.YAMAHA_INPUTS:
                return jsonify({"error": f"Nieznane wejście: {value}"}), 400
            if mode == "live":
                yamaha_service.set_input(amp, value)
            amp.last_input = value
        elif action == "tuner_freq":
            freq_str = str(value).strip()
            if mode == "live":
                # Przełącz na TUNER jeśli nie jest aktywny, potem ustaw częstotliwość
                if amp.last_input != "TUNER":
                    yamaha_service.set_input(amp, "TUNER")
                    amp.last_input = "TUNER"
                    import time; time.sleep(2.0)
                yamaha_service.set_tuner_freq(amp, freq_str)
            amp.last_tuner_freq = freq_str
        elif action == "mute":
            muted = str(value).lower() in {"on", "true", "1"}
            if mode == "live":
                yamaha_service.set_mute(amp, muted)
            amp.last_mute = muted
        else:
            return jsonify({"error": f"Nieznana akcja: {action}"}), 400

        from ..extensions import db as _db
        _db.session.commit()
        from ..extensions import socketio as _sio
        _sio.emit("yamaha:update", build_yamaha_payload(amp))
    except Exception as exc:
        current_app.logger.error("[Yamaha] Błąd sterowania %s: %s", amp.name, exc)
        return jsonify({"error": str(exc)}), 502

    return jsonify(build_yamaha_payload(amp))


@api_bp.get("/yamaha/amps/<int:amp_id>/presets")
def yamaha_get_presets(amp_id: int):
    """Zwraca listę presetów FM skonfigurowanych w serwerze dla danego amplitunera."""
    amp = YamahaAmp.query.get_or_404(amp_id)
    return jsonify(getattr(amp, "tuner_presets", []) or [])


# ============================================================
# Odtwarzacz multimedialny (MI Box / Android TV)
# ============================================================

@api_bp.get("/mibox/devices")
def mibox_list():
    devices = MiBox.query.order_by(MiBox.name.asc()).all()
    return jsonify([build_mibox_payload(d) for d in devices])


@api_bp.get("/mibox/devices/<int:device_id>")
def mibox_get(device_id: int):
    device = MiBox.query.get_or_404(device_id)
    mode = current_app.config.get("DEVICE_BRIDGE_MODE", "mock")
    if mode == "live":
        try:
            status = mibox_service.get_status(device)
            device.last_power = status["power"]
            db.session.commit()
        except Exception as exc:
            current_app.logger.warning("[MiBox] get_status %s: %s", device.name, exc)
    return jsonify(build_mibox_payload(device))


@api_bp.post("/mibox/devices/<int:device_id>/control")
def mibox_control(device_id: int):
    device = MiBox.query.get_or_404(device_id)
    data = request.get_json(silent=True) or {}
    action = data.get("action")
    value = data.get("value")
    steps = int(data.get("steps", 1))

    mode = current_app.config.get("DEVICE_BRIDGE_MODE", "mock")

    try:
        if action == "power":
            normalized = str(value).lower()
            if normalized in {"on", "true", "1"}:
                if mode == "live":
                    mibox_service.turn_on(device)
                device.last_power = "on"
            elif normalized in {"standby", "off", "false", "0"}:
                if mode == "live":
                    mibox_service.turn_off(device)
                device.last_power = "standby"
            else:
                # toggle
                if mode == "live":
                    mibox_service.toggle_power(device)
                device.last_power = "standby" if device.last_power == "on" else "on"
        elif action == "volume":
            if value is None:
                return jsonify({"error": "Brak wartości głośności"}), 400
            target = max(0, min(15, int(value)))
            if mode == "live":
                actual = mibox_service.set_volume(device, target)
                device.last_volume = actual
            else:
                device.last_volume = target
        elif action == "mute":
            if mode == "live":
                mibox_service.volume_mute(device)
        else:
            return jsonify({"error": f"Nieznana akcja: {action}"}), 400

        db.session.commit()
        from ..extensions import socketio as _sio
        _sio.emit("mibox:update", build_mibox_payload(device))
    except Exception as exc:
        current_app.logger.error("[MiBox] Błąd sterowania %s: %s", device.name, exc)
        return jsonify({"error": str(exc)}), 502

    return jsonify(build_mibox_payload(device))


# ============================================================
# Automatyzacje (Akcje warunkowe)
# ============================================================

@api_bp.get("/automations")
def get_automations():
    records = Automation.query.order_by(Automation.name.asc()).all()
    return jsonify([build_automation_payload(a) for a in records])


@api_bp.get("/automations/<int:auto_id>")
def get_automation(auto_id: int):
    auto = Automation.query.get_or_404(auto_id)
    return jsonify(build_automation_payload(auto))


@api_bp.post("/automations")
def create_automation():
    data = request.get_json(silent=True) or {}
    name = (data.get("name") or "").strip()
    if not name:
        return jsonify({"error": "Nazwa jest wymagana."}), 400

    trigger_type = data.get("trigger_type", "")
    if trigger_type not in {"device_on", "device_off", "temp_above", "temp_below", "meter_above", "meter_below"}:
        return jsonify({"error": "Nieprawidłowy typ wyzwalacza."}), 400

    trigger_device_id = data.get("trigger_device_id")
    if not trigger_device_id:
        return jsonify({"error": "Urządzenie wyzwalacza jest wymagane."}), 400

    trigger_value = None
    if trigger_type in {"temp_above", "temp_below", "meter_above", "meter_below"}:
        try:
            trigger_value = float(data.get("trigger_value", 0))
        except (TypeError, ValueError):
            return jsonify({"error": "Nieprawidłowa wartość progowa."}), 400

    auto = Automation(
        name=name,
        is_enabled=bool(data.get("is_enabled", True)),
        trigger_type=trigger_type,
        trigger_device_id=int(trigger_device_id),
        trigger_value=trigger_value,
        start_delay=max(0, int(data.get("start_delay") or 0)),
        stop_delay=max(0, int(data.get("stop_delay") or 0)),
    )
    db.session.add(auto)
    db.session.flush()

    for action in (data.get("actions") or []):
        target_state = action.get("target_state", "on")
        if not _is_valid_target_state(target_state):
            target_state = "on"
        db.session.add(AutomationAction(
            automation_id=auto.id,
            device_id=int(action["device_id"]),
            target_state=target_state,
        ))

    db.session.commit()
    return jsonify(build_automation_payload(auto)), 201


@api_bp.put("/automations/<int:auto_id>")
def update_automation(auto_id: int):
    auto = Automation.query.get_or_404(auto_id)
    data = request.get_json(silent=True) or {}
    name = (data.get("name") or "").strip()
    if not name:
        return jsonify({"error": "Nazwa jest wymagana."}), 400

    trigger_type = data.get("trigger_type", auto.trigger_type)
    if trigger_type not in {"device_on", "device_off", "temp_above", "temp_below", "meter_above", "meter_below"}:
        return jsonify({"error": "Nieprawidłowy typ wyzwalacza."}), 400

    auto.name = name
    auto.is_enabled = bool(data.get("is_enabled", auto.is_enabled))
    auto.trigger_type = trigger_type
    auto.trigger_device_id = int(data.get("trigger_device_id", auto.trigger_device_id))
    auto.start_delay = max(0, int(data.get("start_delay") or 0))
    auto.stop_delay = max(0, int(data.get("stop_delay") or 0))

    if trigger_type in {"temp_above", "temp_below", "meter_above", "meter_below"}:
        try:
            auto.trigger_value = float(data.get("trigger_value", 0))
        except (TypeError, ValueError):
            return jsonify({"error": "Nieprawidłowa wartość progowa."}), 400
    else:
        auto.trigger_value = None

    AutomationAction.query.filter_by(automation_id=auto.id).delete(synchronize_session=False)
    for action in (data.get("actions") or []):
        target_state = action.get("target_state", "on")
        if not _is_valid_target_state(target_state):
            target_state = "on"
        db.session.add(AutomationAction(
            automation_id=auto.id,
            device_id=int(action["device_id"]),
            target_state=target_state,
        ))

    db.session.commit()
    return jsonify(build_automation_payload(auto))


@api_bp.delete("/automations/<int:auto_id>")
def delete_automation(auto_id: int):
    auto = Automation.query.get_or_404(auto_id)
    db.session.delete(auto)
    db.session.commit()
    return jsonify({"status": "ok"})


@api_bp.get("/all-devices-list")
def all_devices_list():
    """Lista aktywnych urządzeń (w tym czujniki temperatury) — dla edytora automatyzacji."""
    devices = Device.query.filter(Device.enabled == True).order_by(Device.name.asc()).all()
    return jsonify([{"id": d.id, "name": d.name, "type": d.type, "room_id": d.room_id, "meta": d.meta or {}} for d in devices])


# ============================================================
# Zdarzenia domowe (HomeEvent) + załączniki
# ============================================================

def _event_payload(ev: HomeEvent) -> dict:
    return {
        "id": ev.id,
        "title": ev.title,
        "description": ev.description or "",
        "category": ev.category or "",
        "event_date": ev.event_date.isoformat() if ev.event_date else None,
        "created_at": ev.created_at.isoformat(),
        "updated_at": ev.updated_at.isoformat(),
        "attachments": [_attachment_payload(a) for a in ev.attachments],
    }


def _attachment_payload(att: HomeEventAttachment) -> dict:
    return {
        "id": att.id,
        "original_name": att.original_name,
        "mimetype": att.mimetype or "",
        "file_size": att.file_size or 0,
        "created_at": att.created_at.isoformat(),
    }


def _allowed_file(filename: str) -> bool:
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    return ext in ALLOWED_ATTACHMENT_EXTENSIONS


@api_bp.get("/events")
def list_events():
    events = HomeEvent.query.order_by(HomeEvent.event_date.desc().nullslast(), HomeEvent.created_at.desc()).all()
    return jsonify([_event_payload(ev) for ev in events])


@api_bp.get("/events/<int:event_id>")
def get_event(event_id: int):
    ev = HomeEvent.query.get_or_404(event_id)
    return jsonify(_event_payload(ev))


@api_bp.post("/events")
def create_event():
    data = request.get_json(silent=True) or {}
    title = (data.get("title") or "").strip()
    if not title:
        return jsonify({"error": "Tytuł jest wymagany."}), 400
    from datetime import date
    event_date = None
    if data.get("event_date"):
        try:
            event_date = date.fromisoformat(data["event_date"])
        except ValueError:
            pass
    ev = HomeEvent(
        title=title,
        description=(data.get("description") or "").strip() or None,
        category=(data.get("category") or "").strip() or None,
        event_date=event_date,
    )
    db.session.add(ev)
    db.session.commit()
    return jsonify(_event_payload(ev)), 201


@api_bp.put("/events/<int:event_id>")
def update_event(event_id: int):
    ev = HomeEvent.query.get_or_404(event_id)
    data = request.get_json(silent=True) or {}
    title = (data.get("title") or "").strip()
    if not title:
        return jsonify({"error": "Tytuł jest wymagany."}), 400
    from datetime import date
    event_date = ev.event_date
    if "event_date" in data:
        if data["event_date"]:
            try:
                event_date = date.fromisoformat(data["event_date"])
            except ValueError:
                event_date = None
        else:
            event_date = None
    ev.title = title
    ev.description = (data.get("description") or "").strip() or None
    ev.category = (data.get("category") or "").strip() or None
    ev.event_date = event_date
    db.session.commit()
    return jsonify(_event_payload(ev))


@api_bp.delete("/events/<int:event_id>")
def delete_event(event_id: int):
    ev = HomeEvent.query.get_or_404(event_id)
    # Usuń pliki z dysku
    uploads_dir = current_app.config["UPLOADS_DIR"]
    for att in ev.attachments:
        try:
            path = os.path.join(uploads_dir, att.stored_name)
            if os.path.exists(path):
                os.remove(path)
        except OSError:
            pass
    db.session.delete(ev)
    db.session.commit()
    return jsonify({"status": "ok"})


@api_bp.post("/events/<int:event_id>/attachments")
def upload_attachment(event_id: int):
    ev = HomeEvent.query.get_or_404(event_id)
    if "file" not in request.files:
        return jsonify({"error": "Brak pliku w żądaniu."}), 400
    f = request.files["file"]
    if not f.filename:
        return jsonify({"error": "Pusta nazwa pliku."}), 400
    if not _allowed_file(f.filename):
        return jsonify({"error": "Niedozwolony typ pliku."}), 400

    original_name = secure_filename(f.filename)
    ext = original_name.rsplit(".", 1)[-1].lower() if "." in original_name else ""
    stored_name = f"{uuid.uuid4().hex}.{ext}" if ext else uuid.uuid4().hex

    uploads_dir = current_app.config["UPLOADS_DIR"]
    os.makedirs(uploads_dir, exist_ok=True)
    save_path = os.path.join(uploads_dir, stored_name)
    f.save(save_path)
    file_size = os.path.getsize(save_path)

    att = HomeEventAttachment(
        event_id=ev.id,
        stored_name=stored_name,
        original_name=f.filename,
        mimetype=f.mimetype or None,
        file_size=file_size,
    )
    db.session.add(att)
    db.session.commit()
    return jsonify(_attachment_payload(att)), 201


@api_bp.get("/attachments/<int:att_id>")
def download_attachment(att_id: int):
    att = HomeEventAttachment.query.get_or_404(att_id)
    uploads_dir = current_app.config["UPLOADS_DIR"]
    path = os.path.join(uploads_dir, att.stored_name)
    if not os.path.exists(path):
        abort(404, description="Plik nie istnieje na serwerze.")
    return send_file(path, download_name=att.original_name, as_attachment=True, mimetype=att.mimetype or "application/octet-stream")


@api_bp.delete("/attachments/<int:att_id>")
def delete_attachment(att_id: int):
    att = HomeEventAttachment.query.get_or_404(att_id)
    uploads_dir = current_app.config["UPLOADS_DIR"]
    try:
        path = os.path.join(uploads_dir, att.stored_name)
        if os.path.exists(path):
            os.remove(path)
    except OSError:
        pass
    db.session.delete(att)
    db.session.commit()
    return jsonify({"status": "ok"})
