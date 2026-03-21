"""
Trasy eksportu i importu backupu wszystkich danych domu.

Backup obejmuje: konfigurację, domy, pomieszczenia, urządzenia, amplitunery Yamaha,
sceny, harmonogramy, grupy urządzeń, automatyzacje i ustawienia (bez logów historycznych).

Format pliku: JSON z wersją schematu i sygnaturą czasową.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from urllib.parse import urlsplit

from flask import Blueprint, Response, flash, redirect, render_template, request, url_for

from ..extensions import db
from ..models import (
    Automation,
    AutomationAction,
    Config,
    Device,
    DeviceGroup,
    DeviceGroupMember,
    DeviceLog,
    Home,
    Room,
    Scene,
    SceneDevice,
    SceneYamahaAction,
    Schedule,
    ScheduleDevice,
    ScheduleScene,
    ScheduleYamahaAction,
    Setting,
    Temperature,
    User,
    YamahaAmp,
)
from ..services.device_service import build_dashboard_payload

backup_bp = Blueprint("backup", __name__, url_prefix="/backup")

BACKUP_SCHEMA_VERSION = 1


# ─── Pomocnicze ──────────────────────────────────────────────────────────────

def _model_to_dict(obj) -> dict:
    """Serializuje instancję modelu SQLAlchemy do słownika."""
    return {c.name: getattr(obj, c.name) for c in obj.__table__.columns}


def _layout_context() -> dict:
    dashboard = build_dashboard_payload()
    parsed_url = urlsplit(request.host_url)
    hostname = parsed_url.hostname or "127.0.0.1"
    client_url = f"{parsed_url.scheme}://{hostname}:5001"
    return {
        "stats": dashboard["stats"],
        "connection_mode": dashboard["connection_mode"],
        "client_url": client_url,
    }


# ─── EKSPORT ─────────────────────────────────────────────────────────────────

def _build_export_payload() -> dict:
    return {
        "schema_version": BACKUP_SCHEMA_VERSION,
        "exported_at": datetime.now(timezone.utc).isoformat(),
        # Konfiguracja i ustawienia
        "config": [_model_to_dict(x) for x in Config.query.all()],
        "settings": [_model_to_dict(x) for x in Setting.query.all()],
        "users": [_model_to_dict(x) for x in User.query.all()],
        # Infrastruktura
        "homes": [_model_to_dict(x) for x in Home.query.all()],
        "rooms": [_model_to_dict(x) for x in Room.query.all()],
        "devices": [_model_to_dict(x) for x in Device.query.all()],
        "yamaha_amps": [_model_to_dict(x) for x in YamahaAmp.query.all()],
        # Sceny i ich szczegóły
        "scenes": [_model_to_dict(x) for x in Scene.query.all()],
        "scene_devices": [_model_to_dict(x) for x in SceneDevice.query.all()],
        "scene_yamaha_actions": [_model_to_dict(x) for x in SceneYamahaAction.query.all()],
        # Harmonogramy i ich szczegóły
        "schedules": [_model_to_dict(x) for x in Schedule.query.all()],
        "schedule_devices": [_model_to_dict(x) for x in ScheduleDevice.query.all()],
        "schedule_scenes": [_model_to_dict(x) for x in ScheduleScene.query.all()],
        "schedule_yamaha_actions": [_model_to_dict(x) for x in ScheduleYamahaAction.query.all()],
        # Grupy urządzeń
        "groups": [_model_to_dict(x) for x in DeviceGroup.query.all()],
        "group_members": [_model_to_dict(x) for x in DeviceGroupMember.query.all()],
        # Automatyzacje
        "automations": [_model_to_dict(x) for x in Automation.query.all()],
        "automation_actions": [_model_to_dict(x) for x in AutomationAction.query.all()],
    }


@backup_bp.get("/export")
def export_backup():
    payload = _build_export_payload()
    raw = json.dumps(payload, default=str, ensure_ascii=False, indent=2).encode("utf-8")
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    return Response(
        raw,
        mimetype="application/json",
        headers={
            "Content-Disposition": f'attachment; filename="pyhome_backup_{ts}.json"',
            "Content-Length": len(raw),
        },
    )


# ─── IMPORT ──────────────────────────────────────────────────────────────────

class _ImportResult:
    def __init__(self):
        self.imported: int = 0
        self.updated: int = 0
        self.skipped: int = 0
        self.errors: list[str] = []
        self.warnings: list[str] = []

    @property
    def total_processed(self) -> int:
        return self.imported + self.updated + self.skipped

    def err(self, msg: str):
        self.errors.append(msg)

    def warn(self, msg: str):
        self.warnings.append(msg)


def _clear_all_data(result: _ImportResult) -> None:
    """Kasuje WSZYSTKIE dane konfiguracyjne w poprawnej kolejności FK."""
    tables_in_order = [
        AutomationAction, Automation,
        DeviceGroupMember, DeviceGroup,
        ScheduleYamahaAction, ScheduleScene, ScheduleDevice, Schedule,
        SceneYamahaAction, SceneDevice, Scene,
        YamahaAmp,
        DeviceLog, Temperature,
        Device,
        Room,
        Home,
        Config, Setting, User,
    ]
    try:
        for model in tables_in_order:
            model.query.delete(synchronize_session=False)
        db.session.commit()
    except Exception as exc:
        result.warn(f"Błąd podczas czyszczenia danych: {exc}")
        db.session.rollback()


def _import_config(data: dict, result: _ImportResult) -> None:
    for rec in (data.get("config") or []):
        try:
            existing = Config.query.filter_by(key=rec["key"]).first()
            if existing:
                existing.value = rec.get("value", existing.value)
                existing.description = rec.get("description", existing.description)
                result.updated += 1
            else:
                db.session.add(Config(
                    key=rec["key"],
                    value=rec.get("value", ""),
                    description=rec.get("description"),
                ))
                result.imported += 1
            db.session.commit()
        except Exception as exc:
            result.err(f"[Config] key={rec.get('key')}: {exc}")
            db.session.rollback()


def _import_settings(data: dict, result: _ImportResult) -> None:
    for rec in (data.get("settings") or []):
        try:
            existing = Setting.query.filter_by(key=rec["key"]).first()
            if existing:
                existing.value = rec.get("value", existing.value)
                result.updated += 1
            else:
                db.session.add(Setting(key=rec["key"], value=rec.get("value", "")))
                result.imported += 1
            db.session.commit()
        except Exception as exc:
            result.err(f"[Settings] key={rec.get('key')}: {exc}")
            db.session.rollback()


def _import_users(data: dict, result: _ImportResult) -> None:
    for rec in (data.get("users") or []):
        try:
            existing = User.query.get(rec["id"])
            if existing:
                for field in ["username", "role"]:
                    if field in rec:
                        setattr(existing, field, rec[field])
                # Hasło aktualizujemy tylko gdy jest w backupie (zachowanie bezpieczeństwa)
                if rec.get("password_hash"):
                    existing.password_hash = rec["password_hash"]
                result.updated += 1
            else:
                db.session.add(User(
                    username=rec.get("username", f"user_{rec['id']}"),
                    password_hash=rec.get("password_hash", ""),
                    role=rec.get("role", "user"),
                ))
                result.imported += 1
            db.session.commit()
        except Exception as exc:
            result.err(f"[User] ID={rec.get('id')}: {exc}")
            db.session.rollback()


def _import_homes(data: dict, result: _ImportResult) -> dict[int, int]:
    """Zwraca mapowanie old_id → new_id."""
    id_map: dict[int, int] = {}
    for rec in (data.get("homes") or []):
        try:
            old_id = rec["id"]
            existing = Home.query.get(old_id)
            if existing:
                for field in ["name", "address", "country", "city", "postal_code",
                              "street", "house_number", "apartment"]:
                    if field in rec:
                        setattr(existing, field, rec[field])
                db.session.commit()
                id_map[old_id] = existing.id
                result.updated += 1
            else:
                home = Home(
                    name=rec.get("name", "Dom"),
                    address=rec.get("address", ""),
                    country=rec.get("country"),
                    city=rec.get("city"),
                    postal_code=rec.get("postal_code"),
                    street=rec.get("street"),
                    house_number=rec.get("house_number"),
                    apartment=rec.get("apartment"),
                )
                db.session.add(home)
                db.session.commit()
                id_map[old_id] = home.id
                result.imported += 1
        except Exception as exc:
            result.err(f"[Home] ID={rec.get('id')}: {exc}")
            db.session.rollback()
    return id_map


def _import_rooms(data: dict, home_map: dict, result: _ImportResult) -> dict[int, int]:
    id_map: dict[int, int] = {}
    for rec in (data.get("rooms") or []):
        try:
            old_id = rec["id"]
            old_home_id = rec.get("home_id")
            new_home_id = home_map.get(old_home_id, old_home_id)

            if Home.query.get(new_home_id) is None:
                result.warn(f"[Room] ID={old_id}: brak domu home_id={new_home_id} — pomijam")
                result.skipped += 1
                continue

            existing = Room.query.get(old_id)
            if existing:
                for field in ["name", "type"]:
                    if field in rec:
                        setattr(existing, field, rec[field])
                existing.home_id = new_home_id
                db.session.commit()
                id_map[old_id] = existing.id
                result.updated += 1
            else:
                room = Room(
                    home_id=new_home_id,
                    name=rec.get("name", "Pomieszczenie"),
                    type=rec.get("type", "generic"),
                )
                db.session.add(room)
                db.session.commit()
                id_map[old_id] = room.id
                result.imported += 1
        except Exception as exc:
            result.err(f"[Room] ID={rec.get('id')}: {exc}")
            db.session.rollback()
    return id_map


def _import_devices(data: dict, room_map: dict, result: _ImportResult) -> dict[int, int]:
    id_map: dict[int, int] = {}
    for rec in (data.get("devices") or []):
        try:
            old_id = rec["id"]
            old_room_id = rec.get("room_id")
            new_room_id = room_map.get(old_room_id, old_room_id)

            if Room.query.get(new_room_id) is None:
                result.warn(f"[Device] ID={old_id}: brak pomieszczenia room_id={new_room_id} — pomijam")
                result.skipped += 1
                continue

            existing = Device.query.get(old_id)
            if existing:
                for field in ["name", "type", "protocol", "ip_address", "port",
                              "address_index", "last_state", "priority",
                              "controller_model", "controller_name", "enabled",
                              "capabilities", "meta"]:
                    if field in rec:
                        setattr(existing, field, rec[field])
                existing.room_id = new_room_id
                db.session.commit()
                id_map[old_id] = existing.id
                result.updated += 1
            else:
                device = Device(
                    room_id=new_room_id,
                    name=rec.get("name", "Urządzenie"),
                    type=rec.get("type", "relay"),
                    protocol=rec.get("protocol", "rest_http"),
                    ip_address=rec.get("ip_address", ""),
                    port=int(rec.get("port") or 80),
                    address_index=int(rec.get("address_index") or 0),
                    last_state=rec.get("last_state", "unknown"),
                    priority=int(rec.get("priority") or 5),
                    controller_model=rec.get("controller_model") or "",
                    controller_name=rec.get("controller_name") or "",
                    enabled=bool(rec.get("enabled", True)),
                    capabilities=rec.get("capabilities") or [],
                    meta=rec.get("meta") or {},
                )
                db.session.add(device)
                db.session.commit()
                id_map[old_id] = device.id
                result.imported += 1
        except Exception as exc:
            result.err(f"[Device] ID={rec.get('id')}: {exc}")
            db.session.rollback()
    return id_map


def _import_yamaha(data: dict, result: _ImportResult) -> dict[int, int]:
    id_map: dict[int, int] = {}
    for rec in (data.get("yamaha_amps") or []):
        try:
            old_id = rec["id"]
            existing = YamahaAmp.query.get(old_id)
            if existing:
                for field in ["name", "ip_address", "port", "last_power",
                              "last_volume", "last_input", "last_mute", "last_tuner_freq"]:
                    if field in rec:
                        setattr(existing, field, rec[field])
                db.session.commit()
                id_map[old_id] = existing.id
                result.updated += 1
            else:
                amp = YamahaAmp(
                    name=rec.get("name", "Yamaha"),
                    ip_address=rec.get("ip_address", ""),
                    port=int(rec.get("port") or 80),
                    last_power=rec.get("last_power", "standby"),
                    last_volume=int(rec.get("last_volume") or -300),
                    last_input=rec.get("last_input", "HDMI1"),
                    last_mute=bool(rec.get("last_mute", False)),
                    last_tuner_freq=rec.get("last_tuner_freq", "100.0"),
                )
                db.session.add(amp)
                db.session.commit()
                id_map[old_id] = amp.id
                result.imported += 1
        except Exception as exc:
            result.err(f"[YamahaAmp] ID={rec.get('id')}: {exc}")
            db.session.rollback()
    return id_map


def _import_scenes(data: dict, device_map: dict, yamaha_map: dict, result: _ImportResult) -> dict[int, int]:
    scene_map: dict[int, int] = {}

    # Nagłówki scen
    for rec in (data.get("scenes") or []):
        try:
            old_id = rec["id"]
            existing = Scene.query.get(old_id)
            if existing:
                if "name" in rec:
                    existing.name = rec["name"]
                db.session.commit()
                scene_map[old_id] = existing.id
                result.updated += 1
            else:
                scene = Scene(name=rec.get("name", "Scena"))
                db.session.add(scene)
                db.session.commit()
                scene_map[old_id] = scene.id
                result.imported += 1
        except Exception as exc:
            result.err(f"[Scene] ID={rec.get('id')}: {exc}")
            db.session.rollback()

    # Powiązania urządzeń ze scenami
    for rec in (data.get("scene_devices") or []):
        try:
            new_scene_id = scene_map.get(rec.get("scene_id"), rec.get("scene_id"))
            new_device_id = device_map.get(rec.get("device_id"), rec.get("device_id"))

            if Scene.query.get(new_scene_id) is None:
                result.warn(f"[SceneDevice] brak sceny scene_id={new_scene_id} — pomijam")
                result.skipped += 1
                continue
            if Device.query.get(new_device_id) is None:
                result.warn(f"[SceneDevice] brak urządzenia device_id={new_device_id} — pomijam")
                result.skipped += 1
                continue

            existing = SceneDevice.query.filter_by(
                scene_id=new_scene_id, device_id=new_device_id
            ).first()
            if existing:
                existing.target_state = rec.get("target_state", existing.target_state)
                result.updated += 1
            else:
                db.session.add(SceneDevice(
                    scene_id=new_scene_id,
                    device_id=new_device_id,
                    target_state=rec.get("target_state", "on"),
                ))
                result.imported += 1
            db.session.commit()
        except Exception as exc:
            result.err(f"[SceneDevice]: {exc}")
            db.session.rollback()

    # Akcje Yamaha w scenach
    for rec in (data.get("scene_yamaha_actions") or []):
        try:
            new_scene_id = scene_map.get(rec.get("scene_id"), rec.get("scene_id"))
            new_amp_id = yamaha_map.get(rec.get("amp_id"), rec.get("amp_id"))

            if Scene.query.get(new_scene_id) is None:
                result.warn(f"[SceneYamahaAction] brak sceny scene_id={new_scene_id} — pomijam")
                result.skipped += 1
                continue
            if YamahaAmp.query.get(new_amp_id) is None:
                result.warn(f"[SceneYamahaAction] brak amplitunera amp_id={new_amp_id} — pomijam")
                result.skipped += 1
                continue

            db.session.add(SceneYamahaAction(
                scene_id=new_scene_id,
                amp_id=new_amp_id,
                power=rec.get("power", "on"),
                input=rec.get("input"),
                volume=rec.get("volume"),
                tuner_freq=rec.get("tuner_freq"),
            ))
            db.session.commit()
            result.imported += 1
        except Exception as exc:
            result.err(f"[SceneYamahaAction]: {exc}")
            db.session.rollback()

    return scene_map


def _import_schedules(
    data: dict, room_map: dict, device_map: dict, scene_map: dict, yamaha_map: dict,
    result: _ImportResult,
) -> None:
    schedule_map: dict[int, int] = {}

    # Nagłówki harmonogramów
    for rec in (data.get("schedules") or []):
        try:
            old_id = rec["id"]
            old_room_id = rec.get("room_id")
            new_room_id = room_map.get(old_room_id, old_room_id) if old_room_id else None

            existing = Schedule.query.get(old_id)
            if existing:
                for field in ["name", "week_day", "start_time", "start_type", "start_offset",
                              "stop_time", "stop_type", "stop_offset", "is_enabled"]:
                    if field in rec:
                        setattr(existing, field, rec[field])
                existing.room_id = new_room_id
                db.session.commit()
                schedule_map[old_id] = existing.id
                result.updated += 1
            else:
                schedule = Schedule(
                    room_id=new_room_id,
                    name=rec.get("name", "Harmonogram"),
                    week_day=rec.get("week_day", "1-7"),
                    start_time=rec.get("start_time", "00:00"),
                    start_type=rec.get("start_type", "time"),
                    start_offset=int(rec.get("start_offset") or 0),
                    stop_time=rec.get("stop_time", "00:00"),
                    stop_type=rec.get("stop_type", "time"),
                    stop_offset=int(rec.get("stop_offset") or 0),
                    is_enabled=bool(rec.get("is_enabled", True)),
                )
                db.session.add(schedule)
                db.session.commit()
                schedule_map[old_id] = schedule.id
                result.imported += 1
        except Exception as exc:
            result.err(f"[Schedule] ID={rec.get('id')}: {exc}")
            db.session.rollback()

    # Urządzenia w harmonogramach
    for rec in (data.get("schedule_devices") or []):
        try:
            new_sched_id = schedule_map.get(rec.get("schedule_id"), rec.get("schedule_id"))
            new_device_id = device_map.get(rec.get("device_id"), rec.get("device_id"))

            if Schedule.query.get(new_sched_id) is None:
                result.warn(f"[ScheduleDevice] brak harmonogramu schedule_id={new_sched_id} — pomijam")
                result.skipped += 1
                continue
            if Device.query.get(new_device_id) is None:
                result.warn(f"[ScheduleDevice] brak urządzenia device_id={new_device_id} — pomijam")
                result.skipped += 1
                continue

            existing = ScheduleDevice.query.filter_by(
                schedule_id=new_sched_id, device_id=new_device_id
            ).first()
            if existing:
                tb = rec.get("target_brightness")
                if tb is not None:
                    existing.target_brightness = tb
                result.updated += 1
            else:
                db.session.add(ScheduleDevice(
                    schedule_id=new_sched_id,
                    device_id=new_device_id,
                    target_brightness=rec.get("target_brightness"),
                ))
                result.imported += 1
            db.session.commit()
        except Exception as exc:
            result.err(f"[ScheduleDevice]: {exc}")
            db.session.rollback()

    # Sceny w harmonogramach
    for rec in (data.get("schedule_scenes") or []):
        try:
            new_sched_id = schedule_map.get(rec.get("schedule_id"), rec.get("schedule_id"))
            new_scene_id = scene_map.get(rec.get("scene_id"), rec.get("scene_id"))

            if Schedule.query.get(new_sched_id) is None:
                result.warn(f"[ScheduleScene] brak harmonogramu schedule_id={new_sched_id} — pomijam")
                result.skipped += 1
                continue
            if Scene.query.get(new_scene_id) is None:
                result.warn(f"[ScheduleScene] brak sceny scene_id={new_scene_id} — pomijam")
                result.skipped += 1
                continue

            existing = ScheduleScene.query.filter_by(
                schedule_id=new_sched_id, scene_id=new_scene_id
            ).first()
            if not existing:
                db.session.add(ScheduleScene(schedule_id=new_sched_id, scene_id=new_scene_id))
                db.session.commit()
                result.imported += 1
            else:
                result.skipped += 1
        except Exception as exc:
            result.err(f"[ScheduleScene]: {exc}")
            db.session.rollback()

    # Akcje Yamaha w harmonogramach
    for rec in (data.get("schedule_yamaha_actions") or []):
        try:
            new_sched_id = schedule_map.get(rec.get("schedule_id"), rec.get("schedule_id"))
            new_amp_id = yamaha_map.get(rec.get("amp_id"), rec.get("amp_id"))

            if Schedule.query.get(new_sched_id) is None:
                result.warn(f"[ScheduleYamahaAction] brak harmonogramu schedule_id={new_sched_id} — pomijam")
                result.skipped += 1
                continue
            if YamahaAmp.query.get(new_amp_id) is None:
                result.warn(f"[ScheduleYamahaAction] brak amplitunera amp_id={new_amp_id} — pomijam")
                result.skipped += 1
                continue

            db.session.add(ScheduleYamahaAction(
                schedule_id=new_sched_id,
                amp_id=new_amp_id,
                power=rec.get("power", "on"),
                input=rec.get("input"),
                volume=rec.get("volume"),
                tuner_freq=rec.get("tuner_freq"),
            ))
            db.session.commit()
            result.imported += 1
        except Exception as exc:
            result.err(f"[ScheduleYamahaAction]: {exc}")
            db.session.rollback()


def _import_groups(data: dict, device_map: dict, result: _ImportResult) -> None:
    group_map: dict[int, int] = {}

    for rec in (data.get("groups") or []):
        try:
            old_id = rec["id"]
            existing = DeviceGroup.query.get(old_id)
            if existing:
                if "name" in rec:
                    existing.name = rec["name"]
                db.session.commit()
                group_map[old_id] = existing.id
                result.updated += 1
            else:
                group = DeviceGroup(name=rec.get("name", "Grupa"))
                db.session.add(group)
                db.session.commit()
                group_map[old_id] = group.id
                result.imported += 1
        except Exception as exc:
            result.err(f"[DeviceGroup] ID={rec.get('id')}: {exc}")
            db.session.rollback()

    for rec in (data.get("group_members") or []):
        try:
            new_group_id = group_map.get(rec.get("group_id"), rec.get("group_id"))
            new_device_id = device_map.get(rec.get("device_id"), rec.get("device_id"))

            if DeviceGroup.query.get(new_group_id) is None:
                result.warn(f"[DeviceGroupMember] brak grupy group_id={new_group_id} — pomijam")
                result.skipped += 1
                continue
            if Device.query.get(new_device_id) is None:
                result.warn(f"[DeviceGroupMember] brak urządzenia device_id={new_device_id} — pomijam")
                result.skipped += 1
                continue

            existing = DeviceGroupMember.query.filter_by(
                group_id=new_group_id, device_id=new_device_id
            ).first()
            if not existing:
                db.session.add(DeviceGroupMember(group_id=new_group_id, device_id=new_device_id))
                db.session.commit()
                result.imported += 1
            else:
                result.skipped += 1
        except Exception as exc:
            result.err(f"[DeviceGroupMember]: {exc}")
            db.session.rollback()


def _import_automations(data: dict, device_map: dict, result: _ImportResult) -> None:
    automation_map: dict[int, int] = {}

    for rec in (data.get("automations") or []):
        try:
            old_id = rec["id"]
            old_trigger_id = rec.get("trigger_device_id")
            new_trigger_id = device_map.get(old_trigger_id, old_trigger_id)

            if Device.query.get(new_trigger_id) is None:
                result.warn(
                    f"[Automation] ID={old_id}: brak urządzenia wyzwalacza "
                    f"device_id={new_trigger_id} — pomijam"
                )
                result.skipped += 1
                continue

            existing = Automation.query.get(old_id)
            if existing:
                for field in ["name", "is_enabled", "trigger_type", "trigger_value"]:
                    if field in rec:
                        setattr(existing, field, rec[field])
                existing.trigger_device_id = new_trigger_id
                db.session.commit()
                automation_map[old_id] = existing.id
                result.updated += 1
            else:
                auto = Automation(
                    name=rec.get("name", "Automatyzacja"),
                    is_enabled=bool(rec.get("is_enabled", True)),
                    trigger_type=rec.get("trigger_type", "device_on"),
                    trigger_device_id=new_trigger_id,
                    trigger_value=rec.get("trigger_value"),
                )
                db.session.add(auto)
                db.session.commit()
                automation_map[old_id] = auto.id
                result.imported += 1
        except Exception as exc:
            result.err(f"[Automation] ID={rec.get('id')}: {exc}")
            db.session.rollback()

    for rec in (data.get("automation_actions") or []):
        try:
            new_auto_id = automation_map.get(rec.get("automation_id"), rec.get("automation_id"))
            new_device_id = device_map.get(rec.get("device_id"), rec.get("device_id"))

            if Automation.query.get(new_auto_id) is None:
                result.warn(
                    f"[AutomationAction] brak automatyzacji automation_id={new_auto_id} — pomijam"
                )
                result.skipped += 1
                continue
            if Device.query.get(new_device_id) is None:
                result.warn(
                    f"[AutomationAction] brak urządzenia device_id={new_device_id} — pomijam"
                )
                result.skipped += 1
                continue

            db.session.add(AutomationAction(
                automation_id=new_auto_id,
                device_id=new_device_id,
                target_state=rec.get("target_state", "on"),
            ))
            db.session.commit()
            result.imported += 1
        except Exception as exc:
            result.err(f"[AutomationAction]: {exc}")
            db.session.rollback()


def _run_import(data: dict, clear_existing: bool) -> _ImportResult:
    result = _ImportResult()

    schema_ver = data.get("schema_version")
    if schema_ver != BACKUP_SCHEMA_VERSION:
        result.warn(
            f"Wersja schematu backupu ({schema_ver}) różni się od aktualnej "
            f"({BACKUP_SCHEMA_VERSION}). Próba importu mimo różnicy."
        )

    if clear_existing:
        _clear_all_data(result)

    home_map = _import_homes(data, result)
    room_map = _import_rooms(data, home_map, result)
    device_map = _import_devices(data, room_map, result)
    yamaha_map = _import_yamaha(data, result)
    _import_config(data, result)
    _import_settings(data, result)
    _import_users(data, result)
    scene_map = _import_scenes(data, device_map, yamaha_map, result)
    _import_schedules(data, room_map, device_map, scene_map, yamaha_map, result)
    _import_groups(data, device_map, result)
    _import_automations(data, device_map, result)

    return result


# ─── TRASY ───────────────────────────────────────────────────────────────────

@backup_bp.get("/")
def backup_page():
    return render_template("admin/backup.html", import_result=None, **_layout_context())


@backup_bp.post("/import")
def import_backup():
    file = request.files.get("backup_file")
    if not file or not file.filename:
        flash("Nie wybrano pliku backupu.", "error")
        return redirect(url_for("backup.backup_page"))

    filename = file.filename.lower()
    if not filename.endswith(".json"):
        flash("Plik musi mieć rozszerzenie .json", "error")
        return redirect(url_for("backup.backup_page"))

    try:
        raw = file.read()
        data = json.loads(raw.decode("utf-8"))
    except Exception as exc:
        flash(f"Nieprawidłowy plik JSON: {exc}", "error")
        return redirect(url_for("backup.backup_page"))

    if not isinstance(data, dict):
        flash("Plik JSON ma nieprawidłową strukturę (oczekiwano obiektu).", "error")
        return redirect(url_for("backup.backup_page"))

    clear_existing = request.form.get("clear_existing") == "1"
    import_result = _run_import(data, clear_existing=clear_existing)

    return render_template(
        "admin/backup.html",
        import_result=import_result,
        **_layout_context(),
    )
