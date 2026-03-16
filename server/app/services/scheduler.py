from __future__ import annotations

from datetime import datetime, timedelta

from flask import current_app

from ..extensions import db, socketio
from ..models import Schedule, Device, Temperature
from .device_service import activate_scene, control_device, sync_live_device_states, _execute_yamaha_actions


_started = False
_executed = {}
_last_temp_log: dict[int, datetime] = {}


def start_scheduler(app) -> None:
    global _started

    if _started:
        return

    _started = True
    socketio.start_background_task(_scheduler_loop, app)
    socketio.start_background_task(_temperature_logger_loop, app)
    socketio.start_background_task(_device_state_poller_loop, app)


def _scheduler_loop(app) -> None:
    while True:
        with app.app_context():
            process_due_schedules()
        socketio.sleep(20)


def _device_state_poller_loop(app) -> None:
    """Pętla w tle: cyklicznie odpytuje sprzęt w trybie live i pushuje zmiany przez Socket.IO."""
    with app.app_context():
        interval = app.config["DEVICE_STATE_POLL_INTERVAL"]
        mode = app.config["DEVICE_BRIDGE_MODE"]

    if mode != "live":
        # W trybie mock poller nie ma sensu — nie startujemy pętli.
        return

    while True:
        try:
            with app.app_context():
                result = sync_live_device_states()
                if result["updated"] > 0:
                    import logging
                    logging.getLogger(__name__).debug(
                        "[Poller] Zaktualizowano %d/%d urządzeń.",
                        result["updated"], result["polled"],
                    )
        except Exception as exc:
            import logging
            logging.getLogger(__name__).warning("[Poller] Błąd odpytywania stanów: %s", exc)
            try:
                with app.app_context():
                    from ..extensions import db
                    db.session.rollback()
            except Exception:
                pass
        socketio.sleep(interval)


def _temperature_logger_loop(app) -> None:
    while True:
        with app.app_context():
            _log_sensor_temperatures()
        socketio.sleep(5)


def _log_sensor_temperatures() -> None:
    from ..models import Config
    now = datetime.utcnow()
    sensors = Device.query.filter_by(type="temperature_sensor").all()
    config = Config.query.filter_by(key="sensor_log_interval").first()
    interval = int(config.value) if config and config.value.isdigit() else 5
    for sensor in sensors:
        last_time = _last_temp_log.get(sensor.id)
        if last_time is not None and (now - last_time).total_seconds() < interval:
            continue
        try:
            value = float(sensor.last_state)
        except (ValueError, TypeError):
            continue
        try:
            temp = Temperature(device_id=sensor.id, value=value, unit="C")
            db.session.add(temp)
            db.session.commit()
            _last_temp_log[sensor.id] = now
            current_app.logger.info(
                "Zalogowano temperaturę %.1f°C dla czujnika '%s' (interwał: %ds)",
                value, sensor.name, interval,
            )
        except Exception as exc:
            db.session.rollback()
            current_app.logger.warning(
                "Błąd logowania temperatury dla czujnika '%s': %s", sensor.name, exc
            )


def process_due_schedules() -> None:
    now = datetime.now()
    weekday = now.isoweekday()
    time_label = now.strftime("%H:%M")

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

    # Akcje Yamaha — na start wyłącznie zasilanie+wejście, na stop wyłącznie standby
    yamaha_actions = []
    for action in schedule.yamaha_actions:
        if state == "on":
            yamaha_actions.append(action)
        else:
            # Na stop — symuluj wyłączenie (power=standby, bez zmiany wejścia)
            from ..models import ScheduleYamahaAction
            stub = ScheduleYamahaAction.__new__(ScheduleYamahaAction)
            stub.amp = action.amp
            stub.power = "standby"
            stub.input = None
            stub.volume = None
            yamaha_actions.append(stub)

    _execute_yamaha_actions(yamaha_actions, source=f"schedule:{schedule.name}")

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
