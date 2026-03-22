from __future__ import annotations

from datetime import datetime

import bcrypt
from flask_login import UserMixin

from .extensions import db


class Config(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    key = db.Column(db.String(64), unique=True, nullable=False)
    value = db.Column(db.String(255), nullable=False)
    description = db.Column(db.String(255), nullable=True)

class TimestampMixin:
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    updated_at = db.Column(
        db.DateTime,
        default=datetime.utcnow,
        onupdate=datetime.utcnow,
        nullable=False,
    )


# Domyślne uprawnienia dla roli "user"
DEFAULT_USER_PERMISSIONS = {
    "can_control_devices": True,
    "can_edit_scenes": False,
    "can_edit_schedules": False,
    "can_edit_groups": False,
    "can_edit_automations": False,
    "can_access_admin": False,
}

# Domyślne uprawnienia dla roli "admin" (pełne)
DEFAULT_ADMIN_PERMISSIONS = {
    "can_control_devices": True,
    "can_edit_scenes": True,
    "can_edit_schedules": True,
    "can_edit_groups": True,
    "can_edit_automations": True,
    "can_access_admin": True,
}


class User(UserMixin, TimestampMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    email = db.Column(db.String(255), nullable=True)
    role = db.Column(db.String(20), default="user", nullable=False)  # "admin" | "user"
    home_id = db.Column(db.Integer, db.ForeignKey("home.id"), nullable=True)
    permissions = db.Column(db.JSON, default=dict, nullable=False)

    home = db.relationship("Home", backref="users")

    def set_password(self, password: str) -> None:
        self.password_hash = bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()

    def check_password(self, password: str) -> bool:
        return bcrypt.checkpw(password.encode(), self.password_hash.encode())

    def get_permissions(self) -> dict:
        """Zwraca uprawnienia użytkownika (admin ma zawsze pełne)."""
        if self.role == "admin":
            return DEFAULT_ADMIN_PERMISSIONS.copy()
        defaults = DEFAULT_USER_PERMISSIONS.copy()
        if self.permissions:
            defaults.update(self.permissions)
        return defaults

    def has_permission(self, perm: str) -> bool:
        return self.get_permissions().get(perm, False)


class Home(TimestampMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    address = db.Column(db.String(255), nullable=False)
    # Pola struktury adresu (mogą być None dla wstecznej kompatybilności)
    country = db.Column(db.String(80), nullable=True)
    city = db.Column(db.String(120), nullable=True)
    postal_code = db.Column(db.String(20), nullable=True)
    street = db.Column(db.String(200), nullable=True)
    house_number = db.Column(db.String(20), nullable=True)
    apartment = db.Column(db.String(20), nullable=True)
    rooms = db.relationship("Room", back_populates="home", cascade="all, delete-orphan")


class Room(TimestampMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    home_id = db.Column(db.Integer, db.ForeignKey("home.id"), nullable=False)
    name = db.Column(db.String(120), nullable=False)
    type = db.Column(db.String(50), default="generic", nullable=False)

    home = db.relationship("Home", back_populates="rooms")
    devices = db.relationship("Device", back_populates="room", cascade="all, delete-orphan")
    schedules = db.relationship("Schedule", back_populates="room", cascade="all, delete-orphan")


class Device(TimestampMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    room_id = db.Column(db.Integer, db.ForeignKey("room.id"), nullable=False)
    name = db.Column(db.String(120), nullable=False)
    type = db.Column(db.String(50), nullable=False)
    protocol = db.Column(db.String(50), default="rest_http", nullable=False)
    ip_address = db.Column(db.String(64), nullable=False)
    port = db.Column(db.Integer, default=80, nullable=False)
    address_index = db.Column(db.Integer, default=0, nullable=False)
    last_state = db.Column(db.String(50), default="unknown", nullable=False)
    priority = db.Column(db.Integer, default=5, nullable=False)
    controller_model = db.Column(db.String(80), nullable=False)
    controller_name = db.Column(db.String(120), nullable=False)
    enabled = db.Column(db.Boolean, default=True, nullable=False)
    capabilities = db.Column(db.JSON, default=list, nullable=False)
    meta = db.Column(db.JSON, default=dict, nullable=False)

    room = db.relationship("Room", back_populates="devices")
    logs = db.relationship(
        "DeviceLog",
        back_populates="device",
        cascade="all, delete-orphan",
        order_by="desc(DeviceLog.timestamp)",
    )
    temperatures = db.relationship(
        "Temperature",
        back_populates="device",
        cascade="all, delete-orphan",
        order_by="desc(Temperature.timestamp)",
    )
    schedule_links = db.relationship(
        "ScheduleDevice",
        back_populates="device",
        cascade="all, delete-orphan",
    )
    scene_links = db.relationship(
        "SceneDevice",
        back_populates="device",
        cascade="all, delete-orphan",
    )
    group_links = db.relationship(
        "DeviceGroupMember",
        back_populates="device",
        cascade="all, delete-orphan",
    )


class Temperature(TimestampMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    device_id = db.Column(db.Integer, db.ForeignKey("device.id"), nullable=False)
    value = db.Column(db.Float, nullable=False)
    unit = db.Column(db.String(10), default="C", nullable=False)
    timestamp = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    device = db.relationship("Device", back_populates="temperatures")


class Schedule(TimestampMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    room_id = db.Column(db.Integer, db.ForeignKey("room.id"), nullable=True)
    home_id = db.Column(db.Integer, db.ForeignKey("home.id"), nullable=True)
    name = db.Column(db.String(120), nullable=False)
    week_day = db.Column(db.String(40), nullable=False)
    start_time = db.Column(db.String(5), nullable=False)
    start_type = db.Column(db.String(10), default="time", nullable=False)   # "time"|"sunrise"|"sunset"
    start_offset = db.Column(db.Integer, default=0, nullable=False)          # przesunięcie w minutach
    stop_time = db.Column(db.String(5), nullable=False)
    stop_type = db.Column(db.String(10), default="time", nullable=False)
    stop_offset = db.Column(db.Integer, default=0, nullable=False)
    is_enabled = db.Column(db.Boolean, default=True, nullable=False)

    room = db.relationship("Room", back_populates="schedules")
    home = db.relationship("Home", backref="schedules")
    devices = db.relationship(
        "ScheduleDevice",
        back_populates="schedule",
        cascade="all, delete-orphan",
    )
    scenes = db.relationship(
        "ScheduleScene",
        back_populates="schedule",
        cascade="all, delete-orphan",
    )
    yamaha_actions = db.relationship(
        "ScheduleYamahaAction",
        back_populates="schedule",
        cascade="all, delete-orphan",
    )


class ScheduleDevice(TimestampMixin, db.Model):
    __tablename__ = "schedule_devices"

    id = db.Column(db.Integer, primary_key=True)
    schedule_id = db.Column(db.Integer, db.ForeignKey("schedule.id"), nullable=False)
    device_id = db.Column(db.Integer, db.ForeignKey("device.id"), nullable=False)
    target_brightness = db.Column(db.Integer, nullable=True)  # 1-100 dla dimmerów

    schedule = db.relationship("Schedule", back_populates="devices")
    device = db.relationship("Device", back_populates="schedule_links")


class ScheduleScene(TimestampMixin, db.Model):
    __tablename__ = "schedule_scenes"

    id = db.Column(db.Integer, primary_key=True)
    schedule_id = db.Column(db.Integer, db.ForeignKey("schedule.id"), nullable=False)
    scene_id = db.Column(db.Integer, db.ForeignKey("scene.id"), nullable=False)

    schedule = db.relationship("Schedule", back_populates="scenes")
    scene = db.relationship("Scene", back_populates="schedule_links")


class Scene(TimestampMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    devices = db.relationship(
        "SceneDevice",
        back_populates="scene",
        cascade="all, delete-orphan",
    )
    schedule_links = db.relationship(
        "ScheduleScene",
        back_populates="scene",
        cascade="all, delete-orphan",
    )
    yamaha_actions = db.relationship(
        "SceneYamahaAction",
        back_populates="scene",
        cascade="all, delete-orphan",
    )


class SceneDevice(TimestampMixin, db.Model):
    __tablename__ = "scene_devices"

    id = db.Column(db.Integer, primary_key=True)
    scene_id = db.Column(db.Integer, db.ForeignKey("scene.id"), nullable=False)
    device_id = db.Column(db.Integer, db.ForeignKey("device.id"), nullable=False)
    target_state = db.Column(db.String(50), nullable=False)

    scene = db.relationship("Scene", back_populates="devices")
    device = db.relationship("Device", back_populates="scene_links")


class DeviceGroup(TimestampMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    members = db.relationship(
        "DeviceGroupMember",
        back_populates="group",
        cascade="all, delete-orphan",
    )


class DeviceGroupMember(TimestampMixin, db.Model):
    __tablename__ = "device_group_members"

    id = db.Column(db.Integer, primary_key=True)
    group_id = db.Column(db.Integer, db.ForeignKey("device_group.id"), nullable=False)
    device_id = db.Column(db.Integer, db.ForeignKey("device.id"), nullable=False)

    group = db.relationship("DeviceGroup", back_populates="members")
    device = db.relationship("Device", back_populates="group_links")


class DeviceLog(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    device_id = db.Column(db.Integer, db.ForeignKey("device.id"), nullable=False)
    value = db.Column(db.String(120), nullable=False)
    source = db.Column(db.String(50), default="system", nullable=False)
    timestamp = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    device = db.relationship("Device", back_populates="logs")


class Setting(TimestampMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    key = db.Column(db.String(80), unique=True, nullable=False)
    value = db.Column(db.String(255), nullable=False)


# ============================================================
# Amplituner Yamaha
# ============================================================

class YamahaAmp(TimestampMixin, db.Model):
    __tablename__ = "yamaha_amp"

    id = db.Column(db.Integer, primary_key=True)
    home_id = db.Column(db.Integer, db.ForeignKey("home.id"), nullable=True)
    name = db.Column(db.String(120), nullable=False)
    ip_address = db.Column(db.String(64), nullable=False)
    port = db.Column(db.Integer, default=80, nullable=False)
    last_power = db.Column(db.String(10), default="standby", nullable=False)
    last_volume = db.Column(db.Integer, default=-300, nullable=False)
    last_input = db.Column(db.String(50), default="HDMI1", nullable=False)
    last_mute = db.Column(db.Boolean, default=False, nullable=False)
    last_tuner_freq = db.Column(db.String(10), default="100.0", nullable=False)

    home = db.relationship("Home", backref="yamaha_amps")

    schedule_actions = db.relationship(
        "ScheduleYamahaAction",
        back_populates="amp",
        cascade="all, delete-orphan",
    )
    scene_actions = db.relationship(
        "SceneYamahaAction",
        back_populates="amp",
        cascade="all, delete-orphan",
    )


class ScheduleYamahaAction(TimestampMixin, db.Model):
    __tablename__ = "schedule_yamaha_actions"

    id = db.Column(db.Integer, primary_key=True)
    schedule_id = db.Column(db.Integer, db.ForeignKey("schedule.id"), nullable=False)
    amp_id = db.Column(db.Integer, db.ForeignKey("yamaha_amp.id"), nullable=False)
    power = db.Column(db.String(10), nullable=False)
    input = db.Column(db.String(50), nullable=True)
    volume = db.Column(db.Integer, nullable=True)
    tuner_freq = db.Column(db.String(20), nullable=True)

    schedule = db.relationship("Schedule", back_populates="yamaha_actions")
    amp = db.relationship("YamahaAmp", back_populates="schedule_actions")


class SceneYamahaAction(TimestampMixin, db.Model):
    __tablename__ = "scene_yamaha_actions"

    id = db.Column(db.Integer, primary_key=True)
    scene_id = db.Column(db.Integer, db.ForeignKey("scene.id"), nullable=False)
    amp_id = db.Column(db.Integer, db.ForeignKey("yamaha_amp.id"), nullable=False)
    power = db.Column(db.String(10), nullable=False)
    input = db.Column(db.String(50), nullable=True)
    volume = db.Column(db.Integer, nullable=True)
    tuner_freq = db.Column(db.String(20), nullable=True)

    scene = db.relationship("Scene", back_populates="yamaha_actions")
    amp = db.relationship("YamahaAmp", back_populates="scene_actions")


# ============================================================
# Automatyzacje (Akcje warunkowe)
# ============================================================

class Automation(TimestampMixin, db.Model):
    """Reguła automatyzacji: GDY warunek → WYKONAJ akcje na urządzeniach."""
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    is_enabled = db.Column(db.Boolean, default=True, nullable=False)
    # Typ wyzwalacza: device_on, device_off, temp_above, temp_below
    trigger_type = db.Column(db.String(30), nullable=False)
    # Urządzenie-wyzwalacz (źródło zdarzenia)
    trigger_device_id = db.Column(db.Integer, db.ForeignKey("device.id"), nullable=False)
    # Wartość progowa (dla temperature triggers), np. 22.5
    trigger_value = db.Column(db.Float, nullable=True)
    # Ostatnie wyzwolenie (anty-oscylacja dla temperatury)
    last_triggered_at = db.Column(db.DateTime, nullable=True)

    trigger_device = db.relationship("Device", foreign_keys=[trigger_device_id])
    actions = db.relationship(
        "AutomationAction",
        back_populates="automation",
        cascade="all, delete-orphan",
    )


class AutomationAction(TimestampMixin, db.Model):
    """Pojedyncza akcja wykonywana przez automatyzację."""
    __tablename__ = "automation_action"

    id = db.Column(db.Integer, primary_key=True)
    automation_id = db.Column(db.Integer, db.ForeignKey("automation.id"), nullable=False)
    device_id = db.Column(db.Integer, db.ForeignKey("device.id"), nullable=False)
    target_state = db.Column(db.String(50), nullable=False)  # "on" / "off"

    automation = db.relationship("Automation", back_populates="actions")
    device = db.relationship("Device")
