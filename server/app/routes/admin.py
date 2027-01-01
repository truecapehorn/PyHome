from __future__ import annotations

import secrets
from functools import wraps
from urllib.parse import urlsplit

from flask import Blueprint, current_app, flash, jsonify, redirect, render_template, request, url_for
from flask_login import current_user, login_required, login_user, logout_user

from ..extensions import db
from ..models import Automation, AutomationAction, Config, Device, DeviceGroup, DeviceGroupMember, MiBox, Room, Scene, SceneDevice, SceneMiboxAction, SceneYamahaAction, Schedule, ScheduleDevice, ScheduleMiboxAction, ScheduleScene, ScheduleYamahaAction, User, YamahaAmp, DEFAULT_USER_PERMISSIONS
from ..services.yamaha import YAMAHA_INPUTS
from ..services import samsung as samsung_service
from ..services.device_service import build_dashboard_payload


def admin_required(f):
    """Dekorator: wymaga zalogowanego użytkownika z rolą admin."""
    @wraps(f)
    @login_required
    def decorated(*args, **kwargs):
        if current_user.role != "admin":
            flash("Brak uprawnień. Wymagana rola: admin.", "error")
            return redirect(url_for("admin.index"))
        return f(*args, **kwargs)
    return decorated


admin_bp = Blueprint("admin", __name__)

BUTTON_MODES = {"bistable", "monostable", "smooth"}
SUPPORTED_PROTOCOLS = {"rest_http", "modbus_tcp"}
MODBUS_AREAS = {"coil", "discrete_input", "input_register", "holding_register"}
# Marki/producenci kontrolerów — pole wyboru "Model kontrolera"
CONTROLLER_MODELS = [
    "Fatek PLC",
    "BleBox",
    "Yeelight",
]

# Konkretne modele kontrolerów — podpowiedzi do pola "Nazwa kontrolera"
CONTROLLER_NAME_OPTIONS = [
    "Sterownik PLC",
    "wLightBox",
    "wLightBoxS",
    "dimmerBox",
    "switchBox",
    "switchBoxD",
    "switchBox Light",
    "shutterBox",
    "shutterBoxDC",
    "gateBox",
    "gateBoxPro",
    "doorBox",
    "airSensor",
    "tempSensor",
    "humiditySensor",
    "rainSensor",
    "windSensor",
    "proximitySensor",
    "openSensor",
    "inputSensor",
    "inBox",
    "actionBox",
    "uRemote",
    "sRemote",
    "µWiFi",
    "Yeelight LED Bulb 1S",
]


@admin_bp.get("/")
@login_required
def index():
    return render_template("admin/index.html", **_layout_context())


# ============================================================
# Logowanie / Wylogowanie / Hasło
# ============================================================

@admin_bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("admin.index"))
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        user = User.query.filter_by(username=username).first()
        if user and user.check_password(password):
            if user.role != "admin":
                flash("Brak dostępu do panelu konfiguracji. Tylko administratorzy mogą się tutaj logować.", "error")
            else:
                login_user(user, remember=True)
                next_page = request.args.get("next")
                if next_page and urlsplit(next_page).netloc == "":
                    return redirect(next_page)
                return redirect(url_for("admin.index"))
        else:
            flash("Nieprawidłowa nazwa użytkownika lub hasło.", "error")
    return render_template("admin/login.html")


@admin_bp.get("/logout")
@login_required
def logout():
    logout_user()
    flash("Wylogowano pomyślnie.", "success")
    return redirect(url_for("admin.login"))


@admin_bp.route("/change-password", methods=["GET", "POST"])
@login_required
def change_password():
    if request.method == "POST":
        current_pw = request.form.get("current_password", "")
        new_pw = request.form.get("new_password", "")
        confirm_pw = request.form.get("confirm_password", "")
        if not current_user.check_password(current_pw):
            flash("Aktualne hasło jest nieprawidłowe.", "error")
        elif len(new_pw) < 4:
            flash("Nowe hasło musi mieć co najmniej 4 znaki.", "error")
        elif new_pw != confirm_pw:
            flash("Nowe hasło i potwierdzenie nie są identyczne.", "error")
        else:
            current_user.set_password(new_pw)
            db.session.commit()
            flash("Hasło zostało zmienione.", "success")
            return redirect(url_for("admin.index"))
    return render_template("admin/change_password.html", **_layout_context())


@admin_bp.get("/users")
@admin_required
def users_table():
    users = User.query.order_by(User.id.asc()).all()
    return render_template("admin/users.html", users=users, **_layout_context())


@admin_bp.route("/users/new", methods=["GET", "POST"])
@admin_required
def users_new():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        email = request.form.get("email", "").strip() or None
        role = request.form.get("role", "user")
        if not username or not password:
            flash("Nazwa użytkownika i hasło są wymagane.", "error")
            return redirect(url_for("admin.users_new"))
        if User.query.filter_by(username=username).first():
            flash("Użytkownik o takiej nazwie już istnieje.", "error")
            return redirect(url_for("admin.users_new"))
        if role not in ("admin", "user"):
            role = "user"
        perms = {}
        if role == "user":
            for key in DEFAULT_USER_PERMISSIONS:
                perms[key] = (request.form.get(f"perm_{key}") == "1")
        user = User(username=username, email=email, role=role, permissions=perms)
        user.set_password(password)
        db.session.add(user)
        db.session.commit()
        flash(f"Dodano użytkownika: {username}.", "success")
        return redirect(url_for("admin.users_table"))
    return render_template("admin/user_new.html", default_permissions=DEFAULT_USER_PERMISSIONS, **_layout_context())


@admin_bp.route("/users/<int:user_id>/edit", methods=["GET", "POST"])
@admin_required
def users_edit(user_id: int):
    user = User.query.get_or_404(user_id)
    if request.method == "POST":
        user.username = request.form.get("username", user.username).strip() or user.username
        user.email = request.form.get("email", "").strip() or None
        user.role = request.form.get("role", user.role)
        if user.role not in ("admin", "user"):
            user.role = "user"
        if user.role == "user":
            perms = {}
            for key in DEFAULT_USER_PERMISSIONS:
                perms[key] = (request.form.get(f"perm_{key}") == "1")
            user.permissions = perms
        else:
            user.permissions = {}
        new_password = request.form.get("password", "").strip()
        if new_password:
            user.set_password(new_password)
        db.session.commit()
        flash(f"Zapisano użytkownika: {user.username}.", "success")
        return redirect(url_for("admin.users_table"))
    return render_template("admin/user_edit.html", user=user, default_permissions=DEFAULT_USER_PERMISSIONS, **_layout_context())


@admin_bp.post("/users/<int:user_id>/delete")
@admin_required
def users_delete(user_id: int):
    user = User.query.get_or_404(user_id)
    if user.id == current_user.id:
        flash("Nie można usunąć własnego konta.", "error")
        return redirect(url_for("admin.users_table"))
    db.session.delete(user)
    db.session.commit()
    flash(f"Usunięto użytkownika: {user.username}.", "success")
    return redirect(url_for("admin.users_table"))


@admin_bp.get("/rooms")
@login_required
def rooms_table():
    rooms = Room.query.order_by(Room.id.asc()).all()
    return render_template("admin/rooms.html", rooms=rooms, **_layout_context())


@admin_bp.get("/rooms/new")
@admin_required
def rooms_new():
    return render_template("admin/room_new.html", **_layout_context())


@admin_bp.get("/rooms/<int:room_id>/edit")
@admin_required
def rooms_edit(room_id: int):
    room = Room.query.get_or_404(room_id)
    return render_template("admin/room_edit.html", room=room, **_layout_context())


@admin_bp.get("/devices")
@login_required
def devices_table():
    devices = Device.query.order_by(Device.id.asc()).all()
    return render_template("admin/devices.html", devices=devices, **_layout_context())


@admin_bp.get("/devices/new")
@admin_required
def devices_new():
    rooms = Room.query.order_by(Room.name.asc()).all()
    return render_template(
        "admin/device_new.html",
        rooms=rooms,
        protocol_options=_protocol_options(),
        controller_model_options=CONTROLLER_MODELS,
        controller_name_options=CONTROLLER_NAME_OPTIONS,
        modbus_area_options=_modbus_area_options(),
        **_layout_context(),
    )


@admin_bp.get("/devices/<int:device_id>/edit")
@admin_required
def devices_edit(device_id: int):
    device = Device.query.get_or_404(device_id)
    rooms = Room.query.order_by(Room.name.asc()).all()
    return render_template(
        "admin/device_edit.html",
        device=device,
        rooms=rooms,
        protocol_options=_protocol_options(),
        controller_model_options=CONTROLLER_MODELS,
        controller_name_options=CONTROLLER_NAME_OPTIONS,
        modbus_area_options=_modbus_area_options(),
        **_layout_context(),
    )


@admin_bp.get("/schedules")
@login_required
def schedules_table():
    schedules = Schedule.query.order_by(Schedule.id.asc()).all()
    return render_template("admin/schedules.html", schedules=schedules, **_layout_context())


@admin_bp.get("/schedules/new")
@admin_required
def schedules_new():
    rooms = Room.query.order_by(Room.name.asc()).all()
    devices = Device.query.order_by(Device.name.asc()).all()
    scenes = Scene.query.order_by(Scene.name.asc()).all()
    amps = YamahaAmp.query.order_by(YamahaAmp.name.asc()).all()
    miboxes = MiBox.query.order_by(MiBox.name.asc()).all()
    return render_template(
        "admin/schedule_new.html",
        rooms=rooms, devices=devices, scenes=scenes, amps=amps, miboxes=miboxes,
        yamaha_inputs=YAMAHA_INPUTS,
        **_layout_context(),
    )


@admin_bp.get("/schedules/<int:schedule_id>/edit")
@admin_required
def schedules_edit(schedule_id: int):
    schedule = Schedule.query.get_or_404(schedule_id)
    rooms = Room.query.order_by(Room.name.asc()).all()
    devices = Device.query.order_by(Device.name.asc()).all()
    scenes = Scene.query.order_by(Scene.name.asc()).all()
    amps = YamahaAmp.query.order_by(YamahaAmp.name.asc()).all()
    miboxes = MiBox.query.order_by(MiBox.name.asc()).all()
    selected_device_ids = {link.device_id for link in schedule.devices}
    selected_scene_ids = {link.scene_id for link in schedule.scenes}
    device_brightness_map = {link.device_id: link.target_brightness for link in schedule.devices}
    yamaha_actions_map = {action.amp_id: action for action in schedule.yamaha_actions}
    mibox_actions_map = {action.mibox_id: action for action in schedule.mibox_actions}
    return render_template(
        "admin/schedule_edit.html",
        schedule=schedule,
        rooms=rooms, devices=devices, scenes=scenes, amps=amps, miboxes=miboxes,
        yamaha_inputs=YAMAHA_INPUTS,
        selected_device_ids=selected_device_ids,
        selected_scene_ids=selected_scene_ids,
        device_brightness_map=device_brightness_map,
        yamaha_actions_map=yamaha_actions_map,
        mibox_actions_map=mibox_actions_map,
        **_layout_context(),
    )


@admin_bp.get("/scenes")
@login_required
def scenes_table():
    scenes = Scene.query.order_by(Scene.id.asc()).all()
    return render_template("admin/scenes.html", scenes=scenes, **_layout_context())


@admin_bp.get("/scenes/new")
@admin_required
def scenes_new():
    devices = Device.query.filter(Device.type != "temperature_sensor").order_by(Device.name.asc()).all()
    amps = YamahaAmp.query.order_by(YamahaAmp.name.asc()).all()
    miboxes = MiBox.query.order_by(MiBox.name.asc()).all()
    return render_template("admin/scene_new.html", devices=devices, amps=amps, miboxes=miboxes,
                           yamaha_inputs=YAMAHA_INPUTS, **_layout_context())


@admin_bp.get("/scenes/<int:scene_id>/edit")
@admin_required
def scenes_edit(scene_id: int):
    scene = Scene.query.get_or_404(scene_id)
    devices = Device.query.filter(Device.type != "temperature_sensor").order_by(Device.name.asc()).all()
    amps = YamahaAmp.query.order_by(YamahaAmp.name.asc()).all()
    miboxes = MiBox.query.order_by(MiBox.name.asc()).all()
    selected_device_ids = {link.device_id for link in scene.devices}
    selected_device_states = {link.device_id: link.target_state for link in scene.devices}
    yamaha_actions_map = {action.amp_id: action for action in scene.yamaha_actions}
    mibox_actions_map = {action.mibox_id: action for action in scene.mibox_actions}
    return render_template(
        "admin/scene_edit.html",
        scene=scene,
        devices=devices,
        amps=amps, miboxes=miboxes,
        yamaha_inputs=YAMAHA_INPUTS,
        selected_device_ids=selected_device_ids,
        selected_device_states=selected_device_states,
        yamaha_actions_map=yamaha_actions_map,
        mibox_actions_map=mibox_actions_map,
        **_layout_context(),
    )


def _layout_context() -> dict:
    dashboard = build_dashboard_payload()
    parsed_url = urlsplit(request.host_url)
    hostname = parsed_url.hostname or "127.0.0.1"
    client_url = f"{parsed_url.scheme}://{hostname}:5001"
    return {
        "stats": dashboard["stats"],
        "connection_mode": dashboard["connection_mode"],
        "client_url": client_url,
        "current_user": current_user,
    }


@admin_bp.post("/home")
@admin_required
def update_home():
    flash("Funkcja domów została usunięta.", "error")
    return redirect(url_for("admin.rooms_table"))


@admin_bp.post("/home/<int:home_id>/edit")
@admin_required
def update_home_by_id(home_id: int):
    flash("Funkcja domów została usunięta.", "error")
    return redirect(url_for("admin.rooms_table"))


@admin_bp.post("/home/<int:home_id>/delete")
@admin_required
def delete_home(home_id: int):
    flash("Funkcja domów została usunięta.", "error")
    return redirect(url_for("admin.rooms_table"))


@admin_bp.post("/home/new")
@admin_required
def home_table():
    flash("Funkcja domów została usunięta.", "error")
    return redirect(url_for("admin.rooms_table"))


@admin_bp.get("/home")
@admin_required
def home_new():
    flash("Funkcja domów została usunięta.", "error")
    return redirect(url_for("admin.rooms_table"))


@admin_bp.post("/rooms")
@admin_required
def create_room():
    name = request.form.get("name", "").strip()
    room_type = request.form.get("type", "generic").strip() or "generic"
    if not name:
        flash("Nazwa pomieszczenia jest wymagana.", "error")
        return redirect(url_for("admin.rooms_new"))

    db.session.add(Room(name=name, type=room_type))
    db.session.commit()
    flash(f"Dodano pomieszczenie: {name}.", "success")
    return redirect(url_for("admin.rooms_table"))


@admin_bp.post("/rooms/<int:room_id>/edit")
@admin_required
def update_room(room_id: int):
    room = Room.query.get_or_404(room_id)

    name = request.form.get("name", "").strip()
    if not name:
        flash("Nazwa pomieszczenia jest wymagana.", "error")
        return redirect(url_for("admin.rooms_edit", room_id=room_id))

    room.name = name
    room.type = request.form.get("type", room.type).strip() or room.type
    db.session.commit()
    flash(f"Zapisano pomieszczenie: {room.name}.", "success")
    return redirect(url_for("admin.rooms_table"))


@admin_bp.post("/rooms/<int:room_id>/delete")
@admin_required
def delete_room(room_id: int):
    room = Room.query.get_or_404(room_id)
    db.session.delete(room)
    db.session.commit()
    flash(f"Usunięto pomieszczenie: {room.name}.", "success")
    return redirect(url_for("admin.rooms_table"))


@admin_bp.post("/devices")
@admin_required
def create_device():
    name = request.form.get("name", "").strip()
    device_type = request.form.get("type", "light").strip() or "light"
    room_id = _resolve_room_id_from_form(request.form)
    if not name or room_id is None:
        flash("Nazwa urządzenia i pomieszczenie są wymagane.", "error")
        return redirect(url_for("admin.devices_new"))

    protocol = _parse_protocol(request.form.get("protocol"), default="rest_http")
    controller_model = request.form.get("controller_model", "switchBox").strip() or "switchBox"
    refresh_interval_seconds = _parse_refresh_interval_seconds(request.form.get("refresh_interval_seconds"), default=45)
    address_index = _resolve_device_address_index(request.form, protocol=protocol, default=0)
    meta = _build_device_meta(
        device_type=device_type,
        protocol=protocol,
        name=name,
        address_index=address_index,
        button_mode=request.form.get("button_mode"),
        modbus_area=request.form.get("modbus_area"),
        modbus_unit_id=request.form.get("modbus_unit_id", type=int),
        refresh_interval_seconds=refresh_interval_seconds,
        modbus_scale=request.form.get("modbus_scale"),
        modbus_offset=request.form.get("modbus_offset"),
        value_unit=request.form.get("value_unit", ""),
        value_precision=request.form.get("value_precision", type=int) or 1,
    )

    device = Device(
        room_id=room_id,
        name=name,
        type=device_type,
        protocol=protocol,
        ip_address=request.form.get("ip_address", "127.0.0.1").strip() or "127.0.0.1",
        port=request.form.get("port", type=int) or 80,
        address_index=address_index,
        last_state=request.form.get("last_state", "off").strip() or "off",
        priority=request.form.get("priority", type=int) or 5,
        controller_model=controller_model,
        controller_name=request.form.get("controller_name", name).strip() or name,
        capabilities=_build_capabilities(device_type),
        meta=meta,
    )
    db.session.add(device)
    db.session.commit()
    flash(f"Dodano urządzenie: {name}.", "success")
    return redirect(url_for("admin.devices_table"))


@admin_bp.post("/devices/<int:device_id>")
@admin_bp.post("/devices/<int:device_id>/edit")
@admin_required
def update_device(device_id: int):
    device = Device.query.get_or_404(device_id)
    device.name = request.form.get("name", device.name).strip() or device.name
    device.type = request.form.get("type", device.type).strip() or device.type
    resolved_room_id = _resolve_room_id_from_form(request.form, default=device.room_id)
    if resolved_room_id is None:
        flash("Pomieszczenie jest wymagane.", "error")
        return redirect(url_for("admin.devices_edit", device_id=device_id))
    device.room_id = resolved_room_id
    device.protocol = _parse_protocol(
        request.form.get("protocol", device.protocol),
        default=_parse_protocol(device.protocol, default="rest_http"),
    )
    device.ip_address = request.form.get("ip_address", device.ip_address).strip() or device.ip_address
    device.port = request.form.get("port", type=int) or device.port
    device.address_index = _resolve_device_address_index(
        request.form,
        protocol=device.protocol,
        default=device.address_index,
    )
    device.priority = request.form.get("priority", type=int) or device.priority
    device.controller_model = request.form.get("controller_model", device.controller_model).strip() or device.controller_model
    device.controller_name = request.form.get("controller_name", device.controller_name).strip() or device.controller_name
    device.capabilities = _build_capabilities(device.type)
    refresh_interval_seconds = _parse_refresh_interval_seconds(
        request.form.get("refresh_interval_seconds"),
        default=(device.meta or {}).get("refresh_interval_seconds", 45),
    )

    device.meta = _build_device_meta(
        device_type=device.type,
        protocol=device.protocol,
        name=device.name,
        address_index=device.address_index,
        button_mode=request.form.get("button_mode", (device.meta or {}).get("button_mode")),
        modbus_area=request.form.get("modbus_area", (device.meta or {}).get("modbus_area")),
        modbus_unit_id=request.form.get("modbus_unit_id", type=int) or (device.meta or {}).get("modbus_unit_id"),
        refresh_interval_seconds=refresh_interval_seconds,
        modbus_scale=request.form.get("modbus_scale", (device.meta or {}).get("modbus_scale")),
        modbus_offset=request.form.get("modbus_offset", (device.meta or {}).get("modbus_offset")),
        value_unit=request.form.get("value_unit", (device.meta or {}).get("value_unit", "")),
        value_precision=request.form.get("value_precision", type=int) or (device.meta or {}).get("value_precision", 1),
        existing_meta=device.meta,
    )
    db.session.commit()
    flash(f"Zapisano konfigurację urządzenia: {device.name}.", "success")
    return redirect(url_for("admin.devices_table"))


@admin_bp.post("/devices/<int:device_id>/delete")
@admin_required
def delete_device(device_id: int):
    device = Device.query.get_or_404(device_id)
    db.session.delete(device)
    db.session.commit()
    flash(f"Usunięto urządzenie: {device.name}.", "success")
    return redirect(url_for("admin.devices_table"))


@admin_bp.post("/devices/<int:device_id>/toggle-enabled")
@admin_required
def toggle_device_enabled(device_id: int):
    device = Device.query.get_or_404(device_id)
    device.enabled = not getattr(device, "enabled", True)
    db.session.commit()
    status = "aktywne" if device.enabled else "wyłączone (serwis)"
    flash(f"Urządzenie '{device.name}' jest teraz: {status}.", "success")
    return redirect(url_for("admin.devices_table"))


@admin_bp.post("/schedules")
@admin_required
def create_schedule():
    name = request.form.get("name", "").strip()
    week_day = request.form.get("week_day", "1-7").strip() or "1-7"
    start_time = request.form.get("start_time", "18:00").strip() or "18:00"
    stop_time = request.form.get("stop_time", "23:00").strip() or "23:00"
    room_id = request.form.get("room_id", type=int)
    selected_device_ids = [int(device_id) for device_id in request.form.getlist("device_ids")]
    selected_scene_ids = [int(scene_id) for scene_id in request.form.getlist("scene_ids")]
    if not name:
        flash("Nazwa harmonogramu jest wymagana.", "error")
        return redirect(url_for("admin.schedules_new"))

    if not _validate_schedule_room_devices(room_id, selected_device_ids):
        flash("Wybrane urządzenia nie należą do wskazanego pomieszczenia.", "error")
        return redirect(url_for("admin.schedules_new"))

    schedule = Schedule(
        room_id=room_id,
        name=name,
        week_day=week_day,
        start_type=request.form.get("start_type", "time") or "time",
        start_time=start_time,
        start_offset=int(request.form.get("start_offset") or 0),
        start_action=request.form.get("start_action", "on") if request.form.get("stop_type") == "none" else "on",
        stop_type=request.form.get("stop_type", "time") or "time",
        stop_time=stop_time,
        stop_offset=int(request.form.get("stop_offset") or 0),
        is_enabled=True,
    )
    db.session.add(schedule)
    db.session.flush()

    for device_id in selected_device_ids:
        brightness = request.form.get(f"device_brightness_{device_id}", type=int) or None
        db.session.add(ScheduleDevice(schedule_id=schedule.id, device_id=device_id, target_brightness=brightness))

    for scene_id in selected_scene_ids:
        db.session.add(ScheduleScene(schedule_id=schedule.id, scene_id=scene_id))

    for amp_id_str in request.form.getlist("yamaha_amp_ids"):
        amp_id = int(amp_id_str)
        power = request.form.get(f"yamaha_power_{amp_id}", "on")
        input_src = request.form.get(f"yamaha_input_{amp_id}", "HDMI1")
        vol_pct = request.form.get(f"yamaha_vol_{amp_id}", type=int) or 30
        volume = round((-800 + 9.6 * vol_pct) / 5) * 5  # konwersja % → API (dziesiąte dB)
        freq = request.form.get(f"yamaha_freq_{amp_id}", "").strip() or None
        db.session.add(ScheduleYamahaAction(
            schedule_id=schedule.id, amp_id=amp_id,
            power=power, input=input_src, volume=volume, tuner_freq=freq,
        ))

    for mibox_id_str in request.form.getlist("mibox_ids"):
        mibox_id = int(mibox_id_str)
        mb_power = request.form.get(f"mibox_power_{mibox_id}", "on")
        mb_vol = request.form.get(f"mibox_vol_{mibox_id}", type=int)
        db.session.add(ScheduleMiboxAction(
            schedule_id=schedule.id, mibox_id=mibox_id,
            power=mb_power, volume=mb_vol,
        ))

    db.session.commit()
    flash(f"Dodano harmonogram: {name}.", "success")
    return redirect(url_for("admin.schedules_table"))


@admin_bp.post("/schedules/<int:schedule_id>/toggle")
@admin_required
def toggle_schedule(schedule_id: int):
    schedule = Schedule.query.get_or_404(schedule_id)
    schedule.is_enabled = not schedule.is_enabled
    db.session.commit()
    flash(f"Zmieniono status harmonogramu: {schedule.name}.", "success")
    return redirect(url_for("admin.schedules_table"))


@admin_bp.post("/schedules/<int:schedule_id>/edit")
@admin_required
def update_schedule(schedule_id: int):
    schedule = Schedule.query.get_or_404(schedule_id)

    name = request.form.get("name", "").strip()
    if not name:
        flash("Nazwa harmonogramu jest wymagana.", "error")
        return redirect(url_for("admin.schedules_edit", schedule_id=schedule_id))

    room_id = request.form.get("room_id", type=int)
    selected_device_ids = [int(device_id) for device_id in request.form.getlist("device_ids")]
    selected_scene_ids = [int(scene_id) for scene_id in request.form.getlist("scene_ids")]
    if not _validate_schedule_room_devices(room_id, selected_device_ids):
        flash("Wybrane urządzenia nie należą do wskazanego pomieszczenia.", "error")
        return redirect(url_for("admin.schedules_edit", schedule_id=schedule_id))

    schedule.name = name
    schedule.room_id = room_id
    schedule.week_day = request.form.get("week_day", schedule.week_day).strip() or schedule.week_day
    schedule.start_type = request.form.get("start_type") or getattr(schedule, "start_type", "time")
    schedule.start_time = request.form.get("start_time", schedule.start_time).strip() or schedule.start_time
    schedule.start_offset = int(request.form.get("start_offset") or 0)
    new_stop_type = request.form.get("stop_type") or getattr(schedule, "stop_type", "time")
    schedule.start_action = request.form.get("start_action", "on") if new_stop_type == "none" else "on"
    schedule.stop_type = new_stop_type
    schedule.stop_time = request.form.get("stop_time", schedule.stop_time).strip() or schedule.stop_time
    schedule.stop_offset = int(request.form.get("stop_offset") or 0)

    ScheduleDevice.query.filter_by(schedule_id=schedule.id).delete(synchronize_session=False)
    for device_id in selected_device_ids:
        brightness = request.form.get(f"device_brightness_{device_id}", type=int) or None
        db.session.add(ScheduleDevice(schedule_id=schedule.id, device_id=device_id, target_brightness=brightness))

    ScheduleScene.query.filter_by(schedule_id=schedule.id).delete(synchronize_session=False)
    for scene_id in selected_scene_ids:
        db.session.add(ScheduleScene(schedule_id=schedule.id, scene_id=scene_id))

    ScheduleYamahaAction.query.filter_by(schedule_id=schedule.id).delete(synchronize_session=False)
    for amp_id_str in request.form.getlist("yamaha_amp_ids"):
        amp_id = int(amp_id_str)
        power = request.form.get(f"yamaha_power_{amp_id}", "on")
        input_src = request.form.get(f"yamaha_input_{amp_id}", "HDMI1")
        vol_pct = request.form.get(f"yamaha_vol_{amp_id}", type=int) or 30
        volume = round((-800 + 9.6 * vol_pct) / 5) * 5  # konwersja % → API (dziesiąte dB)
        freq = request.form.get(f"yamaha_freq_{amp_id}", "").strip() or None
        db.session.add(ScheduleYamahaAction(
            schedule_id=schedule.id, amp_id=amp_id,
            power=power, input=input_src, volume=volume, tuner_freq=freq,
        ))

    ScheduleMiboxAction.query.filter_by(schedule_id=schedule.id).delete(synchronize_session=False)
    for mibox_id_str in request.form.getlist("mibox_ids"):
        mibox_id = int(mibox_id_str)
        mb_power = request.form.get(f"mibox_power_{mibox_id}", "on")
        mb_vol = request.form.get(f"mibox_vol_{mibox_id}", type=int)
        db.session.add(ScheduleMiboxAction(
            schedule_id=schedule.id, mibox_id=mibox_id,
            power=mb_power, volume=mb_vol,
        ))

    db.session.commit()
    flash(f"Zapisano harmonogram: {schedule.name}.", "success")
    return redirect(url_for("admin.schedules_table"))


@admin_bp.post("/schedules/<int:schedule_id>/delete")
@admin_required
def delete_schedule(schedule_id: int):
    schedule = Schedule.query.get_or_404(schedule_id)
    db.session.delete(schedule)
    db.session.commit()
    flash(f"Usunięto harmonogram: {schedule.name}.", "success")
    return redirect(url_for("admin.schedules_table"))


@admin_bp.post("/scenes")
@admin_required
def create_scene():
    name = request.form.get("name", "").strip()
    device_ids = request.form.getlist("device_ids")
    if not name:
        flash("Scena wymaga nazwy.", "error")
        return redirect(url_for("admin.scenes_new"))

    scene = Scene(name=name)
    db.session.add(scene)
    db.session.flush()

    for device_id in device_ids:
        device_id_int = int(device_id)
        target_state = request.form.get(f"target_state_{device_id_int}", "on")
        if target_state not in {"on", "off"} and not target_state.startswith("brightness:"):
            target_state = "on"
        db.session.add(SceneDevice(scene_id=scene.id, device_id=device_id_int, target_state=target_state))

    for amp_id_str in request.form.getlist("yamaha_amp_ids"):
        amp_id = int(amp_id_str)
        power = request.form.get(f"yamaha_power_{amp_id}", "on")
        input_src = request.form.get(f"yamaha_input_{amp_id}", "HDMI1")
        vol_pct = request.form.get(f"yamaha_vol_{amp_id}", type=int) or 30
        volume = round((-800 + 9.6 * vol_pct) / 5) * 5
        freq = request.form.get(f"yamaha_freq_{amp_id}", "").strip() or None
        db.session.add(SceneYamahaAction(
            scene_id=scene.id, amp_id=amp_id,
            power=power, input=input_src, volume=volume, tuner_freq=freq,
        ))

    for mibox_id_str in request.form.getlist("mibox_ids"):
        mibox_id = int(mibox_id_str)
        mb_power = request.form.get(f"mibox_power_{mibox_id}", "on")
        mb_vol = request.form.get(f"mibox_vol_{mibox_id}", type=int)
        db.session.add(SceneMiboxAction(
            scene_id=scene.id, mibox_id=mibox_id,
            power=mb_power, volume=mb_vol,
        ))

    db.session.commit()
    flash(f"Dodano scenę: {name}.", "success")
    return redirect(url_for("admin.scenes_table"))


@admin_bp.post("/scenes/<int:scene_id>/edit")
@admin_required
def update_scene(scene_id: int):
    scene = Scene.query.get_or_404(scene_id)
    name = request.form.get("name", "").strip()
    device_ids = request.form.getlist("device_ids")

    if not name:
        flash("Scena wymaga nazwy.", "error")
        return redirect(url_for("admin.scenes_edit", scene_id=scene_id))

    scene.name = name
    SceneDevice.query.filter_by(scene_id=scene.id).delete(synchronize_session=False)
    for device_id in device_ids:
        device_id_int = int(device_id)
        target_state = request.form.get(f"target_state_{device_id_int}", "on")
        if target_state not in {"on", "off"} and not target_state.startswith("brightness:"):
            target_state = "on"
        db.session.add(SceneDevice(scene_id=scene.id, device_id=device_id_int, target_state=target_state))

    SceneYamahaAction.query.filter_by(scene_id=scene.id).delete(synchronize_session=False)
    for amp_id_str in request.form.getlist("yamaha_amp_ids"):
        amp_id = int(amp_id_str)
        power = request.form.get(f"yamaha_power_{amp_id}", "on")
        input_src = request.form.get(f"yamaha_input_{amp_id}", "HDMI1")
        vol_pct = request.form.get(f"yamaha_vol_{amp_id}", type=int) or 30
        volume = round((-800 + 9.6 * vol_pct) / 5) * 5
        freq = request.form.get(f"yamaha_freq_{amp_id}", "").strip() or None
        db.session.add(SceneYamahaAction(
            scene_id=scene.id, amp_id=amp_id,
            power=power, input=input_src, volume=volume, tuner_freq=freq,
        ))

    SceneMiboxAction.query.filter_by(scene_id=scene.id).delete(synchronize_session=False)
    for mibox_id_str in request.form.getlist("mibox_ids"):
        mibox_id = int(mibox_id_str)
        mb_power = request.form.get(f"mibox_power_{mibox_id}", "on")
        mb_vol = request.form.get(f"mibox_vol_{mibox_id}", type=int)
        db.session.add(SceneMiboxAction(
            scene_id=scene.id, mibox_id=mibox_id,
            power=mb_power, volume=mb_vol,
        ))

    db.session.commit()
    flash(f"Zapisano scenę: {scene.name}.", "success")
    return redirect(url_for("admin.scenes_table"))


@admin_bp.post("/scenes/<int:scene_id>/delete")
@admin_required
def delete_scene(scene_id: int):
    scene = Scene.query.get_or_404(scene_id)
    db.session.delete(scene)
    db.session.commit()
    flash(f"Usunięto scenę: {scene.name}.", "success")
    return redirect(url_for("admin.scenes_table"))


# ============================================================
# Grupy urządzeń
# ============================================================

@admin_bp.get("/groups")
@login_required
def groups_table():
    groups = DeviceGroup.query.order_by(DeviceGroup.id.asc()).all()
    return render_template("admin/groups.html", groups=groups, **_layout_context())


@admin_bp.get("/groups/new")
@admin_required
def groups_new():
    devices = Device.query.filter(Device.type != "temperature_sensor").order_by(Device.name.asc()).all()
    return render_template("admin/group_new.html", devices=devices, **_layout_context())


@admin_bp.get("/groups/<int:group_id>/edit")
@admin_required
def groups_edit(group_id: int):
    group = DeviceGroup.query.get_or_404(group_id)
    devices = Device.query.filter(Device.type != "temperature_sensor").order_by(Device.name.asc()).all()
    selected_device_ids = {m.device_id for m in group.members}
    return render_template(
        "admin/group_edit.html",
        group=group,
        devices=devices,
        selected_device_ids=selected_device_ids,
        **_layout_context(),
    )


@admin_bp.post("/groups")
@admin_required
def create_group():
    name = request.form.get("name", "").strip()
    device_ids = request.form.getlist("device_ids")
    if not name:
        flash("Nazwa grupy jest wymagana.", "error")
        return redirect(url_for("admin.groups_new"))
    group = DeviceGroup(name=name)
    db.session.add(group)
    db.session.flush()
    for device_id in device_ids:
        db.session.add(DeviceGroupMember(group_id=group.id, device_id=int(device_id)))
    db.session.commit()
    flash(f"Dodano grupę: {name}.", "success")
    return redirect(url_for("admin.groups_table"))


@admin_bp.post("/groups/<int:group_id>/edit")
@admin_required
def update_group(group_id: int):
    group = DeviceGroup.query.get_or_404(group_id)
    name = request.form.get("name", "").strip()
    device_ids = request.form.getlist("device_ids")
    if not name:
        flash("Nazwa grupy jest wymagana.", "error")
        return redirect(url_for("admin.groups_edit", group_id=group_id))
    group.name = name
    DeviceGroupMember.query.filter_by(group_id=group.id).delete(synchronize_session=False)
    for device_id in device_ids:
        db.session.add(DeviceGroupMember(group_id=group.id, device_id=int(device_id)))
    db.session.commit()
    flash(f"Zapisano grupę: {group.name}.", "success")
    return redirect(url_for("admin.groups_table"))


@admin_bp.post("/groups/<int:group_id>/delete")
@admin_required
def delete_group(group_id: int):
    group = DeviceGroup.query.get_or_404(group_id)
    db.session.delete(group)
    db.session.commit()
    flash(f"Usunięto grupę: {group.name}.", "success")
    return redirect(url_for("admin.groups_table"))


def _build_capabilities(device_type: str) -> list[str]:
    if device_type == "temperature_sensor":
        return ["read"]
    if device_type == "analog_sensor":
        return ["read", "write"]
    return ["read", "toggle", "turn_on", "turn_off"]


def _validate_schedule_room_devices(room_id: int | None, device_ids: list[int]) -> bool:
    if room_id is None or not device_ids:
        return True

    devices = Device.query.filter(Device.id.in_(device_ids)).all()
    return all(device.room_id == room_id for device in devices)


def _parse_refresh_interval_seconds(raw_value: str | None, default: int = 45) -> int:
    try:
        value = int(str(raw_value).strip()) if raw_value is not None else int(default)
    except (TypeError, ValueError):
        value = int(default)

    if value < 5:
        return 5
    if value > 3600:
        return 3600
    return value


def _parse_button_mode(raw_value: str | None, default: str = "bistable") -> str:
    value = (raw_value or default).strip().lower()
    if value not in BUTTON_MODES:
        return default
    return value


def _parse_protocol(raw_value: str | None, default: str = "rest_http") -> str:
    value = (raw_value or default).strip().lower().replace(" ", "_")
    if value not in SUPPORTED_PROTOCOLS:
        return default
    return value


def _parse_modbus_area(raw_value: str | None, default: str) -> str:
    value = (raw_value or default).strip().lower()
    if value not in MODBUS_AREAS:
        return default
    return value


def _build_device_meta(
    *,
    device_type: str,
    protocol: str,
    name: str,
    address_index: int,
    button_mode: str | None,
    modbus_area: str | None,
    modbus_unit_id: int | None = None,
    refresh_interval_seconds: int,
    modbus_scale: str | None = None,
    modbus_offset: str | None = None,
    value_unit: str = "",
    value_precision: int = 1,
    existing_meta: dict | None = None,
) -> dict:
    meta = {
        **(existing_meta or {}),
        "channel_name": name,
    }

    if protocol == "modbus_tcp":
        default_area = "input_register" if device_type == "temperature_sensor" else "coil"
        meta["modbus_area"] = _parse_modbus_area(modbus_area, default=default_area)
        meta["modbus_register_address"] = address_index
        meta["modbus_unit_id"] = max(1, min(247, modbus_unit_id or 1))
        meta.pop("channel_index", None)
        meta.pop("tuya_device_id", None)
        meta.pop("tuya_local_key", None)
        meta.pop("tuya_version", None)
    else:
        meta.pop("modbus_area", None)
        meta.pop("modbus_register_address", None)
        meta.pop("tuya_device_id", None)
        meta.pop("tuya_local_key", None)
        meta.pop("tuya_version", None)
        meta["channel_index"] = address_index

    if device_type in ("temperature_sensor", "analog_sensor"):
        meta["refresh_interval_seconds"] = refresh_interval_seconds
        meta.pop("button_mode", None)
        if modbus_scale is not None:
            try:
                meta["modbus_scale"] = float(modbus_scale)
            except (TypeError, ValueError):
                pass
        if modbus_offset is not None:
            try:
                meta["modbus_offset"] = float(modbus_offset)
            except (TypeError, ValueError):
                pass
        meta["value_unit"] = value_unit or ""
        meta["value_precision"] = max(0, min(6, int(value_precision or 1)))
        return meta

    meta["button_mode"] = _parse_button_mode(button_mode)
    meta.pop("refresh_interval_seconds", None)
    return meta


def _resolve_device_address_index(form, *, protocol: str, default: int) -> int:
    field_name = "modbus_register_address" if protocol == "modbus_tcp" else "channel_index"
    parsed_value = form.get(field_name, type=int)
    if parsed_value is None:
        return int(default)
    return int(parsed_value)


def _resolve_room_id_from_form(form, *, default: int | None = None) -> int | None:
    room_name = (form.get("room_name") or "").strip()
    if room_name:
        room = Room.query.filter_by(name=room_name).first()
        if room is not None:
            return room.id

        room = Room(name=room_name, type="generic")
        db.session.add(room)
        db.session.flush()
        return room.id

    room_id = form.get("room_id", type=int)
    if room_id is not None:
        return room_id
    return default


def _protocol_options() -> list[dict[str, str]]:
    return [
        {"value": "rest_http", "label": "rest_http"},
        {"value": "modbus_tcp", "label": "Modbus TCP"},
    ]


def _modbus_area_options() -> list[dict[str, str]]:
    return [
        {"value": "coil", "label": "Coils (00001-09999)"},
        {"value": "discrete_input", "label": "Discrete Inputs (10001-19999)"},
        {"value": "input_register", "label": "Input Registers (30001-39999)"},
        {"value": "holding_register", "label": "Holding Registers (40001-49999)"},
    ]


@admin_bp.route("/config", methods=["GET", "POST"])
@admin_required
def config_page():
    def _ensure(key, default, desc=""):
        cfg = Config.query.filter_by(key=key).first()
        if not cfg:
            cfg = Config(key=key, value=str(default), description=desc)
            db.session.add(cfg)
            db.session.commit()
        return cfg

    # --- Czasy / interwały ---
    sensor_log_cfg       = _ensure("sensor_log_interval",        "5",    "Czas logowania czujników temperatury (s)")
    meter_log_cfg        = _ensure("meter_log_interval",         "30",   "Czas odpytywania mierników analogowych (s)")
    cooldown_cfg         = _ensure("automation_temp_cooldown",    "300",  "Cooldown akcji temperaturowych (s)")
    meter_cooldown_cfg   = _ensure("automation_meter_cooldown",   "30",   "Cooldown akcji miernikowych (s)")
    device_poll_cfg      = _ensure("device_state_poll_interval",  "2",   "Interwał pollingu urządzeń (s)")
    device_poll_timeout_cfg = _ensure("device_poll_timeout",       "1.5", "Timeout pojedynczego odczytu podczas pollingu (s)")
    weather_poll_cfg     = _ensure("weather_poll_interval",      "1800", "Interwał odświeżania pogody (s)")
    dashboard_logs_cfg   = _ensure("dashboard_logs_limit",        "12",  "Ilość logów na dashboardzie")
    yamaha_max_vol_cfg   = _ensure("yamaha_max_volume",           "80",  "Maksymalna głośność Amplituner (% wewnętrznie)")

    # --- Dom ---
    home_name_cfg        = _ensure("home_name",         "", "Nazwa domu wyświetlana na kliencie")
    home_country_cfg     = _ensure("home_country",      "", "Kraj")
    home_city_cfg        = _ensure("home_city",         "", "Miasto")
    home_postal_cfg      = _ensure("home_postal_code",  "", "Kod pocztowy")
    home_street_cfg      = _ensure("home_street",       "", "Ulica")
    home_house_cfg       = _ensure("home_house_number", "", "Nr domu")
    home_apt_cfg         = _ensure("home_apartment",    "", "Nr mieszkania")

    # --- Toggles ---
    yamaha_cfg     = _ensure("yamaha_enabled",     "1", "Włącz amplituner Yamaha")
    mibox_cfg      = _ensure("mibox_enabled",      "1", "Włącz MI Box / Android TV")
    blebox_cfg     = _ensure("blebox_enabled",     "1", "Włącz urządzenia BleBox")
    yeelight_cfg   = _ensure("yeelight_enabled",   "1", "Włącz urządzenia Yeelight")
    fatek_plc_cfg  = _ensure("fatek_plc_enabled",  "1", "Włącz urządzenia Fatek PLC")

    # --- API Key ---
    api_key_cfg = _ensure("api_key", current_app.config.get("API_KEY", "pyhome-local-key"), "Klucz API klient-serwer")

    if request.method == "POST":
        # Pola numeryczne całkowite: (klucz formularza, obiekt Config, minimum)
        numeric_fields = [
            ("sensor_log_interval",        sensor_log_cfg,      1),
            ("meter_log_interval",         meter_log_cfg,       1),
            ("automation_temp_cooldown",   cooldown_cfg,        0),
            ("automation_meter_cooldown",  meter_cooldown_cfg,  0),
            ("device_state_poll_interval", device_poll_cfg,     1),
            ("weather_poll_interval",      weather_poll_cfg,    60),
            ("dashboard_logs_limit",       dashboard_logs_cfg,  1),
        ]
        for field_name, cfg_obj, min_val in numeric_fields:
            raw = request.form.get(field_name, "").strip()
            if raw.isdigit() and int(raw) >= min_val:
                cfg_obj.value = raw

        # Pola numeryczne zmiennoprzecinkowe: (klucz formularza, obiekt Config, minimum)
        float_fields = [
            ("device_poll_timeout", device_poll_timeout_cfg, 0.5),
        ]
        for field_name, cfg_obj, min_val in float_fields:
            raw = request.form.get(field_name, "").strip()
            try:
                val = float(raw)
                if val >= min_val:
                    cfg_obj.value = str(round(val, 2))
            except (ValueError, TypeError):
                pass

        # Dom
        home_name_cfg.value    = request.form.get("home_name", "").strip()
        home_country_cfg.value = request.form.get("home_country", "").strip()
        home_city_cfg.value    = request.form.get("home_city", "").strip()
        home_postal_cfg.value  = request.form.get("home_postal_code", "").strip()
        home_street_cfg.value  = request.form.get("home_street", "").strip()
        home_house_cfg.value   = request.form.get("home_house_number", "").strip()
        home_apt_cfg.value     = request.form.get("home_apartment", "").strip()

        # Max głośność Amplituner: podawana w dB, przeliczana na % do zapisu
        raw_db = request.form.get("yamaha_max_volume_db", "").strip()
        try:
            db_val = float(raw_db)
            pct_val = max(0, min(100, round((db_val + 80) / 0.96)))
            if pct_val >= 0:
                yamaha_max_vol_cfg.value = str(pct_val)
        except (ValueError, TypeError):
            pass

        # Toggles
        yamaha_cfg.value    = "1" if request.form.get("yamaha_enabled") == "1" else "0"
        mibox_cfg.value     = "1" if request.form.get("mibox_enabled") == "1" else "0"
        blebox_cfg.value    = "1" if request.form.get("blebox_enabled") == "1" else "0"
        yeelight_cfg.value  = "1" if request.form.get("yeelight_enabled") == "1" else "0"
        fatek_plc_cfg.value = "1" if request.form.get("fatek_plc_enabled") == "1" else "0"

        # API Key — ręczna edycja (min. 8 znaków, max 128)
        raw_key = request.form.get("api_key", "").strip()
        if 8 <= len(raw_key) <= 128:
            api_key_cfg.value = raw_key
            current_app.config["API_KEY"] = raw_key

        db.session.commit()
        flash("Konfiguracja zapisana.", "success")

    return render_template(
        "admin/config.html",
        sensor_log_cfg=sensor_log_cfg,
        meter_log_cfg=meter_log_cfg,
        cooldown_cfg=cooldown_cfg,
        meter_cooldown_cfg=meter_cooldown_cfg,
        device_poll_cfg=device_poll_cfg,
        device_poll_timeout_cfg=device_poll_timeout_cfg,
        weather_poll_cfg=weather_poll_cfg,
        dashboard_logs_cfg=dashboard_logs_cfg,
        yamaha_max_vol_cfg=yamaha_max_vol_cfg,
        yamaha_max_vol_db=int(round(-80 + 0.96 * (int(yamaha_max_vol_cfg.value) if yamaha_max_vol_cfg.value.isdigit() else 80))),
        yamaha_cfg=yamaha_cfg,
        mibox_cfg=mibox_cfg,
        blebox_cfg=blebox_cfg,
        yeelight_cfg=yeelight_cfg,
        fatek_plc_cfg=fatek_plc_cfg,
        home_name_cfg=home_name_cfg,
        home_country_cfg=home_country_cfg,
        home_city_cfg=home_city_cfg,
        home_postal_cfg=home_postal_cfg,
        home_street_cfg=home_street_cfg,
        home_house_cfg=home_house_cfg,
        home_apt_cfg=home_apt_cfg,
        api_key_cfg=api_key_cfg,
        **_layout_context(),
    )


@admin_bp.post("/config/generate-api-key")
@admin_required
def generate_api_key():
    """Generuje nowy bezpieczny klucz API i zapisuje do bazy + config aplikacji."""
    new_key = secrets.token_hex(32)
    cfg = Config.query.filter_by(key="api_key").first()
    if cfg is None:
        cfg = Config(key="api_key", value=new_key, description="Klucz API klient-serwer")
        db.session.add(cfg)
    else:
        cfg.value = new_key
    db.session.commit()
    current_app.config["API_KEY"] = new_key
    return jsonify({"api_key": new_key})


# ============================================================
# Amplituner Yamaha
# ============================================================

@admin_bp.get("/media")
@login_required
def yamaha_table():
    amps = YamahaAmp.query.order_by(YamahaAmp.id.asc()).all()
    miboxes = MiBox.query.order_by(MiBox.id.asc()).all()
    return render_template("admin/yamaha.html", amps=amps, miboxes=miboxes, **_layout_context())


@admin_bp.get("/media/new")
@admin_required
def yamaha_new():
    rooms = Room.query.order_by(Room.name.asc()).all()
    return render_template("admin/yamaha_new.html", rooms=rooms, **_layout_context())


@admin_bp.get("/media/<int:amp_id>/edit")
@admin_required
def yamaha_edit(amp_id: int):
    amp = YamahaAmp.query.get_or_404(amp_id)
    rooms = Room.query.order_by(Room.name.asc()).all()
    return render_template("admin/yamaha_edit.html", amp=amp, rooms=rooms, **_layout_context())


@admin_bp.post("/media")
@admin_required
def create_yamaha():
    name = request.form.get("name", "").strip()
    ip_address = request.form.get("ip_address", "").strip()
    if not name or not ip_address:
        flash("Nazwa i adres IP amplitunera są wymagane.", "error")
        return redirect(url_for("admin.yamaha_new"))
    port = request.form.get("port", type=int) or 80
    room_id = request.form.get("room_id", type=int) or None
    amp = YamahaAmp(name=name, ip_address=ip_address, port=port, room_id=room_id)
    db.session.add(amp)
    db.session.commit()
    flash(f"Dodano amplituner: {name}.", "success")
    return redirect(url_for("admin.yamaha_table"))


@admin_bp.post("/media/<int:amp_id>/edit")
@admin_required
def update_yamaha(amp_id: int):
    import json
    amp = YamahaAmp.query.get_or_404(amp_id)
    amp.name = request.form.get("name", amp.name).strip() or amp.name
    amp.ip_address = request.form.get("ip_address", amp.ip_address).strip() or amp.ip_address
    amp.port = request.form.get("port", type=int) or amp.port
    amp.room_id = request.form.get("room_id", type=int) or None

    # Parsuj presety tunera FM z formularza
    nums = request.form.getlist("preset_num[]")
    names = request.form.getlist("preset_name[]")
    freqs = request.form.getlist("preset_freq[]")
    presets = []
    for num, name, freq in zip(nums, names, freqs):
        freq_str = freq.strip()
        name_str = name.strip()
        if not freq_str:
            continue
        try:
            freq_val = float(freq_str)
            if not (80.0 <= freq_val <= 110.0):
                continue
        except (ValueError, TypeError):
            continue
        presets.append({
            "num": str(num).strip() or str(len(presets) + 1),
            "name": name_str or f"Preset {len(presets) + 1}",
            "freq": f"{freq_val:.1f}",
        })
    amp.tuner_presets = presets

    db.session.commit()
    flash(f"Zapisano amplituner: {amp.name}.", "success")
    return redirect(url_for("admin.yamaha_table"))


@admin_bp.post("/media/<int:amp_id>/delete")
@admin_required
def delete_yamaha(amp_id: int):
    amp = YamahaAmp.query.get_or_404(amp_id)
    db.session.delete(amp)
    db.session.commit()
    flash(f"Usunięto amplituner: {amp.name}.", "success")
    return redirect(url_for("admin.yamaha_table"))


# ============================================================
# Odtwarzacz multimedialny (MI Box / Android TV)
# ============================================================

@admin_bp.get("/yamaha")
@admin_bp.get("/mibox")
@login_required
def mibox_table():
    return redirect(url_for("admin.yamaha_table"))


@admin_bp.get("/media/player/new")
@admin_required
def mibox_new():
    rooms = Room.query.order_by(Room.name.asc()).all()
    return render_template("admin/mibox_new.html", rooms=rooms, **_layout_context())


@admin_bp.get("/media/player/<int:device_id>/edit")
@admin_required
def mibox_edit(device_id: int):
    device = MiBox.query.get_or_404(device_id)
    rooms = Room.query.order_by(Room.name.asc()).all()
    return render_template("admin/mibox_edit.html", device=device, rooms=rooms, **_layout_context())


@admin_bp.post("/media/player")
@admin_required
def create_mibox():
    name = request.form.get("name", "").strip()
    ip_address = request.form.get("ip_address", "").strip()
    if not name or not ip_address:
        flash("Nazwa i adres IP odtwarzacza są wymagane.", "error")
        return redirect(url_for("admin.mibox_new"))
    kind = "samsung" if request.form.get("kind") == "samsung" else "androidtv"
    port = request.form.get("port", type=int) or (8002 if kind == "samsung" else 5555)
    room_id = request.form.get("room_id", type=int) or None
    device = MiBox(name=name, ip_address=ip_address, port=port, room_id=room_id, kind=kind,
                   mac_address=request.form.get("mac_address", "").strip() or None)
    db.session.add(device)
    db.session.commit()
    flash(f"Dodano odtwarzacz: {name}.", "success")
    return redirect(url_for("admin.yamaha_table"))


@admin_bp.post("/media/player/<int:device_id>/edit")
@admin_required
def update_mibox(device_id: int):
    device = MiBox.query.get_or_404(device_id)
    device.name = request.form.get("name", device.name).strip() or device.name
    device.ip_address = request.form.get("ip_address", device.ip_address).strip() or device.ip_address
    device.port = request.form.get("port", type=int) or device.port
    device.mac_address = request.form.get("mac_address", "").strip() or None
    device.room_id = request.form.get("room_id", type=int) or None
    db.session.commit()
    flash(f"Zapisano odtwarzacz: {device.name}.", "success")
    return redirect(url_for("admin.yamaha_table"))


@admin_bp.post("/media/player/<int:device_id>/pair")
@admin_required
def pair_mibox(device_id: int):
    device = MiBox.query.get_or_404(device_id)
    try:
        samsung_service.pair(device)
        db.session.commit()
        flash(f"Sparowano z: {device.name}.", "success")
    except Exception as exc:
        flash(f"Parowanie nieudane: {exc}", "error")
    return redirect(url_for("admin.mibox_edit", device_id=device.id))


@admin_bp.post("/media/player/<int:device_id>/delete")
@admin_required
def delete_mibox(device_id: int):
    device = MiBox.query.get_or_404(device_id)
    db.session.delete(device)
    db.session.commit()
    flash(f"Usunięto odtwarzacz: {device.name}.", "success")
    return redirect(url_for("admin.yamaha_table"))


# ============================================================
#  Akcje (automatyzacje)
# ============================================================

TRIGGER_TYPES = [
    ("device_on", "Urządzenie włączone"),
    ("device_off", "Urządzenie wyłączone"),
    ("temp_above", "Temperatura większa niż"),
    ("temp_below", "Temperatura mniejsza niż"),
    ("meter_above", "Wartość miernika większa niż"),
    ("meter_below", "Wartość miernika mniejsza niż"),
]

@admin_bp.get("/automations")
@login_required
def automations_table():
    automations = Automation.query.order_by(Automation.id.asc()).all()
    return render_template("admin/automations.html", automations=automations, **_layout_context())


@admin_bp.get("/automations/new")
@admin_required
def automations_new():
    devices = Device.query.order_by(Device.name.asc()).all()
    action_devices = [d for d in devices if d.type != "temperature_sensor"]
    return render_template(
        "admin/automation_new.html",
        devices=devices,
        action_devices=action_devices,
        trigger_types=TRIGGER_TYPES,
        **_layout_context(),
    )


@admin_bp.get("/automations/<int:auto_id>/edit")
@admin_required
def automations_edit(auto_id: int):
    auto = Automation.query.get_or_404(auto_id)
    devices = Device.query.order_by(Device.name.asc()).all()
    action_devices = [d for d in devices if d.type != "temperature_sensor"]
    selected_actions = {a.device_id: a.target_state for a in auto.actions}
    return render_template(
        "admin/automation_edit.html",
        auto=auto,
        devices=devices,
        action_devices=action_devices,
        trigger_types=TRIGGER_TYPES,
        selected_actions=selected_actions,
        **_layout_context(),
    )


@admin_bp.post("/automations")
@admin_required
def create_automation():
    name = request.form.get("name", "").strip()
    trigger_type = request.form.get("trigger_type", "")
    trigger_device_id = request.form.get("trigger_device_id", type=int)
    trigger_value = request.form.get("trigger_value", type=float)
    is_enabled = "is_enabled" in request.form
    action_device_ids = request.form.getlist("action_device_ids")
    start_delay = max(0, request.form.get("start_delay", 0, type=int))
    stop_delay = max(0, request.form.get("stop_delay", 0, type=int))

    if not name or not trigger_type or not trigger_device_id:
        flash("Nazwa, typ wyzwalacza i urządzenie źródłowe są wymagane.", "error")
        return redirect(url_for("admin.automations_new"))

    auto = Automation(
        name=name,
        trigger_type=trigger_type,
        trigger_device_id=trigger_device_id,
        trigger_value=trigger_value if trigger_type in ("temp_above", "temp_below", "meter_above", "meter_below") else None,
        is_enabled=is_enabled,
        start_delay=start_delay,
        stop_delay=stop_delay,
    )
    db.session.add(auto)
    db.session.flush()

    for did in action_device_ids:
        target_state = request.form.get(f"action_state_{did}", "on")
        if target_state not in {"on", "off"} and not target_state.startswith("brightness:"):
            target_state = "on"
        db.session.add(AutomationAction(
            automation_id=auto.id,
            device_id=int(did),
            target_state=target_state,
        ))

    db.session.commit()
    flash(f"Dodano akcję: {name}.", "success")
    return redirect(url_for("admin.automations_table"))


@admin_bp.post("/automations/<int:auto_id>/edit")
@admin_required
def update_automation(auto_id: int):
    auto = Automation.query.get_or_404(auto_id)
    name = request.form.get("name", "").strip()
    trigger_type = request.form.get("trigger_type", "")
    trigger_device_id = request.form.get("trigger_device_id", type=int)
    trigger_value = request.form.get("trigger_value", type=float)
    is_enabled = "is_enabled" in request.form
    action_device_ids = request.form.getlist("action_device_ids")
    start_delay = max(0, request.form.get("start_delay", 0, type=int))
    stop_delay = max(0, request.form.get("stop_delay", 0, type=int))

    if not name or not trigger_type or not trigger_device_id:
        flash("Nazwa, typ wyzwalacza i urządzenie źródłowe są wymagane.", "error")
        return redirect(url_for("admin.automations_edit", auto_id=auto_id))

    auto.name = name
    auto.trigger_type = trigger_type
    auto.trigger_device_id = trigger_device_id
    auto.trigger_value = trigger_value if trigger_type in ("temp_above", "temp_below", "meter_above", "meter_below") else None
    auto.is_enabled = is_enabled
    auto.start_delay = start_delay
    auto.stop_delay = stop_delay

    AutomationAction.query.filter_by(automation_id=auto.id).delete(synchronize_session=False)
    for did in action_device_ids:
        target_state = request.form.get(f"action_state_{did}", "on")
        if target_state not in {"on", "off"} and not target_state.startswith("brightness:"):
            target_state = "on"
        db.session.add(AutomationAction(
            automation_id=auto.id,
            device_id=int(did),
            target_state=target_state,
        ))

    db.session.commit()
    flash(f"Zapisano akcję: {auto.name}.", "success")
    return redirect(url_for("admin.automations_table"))


@admin_bp.post("/automations/<int:auto_id>/delete")
@admin_required
def delete_automation(auto_id: int):
    auto = Automation.query.get_or_404(auto_id)
    db.session.delete(auto)
    db.session.commit()
    flash(f"Usunięto akcję: {auto.name}.", "success")
    return redirect(url_for("admin.automations_table"))
