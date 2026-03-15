<<<<<<< HEAD
from __future__ import annotations

from flask import Blueprint, abort, current_app, jsonify, request

from ..models import Device, DeviceLog, Room, Scene, SceneDevice, Schedule, ScheduleDevice, ScheduleScene, Temperature
from ..extensions import db
from ..services.device_service import (
    activate_scene,
    build_dashboard_payload,
    build_device_payload,
    build_log_payload,
    build_scene_payload,
    build_schedule_payload,
    control_device,
    refresh_device,
    sync_live_device_states,
)


api_bp = Blueprint("api", __name__, url_prefix="/api")


@api_bp.before_request
def validate_api_key():
    if request.method == "OPTIONS":
        return None
    if request.endpoint == "api.health":
        return None

    received_key = request.headers.get("X-API-Key")
    if received_key != current_app.config["API_KEY"]:
        abort(401, description="Brak poprawnego klucza API")
    return None


@api_bp.get("/health")
def health():
    return jsonify({"status": "ok", "mode": current_app.config["DEVICE_BRIDGE_MODE"]})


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
    return jsonify({"status": "ok", "device_id": device.id, "temperature_id": temp.id, "value": temp.value, "unit": temp.unit, "timestamp": temp.timestamp.isoformat()})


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
        start_time=data.get("start_time") or "18:00",
        stop_time=data.get("stop_time") or "23:00",
        is_enabled=bool(data.get("is_enabled", True)),
    )
    db.session.add(schedule)
    db.session.flush()

    for device_id in (data.get("device_ids") or []):
        db.session.add(ScheduleDevice(schedule_id=schedule.id, device_id=int(device_id)))
    for scene_id in (data.get("scene_ids") or []):
        db.session.add(ScheduleScene(schedule_id=schedule.id, scene_id=int(scene_id)))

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
    schedule.start_time = data.get("start_time") or schedule.start_time
    schedule.stop_time = data.get("stop_time") or schedule.stop_time
    schedule.is_enabled = bool(data.get("is_enabled", schedule.is_enabled))

    ScheduleDevice.query.filter_by(schedule_id=schedule.id).delete(synchronize_session=False)
    for device_id in (data.get("device_ids") or []):
        db.session.add(ScheduleDevice(schedule_id=schedule.id, device_id=int(device_id)))

    ScheduleScene.query.filter_by(schedule_id=schedule.id).delete(synchronize_session=False)
    for scene_id in (data.get("scene_ids") or []):
        db.session.add(ScheduleScene(schedule_id=schedule.id, scene_id=int(scene_id)))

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
    if not name or not devices:
        return jsonify({"error": "Scena wymaga nazwy i co najmniej jednego urządzenia."}), 400

    scene = Scene(name=name)
    db.session.add(scene)
    db.session.flush()

    for item in devices:
        target_state = item.get("target_state", "on")
        if target_state not in {"on", "off"}:
            target_state = "on"
        db.session.add(SceneDevice(scene_id=scene.id, device_id=int(item["device_id"]), target_state=target_state))

    db.session.commit()
    return jsonify(build_scene_payload(scene)), 201


@api_bp.put("/scenes/<int:scene_id>")
def update_scene(scene_id: int):
    scene = Scene.query.get_or_404(scene_id)
    data = request.get_json(silent=True) or {}
    name = (data.get("name") or "").strip()
    devices = data.get("devices") or []
    if not name or not devices:
        return jsonify({"error": "Scena wymaga nazwy i co najmniej jednego urządzenia."}), 400

    scene.name = name
    SceneDevice.query.filter_by(scene_id=scene.id).delete(synchronize_session=False)
    for item in devices:
        target_state = item.get("target_state", "on")
        if target_state not in {"on", "off"}:
            target_state = "on"
        db.session.add(SceneDevice(scene_id=scene.id, device_id=int(item["device_id"]), target_state=target_state))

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
            {"timestamp": r.timestamp.isoformat(), "value": r.value, "unit": r.unit}
            for r in records
        ],
    })


@api_bp.get("/rooms-list")
def rooms_list():
    rooms = Room.query.order_by(Room.name.asc()).all()
    return jsonify([{"id": r.id, "name": r.name} for r in rooms])


@api_bp.get("/devices-list")
def devices_list():
    devices = Device.query.filter(Device.type != "temperature_sensor").order_by(Device.name.asc()).all()
    return jsonify([{"id": d.id, "name": d.name, "room_id": d.room_id} for d in devices])
=======
from __future__ import annotations

from flask import Blueprint, abort, current_app, jsonify, request

from ..models import Device, DeviceLog, Room, Scene, SceneDevice, Schedule, ScheduleDevice, ScheduleScene, Temperature
from ..extensions import db
from ..services.device_service import (
    activate_scene,
    build_dashboard_payload,
    build_device_payload,
    build_log_payload,
    build_scene_payload,
    build_schedule_payload,
    control_device,
    refresh_device,
    sync_live_device_states,
)


api_bp = Blueprint("api", __name__, url_prefix="/api")


@api_bp.before_request
def validate_api_key():
    if request.method == "OPTIONS":
        return None
    if request.endpoint == "api.health":
        return None

    received_key = request.headers.get("X-API-Key")
    if received_key != current_app.config["API_KEY"]:
        abort(401, description="Brak poprawnego klucza API")
    return None


@api_bp.get("/health")
def health():
    return jsonify({"status": "ok", "mode": current_app.config["DEVICE_BRIDGE_MODE"]})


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
    return jsonify({"status": "ok", "device_id": device.id, "temperature_id": temp.id, "value": temp.value, "unit": temp.unit, "timestamp": temp.timestamp.isoformat()})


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
        start_time=data.get("start_time") or "18:00",
        stop_time=data.get("stop_time") or "23:00",
        is_enabled=bool(data.get("is_enabled", True)),
    )
    db.session.add(schedule)
    db.session.flush()

    for device_id in (data.get("device_ids") or []):
        db.session.add(ScheduleDevice(schedule_id=schedule.id, device_id=int(device_id)))
    for scene_id in (data.get("scene_ids") or []):
        db.session.add(ScheduleScene(schedule_id=schedule.id, scene_id=int(scene_id)))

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
    schedule.start_time = data.get("start_time") or schedule.start_time
    schedule.stop_time = data.get("stop_time") or schedule.stop_time
    schedule.is_enabled = bool(data.get("is_enabled", schedule.is_enabled))

    ScheduleDevice.query.filter_by(schedule_id=schedule.id).delete(synchronize_session=False)
    for device_id in (data.get("device_ids") or []):
        db.session.add(ScheduleDevice(schedule_id=schedule.id, device_id=int(device_id)))

    ScheduleScene.query.filter_by(schedule_id=schedule.id).delete(synchronize_session=False)
    for scene_id in (data.get("scene_ids") or []):
        db.session.add(ScheduleScene(schedule_id=schedule.id, scene_id=int(scene_id)))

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
    if not name or not devices:
        return jsonify({"error": "Scena wymaga nazwy i co najmniej jednego urządzenia."}), 400

    scene = Scene(name=name)
    db.session.add(scene)
    db.session.flush()

    for item in devices:
        target_state = item.get("target_state", "on")
        if target_state not in {"on", "off"}:
            target_state = "on"
        db.session.add(SceneDevice(scene_id=scene.id, device_id=int(item["device_id"]), target_state=target_state))

    db.session.commit()
    return jsonify(build_scene_payload(scene)), 201


@api_bp.put("/scenes/<int:scene_id>")
def update_scene(scene_id: int):
    scene = Scene.query.get_or_404(scene_id)
    data = request.get_json(silent=True) or {}
    name = (data.get("name") or "").strip()
    devices = data.get("devices") or []
    if not name or not devices:
        return jsonify({"error": "Scena wymaga nazwy i co najmniej jednego urządzenia."}), 400

    scene.name = name
    SceneDevice.query.filter_by(scene_id=scene.id).delete(synchronize_session=False)
    for item in devices:
        target_state = item.get("target_state", "on")
        if target_state not in {"on", "off"}:
            target_state = "on"
        db.session.add(SceneDevice(scene_id=scene.id, device_id=int(item["device_id"]), target_state=target_state))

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
            {"timestamp": r.timestamp.isoformat(), "value": r.value, "unit": r.unit}
            for r in records
        ],
    })


@api_bp.get("/rooms-list")
def rooms_list():
    rooms = Room.query.order_by(Room.name.asc()).all()
    return jsonify([{"id": r.id, "name": r.name} for r in rooms])


@api_bp.get("/devices-list")
def devices_list():
    devices = Device.query.filter(Device.type != "temperature_sensor").order_by(Device.name.asc()).all()
    return jsonify([{"id": d.id, "name": d.name, "room_id": d.room_id} for d in devices])
>>>>>>> c3f116c9392a2daa4b5c4cc34060426f611312c7
