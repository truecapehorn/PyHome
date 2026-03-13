from __future__ import annotations

from datetime import datetime, timedelta

from flask import current_app

from ..extensions import db, socketio
from ..models import Schedule, Device, Temperature
from .device_service import activate_scene, control_device


_started = False
_executed = {}


def start_scheduler(app) -> None:
    global _started

    if _started:
        return

    _started = True
    socketio.start_background_task(_scheduler_loop, app)


def _scheduler_loop(app) -> None:
    while True:
        with app.app_context():
            process_due_schedules()
        socketio.sleep(20)


def process_due_schedules() -> None:
    now = datetime.now()
    weekday = now.isoweekday()
    time_label = now.strftime("%H:%M")

    # --- Automatyczne logowanie temperatury ---
    sensors = Device.query.filter_by(type="temperature_sensor").all()
    for sensor in sensors:
        interval = (sensor.meta or {}).get("refresh_interval_seconds", 45)
        last_temp = sensor.temperatures[0] if sensor.temperatures else None
        last_time = last_temp.timestamp if last_temp else None
        if not last_time or (now - last_time).total_seconds() >= interval:
            try:
                # Odczytaj aktualną temperaturę z czujnika
                value = float(sensor.last_state) if sensor.last_state not in (None, "unknown") else None
                if value is not None:
                    temp = Temperature(device_id=sensor.id, value=value, unit="C")
                    db.session.add(temp)
                    db.session.commit()
            except Exception as e:
                current_app.logger.warning(f"Błąd logowania temperatury dla czujnika {sensor.name}: {e}")
    # --- Koniec logowania temperatury ---

    for schedule in Schedule.query.filter_by(is_enabled=True).all():
        if not weekday_matches(schedule.week_day, weekday):
            continue

        if time_label == schedule.start_time:
            _run_schedule(schedule, "on", time_label)
        elif time_label == schedule.stop_time:
            _run_schedule(schedule, "off", time_label)

    prune_before = now - timedelta(minutes=5)
    expired_keys = [key for key, executed_at in _executed.items() if executed_at < prune_before]
    for key in expired_keys:
        _executed.pop(key, None)


def _run_schedule(schedule: Schedule, state: str, time_label: str) -> None:
    marker = f"{schedule.id}:{state}:{time_label}:{datetime.now().date().isoformat()}"
    if marker in _executed:
        return

    current_app.logger.info("Uruchomienie harmonogramu %s -> %s", schedule.name, state)
    for link in schedule.devices:
        control_device(link.device, "set_state", state, source=f"schedule:{schedule.name}")

    if state == "on":
        for scene_link in schedule.scenes:
            activate_scene(scene_link.scene, source=f"schedule:{schedule.name}:scene")

    _executed[marker] = datetime.now()


def weekday_matches(spec: str, weekday: int) -> bool:
    parts = [part.strip() for part in spec.split(",") if part.strip()]
    for part in parts:
        if "-" in part:
            start_day, end_day = part.split("-", 1)
            if int(start_day) <= weekday <= int(end_day):
                return True
        elif int(part) == weekday:
            return True
    return False
