from __future__ import annotations

import time
from datetime import datetime, timedelta

from flask import current_app

from ..extensions import db, socketio
from ..models import Schedule, Device, Temperature
from .device_service import activate_scene, control_device, sync_live_device_states, _execute_yamaha_actions, _execute_mibox_actions, build_yamaha_payload, build_mibox_payload, evaluate_automations_for_temperature
from . import comm_logger


_started = False
_executed = {}
_last_temp_log: dict[int, datetime] = {}

# Backoff dla MI Box: device_id → timestamp (float) do kiedy pomijamy polling.
# Gdy urządzenie jest nieosiągalne, kolejna próba za MIBOX_BACKOFF_SECONDS.
_mibox_offline_until: dict[int, float] = {}
MIBOX_BACKOFF_SECONDS = 60


def start_scheduler(app) -> None:
    global _started

    if _started:
        return

    _started = True
    socketio.start_background_task(_scheduler_loop, app)
    socketio.start_background_task(_temperature_logger_loop, app)
    socketio.start_background_task(_device_state_poller_loop, app)
    socketio.start_background_task(_yamaha_poller_loop, app)
    socketio.start_background_task(_mibox_poller_loop, app)
    socketio.start_background_task(_weather_poller_loop, app)
    socketio.start_background_task(_auto_off_loop, app)


def _scheduler_loop(app) -> None:
    while True:
        with app.app_context():
            process_due_schedules()
        socketio.sleep(20)


def _device_state_poller_loop(app) -> None:
    """Pętla w tle: cyklicznie odpytuje sprzęt w trybie live i pushuje zmiany przez Socket.IO."""
    with app.app_context():
        mode = app.config["DEVICE_BRIDGE_MODE"]

    if mode != "live":
        # W trybie mock poller nie ma sensu — nie startujemy pętli.
        return

    while True:
        try:
            with app.app_context():
                from .device_service import _get_config_int
                interval = _get_config_int("device_state_poll_interval", 2)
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
            interval = 2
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
            from ..models import Config
            temp_cfg   = Config.query.filter_by(key="sensor_log_interval").first()
            meter_cfg  = Config.query.filter_by(key="meter_log_interval").first()
            temp_s  = int(temp_cfg.value)  if temp_cfg  and temp_cfg.value.isdigit()  else 5
            meter_s = int(meter_cfg.value) if meter_cfg and meter_cfg.value.isdigit() else 30
            sleep_s = max(1, min(temp_s, meter_s))
        socketio.sleep(sleep_s)


def _yamaha_poller_loop(app) -> None:
    """Pętla w tle: co 30 s odpytuje amplitunery i pushuje zmiany przez Socket.IO."""
    with app.app_context():
        mode = app.config["DEVICE_BRIDGE_MODE"]

    if mode != "live":
        return

    while True:
        try:
            with app.app_context():
                _poll_yamaha_states()
        except Exception as exc:
            import logging
            logging.getLogger(__name__).warning("[YamahaPoller] Błąd: %s", exc)
            try:
                with app.app_context():
                    db.session.rollback()
            except Exception:
                pass
        socketio.sleep(5)


def _poll_yamaha_states() -> None:
    """Odpytuje wszystkie amplitunery o stan i emituje yamaha:update jeśli się zmienił."""
    from ..models import YamahaAmp
    from . import yamaha as ym_svc

    amps = YamahaAmp.query.all()
    for amp in amps:
        try:
            status = ym_svc.get_status(amp)
            # Jeśli wejście to TUNER — odczytaj też częstotliwość
            tuner_freq = getattr(amp, "last_tuner_freq", "100.0") or "100.0"
            if status["input"] == "TUNER":
                tuner_freq = ym_svc.get_tuner_freq(amp)

            changed = (
                amp.last_power != status["power"]
                or amp.last_input != status["input"]
                or abs((amp.last_volume or 0) - status["volume_api"]) > 5
                or amp.last_mute != status["mute"]
                or (status["input"] == "TUNER" and tuner_freq != (getattr(amp, "last_tuner_freq", "100.0") or "100.0"))
            )
            if changed:
                amp.last_power = status["power"]
                amp.last_input = status["input"]
                amp.last_volume = status["volume_api"]
                amp.last_mute = status["mute"]
                if status["input"] == "TUNER":
                    amp.last_tuner_freq = tuner_freq
                db.session.commit()
                socketio.emit("yamaha:update", build_yamaha_payload(amp))
        except Exception as exc:
            import logging
            logging.getLogger(__name__).debug(
                "[YamahaPoller] Błąd odpytywania %s: %s", amp.name, exc
            )


def _mibox_poller_loop(app) -> None:
    """Pętla w tle: co 10 s odpytuje odtwarzacze MI Box o stan i pushuje przez Socket.IO."""
    with app.app_context():
        mode = app.config["DEVICE_BRIDGE_MODE"]

    if mode != "live":
        return

    while True:
        try:
            with app.app_context():
                _poll_mibox_states()
        except Exception as exc:
            import logging
            logging.getLogger(__name__).warning("[MiBoxPoller] Błąd: %s", exc)
            try:
                with app.app_context():
                    db.session.rollback()
            except Exception:
                pass
        socketio.sleep(10)


def _poll_mibox_states() -> None:
    """Odpytuje wszystkie urządzenia MI Box o stan zasilania i emituje mibox:update przy zmianie."""
    from ..models import MiBox
    from . import mibox as mb_svc
    from .device_service import build_mibox_payload

    now = time.monotonic()
    devices = MiBox.query.all()
    for device in devices:
        # Pomiń polling gdy urządzenie jest w backoffie (było niedostępne)
        backoff_until = _mibox_offline_until.get(device.id, 0)
        if now < backoff_until:
            continue
        try:
            status = mb_svc.get_status(device, log_ok=False)
            if status.get("unreachable"):
                # Urządzenie nieosiągalne — ustaw backoff i pomiń dalsze przetwarzanie
                _mibox_offline_until[device.id] = now + MIBOX_BACKOFF_SECONDS
                continue
            # Urządzenie odpowiedziało — usuń backoff
            _mibox_offline_until.pop(device.id, None)
            changed = False
            if device.last_power != status["power"]:
                device.last_power = status["power"]
                changed = True
            new_vol = status.get("volume")
            if new_vol is not None and device.last_volume != new_vol:
                device.last_volume = new_vol
                changed = True
            if changed:
                db.session.commit()
                socketio.emit("mibox:update", build_mibox_payload(device))
        except Exception as exc:
            import logging
            logging.getLogger(__name__).debug(
                "[MiBoxPoller] Błąd odpytywania %s: %s", device.name, exc
            )


def _log_sensor_temperatures() -> None:
    from ..models import Config
    from flask import current_app as _app
    from .device_service import create_device_error_log
    now = datetime.utcnow()
    sensors = Device.query.filter(Device.type.in_(("temperature_sensor", "analog_sensor"))).all()
    temp_config  = Config.query.filter_by(key="sensor_log_interval").first()
    meter_config = Config.query.filter_by(key="meter_log_interval").first()
    temp_interval  = int(temp_config.value)  if temp_config  and temp_config.value.isdigit()  else 5
    meter_interval = int(meter_config.value) if meter_config and meter_config.value.isdigit() else 30
    mode = _app.config.get("DEVICE_BRIDGE_MODE", "mock")
    for sensor in sensors:
        # Pomijaj czujniki wyłączone (tryb serwisowy)
        if not getattr(sensor, "enabled", True):
            continue
        interval = meter_interval if sensor.type == "analog_sensor" else temp_interval
        last_time = _last_temp_log.get(sensor.id)
        if last_time is not None and (now - last_time).total_seconds() < interval:
            continue

        # W trybie live odczytaj aktualną temperaturę z hardware
        # refresh_device NIE zapisuje już DeviceLog dla czujników temp — tylko aktualizuje last_state
        if mode == "live":
            try:
                from .device_service import refresh_device
                refresh_device(sensor, source="scheduler:temp")
                db.session.refresh(sensor)
            except Exception as exc:
                current_app.logger.error(
                    "[TempLogger] Błąd komunikacji z czujnikiem '%s' (%s:%s): %s",
                    sensor.name,
                    getattr(sensor, "ip_address", "?"),
                    getattr(sensor, "port", "?"),
                    exc,
                )
                # Błąd komunikacji z czujnikiem zapisujemy do DeviceLog żeby był widoczny w UI
                try:
                    create_device_error_log(sensor, str(exc), source="scheduler:temp")
                    db.session.commit()
                except Exception:
                    db.session.rollback()
                continue

        try:
            value = float(sensor.last_state)
        except (ValueError, TypeError):
            current_app.logger.debug(
                "[TempLogger] Czujnik '%s' nie ma wartości liczbowej w last_state: %r",
                sensor.name, sensor.last_state,
            )
            continue
        try:
            unit = (sensor.meta or {}).get("value_unit", "C") or "C"
            temp = Temperature(device_id=sensor.id, value=value, unit=unit)
            db.session.add(temp)
            db.session.commit()
            _last_temp_log[sensor.id] = now
            # Sprawdź automatyzacje temperaturowe po odczycie czujnika
            try:
                evaluate_automations_for_temperature(sensor, value)
            except Exception as exc:
                current_app.logger.error(
                    "[TempLogger] Błąd ewaluacji automatyzacji dla '%s': %s",
                    sensor.name, exc, exc_info=True,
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

        start_trigger = _resolve_trigger_time(
            getattr(schedule, "start_type", "time"),
            schedule.start_time,
            getattr(schedule, "start_offset", 0),
        )
        stop_trigger = _resolve_trigger_time(
            getattr(schedule, "stop_type", "time"),
            schedule.stop_time,
            getattr(schedule, "stop_offset", 0),
        )

        if start_trigger and time_label == start_trigger:
            start_action = getattr(schedule, "start_action", "on") or "on"
            _run_schedule(schedule, start_action, time_label)
        elif stop_trigger and time_label == stop_trigger:
            _run_schedule(schedule, "off", time_label)

    prune_before = now - timedelta(minutes=5)
    expired_keys = [key for key, executed_at in _executed.items() if executed_at < prune_before]
    for key in expired_keys:
        _executed.pop(key, None)


def _resolve_trigger_time(trigger_type: str, base_time: str, offset_minutes: int) -> str | None:
    """Oblicza czas HH:MM dla wyzwalacza (godzina stała / wschód / zachód słońca)."""
    if trigger_type == "none":
        return None

    if trigger_type == "time":
        return base_time

    from .weather import get_sun_times_today
    sun = get_sun_times_today()
    if sun is None:
        return None  # brak danych pogodowych – nie uruchamiamy

    base_str = sun.get("sunrise") if trigger_type == "sunrise" else sun.get("sunset")
    if not base_str:
        return None

    try:
        h, m = map(int, base_str.split(":"))
    except (ValueError, AttributeError):
        return None

    total = h * 60 + m + int(offset_minutes or 0)
    total = max(0, min(23 * 60 + 59, total))
    return f"{total // 60:02d}:{total % 60:02d}"


def _run_schedule(schedule: Schedule, state: str, time_label: str) -> None:
    marker = f"{schedule.id}:{state}:{time_label}:{datetime.now().date().isoformat()}"
    if marker in _executed:
        return

    current_app.logger.info("Uruchomienie harmonogramu %s -> %s", schedule.name, state)
    comm_logger.log_sched_run(schedule.name, state, time_label)

    for link in schedule.devices:
        if not link.device.enabled:
            current_app.logger.info("[Schedule] Pomijam nieaktywne urządzenie '%s'", link.device.name)
            continue
        action_desc = f"brightness={link.target_brightness}%" if (state == "on" and link.target_brightness is not None) else state
        try:
            if state == "on" and link.target_brightness is not None:
                control_device(link.device, "set_brightness", str(link.target_brightness), source=f"schedule:{schedule.name}")
            else:
                control_device(link.device, "set_state", state, source=f"schedule:{schedule.name}")
            comm_logger.log_sched_device_ok(schedule.name, link.device.name, action_desc)
        except Exception as exc:
            current_app.logger.warning("[Schedule] Błąd urządzenia '%s': %s", link.device.name, exc)
            comm_logger.log_sched_device_err(schedule.name, link.device.name, exc)

    if state == "on":
        for scene_link in schedule.scenes:
            try:
                activate_scene(scene_link.scene, source=f"schedule:{schedule.name}:scene")
                comm_logger.log_sched_scene_ok(schedule.name, scene_link.scene.name)
            except Exception as exc:
                current_app.logger.warning("[Schedule] Błąd sceny '%s': %s", scene_link.scene.name, exc)
                comm_logger.log_sched_device_err(schedule.name, f"scena:{scene_link.scene.name}", exc)

    # Akcje Yamaha — na start uruchamiamy skonfigurowane akcje,
    # na stop wyłączamy każdy amplituner ustawiony w tym harmonogramie.
    if state == "on":
        _execute_yamaha_actions(schedule.yamaha_actions, source=f"schedule:{schedule.name}")
        for ya in schedule.yamaha_actions:
            comm_logger.log_sched_yamaha_ok(schedule.name, ya.amp.name, "konfiguracja")
    else:
        from . import yamaha as ym_svc
        for action in schedule.yamaha_actions:
            amp = action.amp
            try:
                mode = current_app.config.get("DEVICE_BRIDGE_MODE", "mock")
                if mode == "live":
                    ym_svc.set_power(amp, "standby")
                amp.last_power = "standby"
                db.session.commit()
                socketio.emit("yamaha:update", build_yamaha_payload(amp))
                comm_logger.log_sched_yamaha_ok(schedule.name, amp.name, "standby")
            except Exception as exc:
                current_app.logger.warning(
                    "[Yamaha] Błąd stopu dla %s: %s", amp.name, exc
                )
                comm_logger.log_sched_yamaha_err(schedule.name, amp.name, exc)

    # Akcje MiBox — na start uruchamiamy, na stop wyłączamy.
    if state == "on":
        _execute_mibox_actions(schedule.mibox_actions, source=f"schedule:{schedule.name}")
    else:
        from . import mibox as mb_svc
        for action in schedule.mibox_actions:
            mb = action.mibox
            try:
                mode = current_app.config.get("DEVICE_BRIDGE_MODE", "mock")
                if mode == "live":
                    mb_svc.turn_off(mb)
                mb.last_power = "standby"
                db.session.commit()
                socketio.emit("mibox:update", build_mibox_payload(mb))
            except Exception as exc:
                current_app.logger.warning("[MiBox] Błąd stopu dla %s: %s", mb.name, exc)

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


# ---------------------------------------------------------------------------
# Pętla pogodowa
# ---------------------------------------------------------------------------


def _weather_poller_loop(app) -> None:
    """Cyklicznie pobiera pogodę dla adresu domu i pushuje przez Socket.IO."""
    socketio.sleep(15)  # odczekaj chwilę, żeby sieć była gotowa po starcie serwera
    while True:
        try:
            with app.app_context():
                _refresh_weather()
                from .device_service import _get_config_int
                interval = _get_config_int("weather_poll_interval", 1800)
        except Exception as exc:
            import logging
            logging.getLogger(__name__).warning("[WeatherPoller] Błąd: %s", exc)
            interval = 1800
        socketio.sleep(interval)


# ---------------------------------------------------------------------------
# Pętla auto-wyłączania urządzeń (timer)
# ---------------------------------------------------------------------------


def _auto_off_loop(app) -> None:
    """Wyłącza urządzenia, które były włączone dłużej niż skonfigurowany czas (timer auto-off)."""
    while True:
        try:
            with app.app_context():
                _check_auto_off_devices()
        except Exception as exc:
            import logging
            logging.getLogger(__name__).warning("[AutoOff] Błąd: %s", exc)
            try:
                with app.app_context():
                    db.session.rollback()
            except Exception:
                pass
        socketio.sleep(10)  # co 10 s zamiast 30 s – mniejsze przekroczenie timera


def _check_auto_off_devices() -> None:
    """Sprawdza urządzenia z włączonym timerem i wyłącza te, które przekroczyły limit czasu."""
    now = datetime.utcnow()
    devices = Device.query.filter(Device.last_state == "on").all()

    for device in devices:
        meta = device.meta or {}
        if not meta.get("auto_off_enabled"):
            continue
        minutes = meta.get("auto_off_minutes", 0)
        if not minutes or int(minutes) <= 0:
            continue
        turned_on_str = meta.get("auto_off_turned_on")
        if not turned_on_str:
            continue
        try:
            turned_on = datetime.fromisoformat(turned_on_str)
            elapsed_minutes = (now - turned_on).total_seconds() / 60
            if elapsed_minutes >= int(minutes):
                current_app.logger.info(
                    "[AutoOff] Wyłączam '%s' (włączone %.1f min, limit: %d min)",
                    device.name, elapsed_minutes, int(minutes),
                )
                control_device(device, "set_state", "off", source="auto_off")
                current_app.logger.info("[AutoOff] Wyłączono '%s' pomyślnie.", device.name)
        except Exception as exc:
            current_app.logger.warning(
                "[AutoOff] Błąd dla '%s': %s", device.name, exc
            )


def _refresh_weather() -> None:
    from ..models import Config
    from .weather import get_weather

    # Zbuduj zapytanie geokodowania z pól adresowych w konfiguracji
    def _cv(key):
        c = Config.query.filter_by(key=key).first()
        return (c.value or "").strip() if c else ""

    street = _cv("home_street")
    house  = _cv("home_house_number")
    apt    = _cv("home_apartment")
    street_part = " ".join(p for p in [street, house] if p)
    if street_part and apt:
        street_part = f"{street_part}/{apt}"
    parts = [p for p in [
        street_part or None,
        _cv("home_postal_code") or None,
        _cv("home_city") or None,
        _cv("home_country") or None,
    ] if p]
    geo_query = ", ".join(parts)
    if not geo_query:
        return

    data = get_weather(geo_query)
    if data:
        socketio.emit("weather:update", data)
