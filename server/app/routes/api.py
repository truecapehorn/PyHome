from __future__ import annotations

from flask import Blueprint, abort, current_app, jsonify, request

from ..models import Device, DeviceLog, Scene, Schedule
from ..services.device_service import (
    activate_scene,
    build_dashboard_payload,
    build_device_payload,
    build_log_payload,
    build_schedule_payload,
    control_device,
    refresh_device,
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


@api_bp.get("/scenes")
def scenes():
    return jsonify(build_dashboard_payload()["scenes"])


@api_bp.post("/scenes/<int:scene_id>/activate")
def activate_scene_route(scene_id: int):
    scene = Scene.query.get_or_404(scene_id)
    payload = request.get_json(silent=True) or {}
    state = payload.get("state")
    if state is not None and state not in {"on", "off"}:
        return jsonify({"error": "Pole state musi mieć wartość 'on' albo 'off'."}), 400

    try:
        activate_scene(scene, override_state=state)
    except (RuntimeError, ValueError) as exc:
        return jsonify({"error": str(exc), "scene_id": scene.id, "scene_name": scene.name}), 502

    return jsonify({"status": "ok", "scene": scene.name, "state": state})


@api_bp.get("/schedules")
def schedules():
    records = Schedule.query.order_by(Schedule.name.asc()).all()
    return jsonify([build_schedule_payload(record) for record in records])
