from __future__ import annotations

from .device_service import create_device_log
from ..extensions import db
from ..models import Device, Home, Room, Scene, SceneDevice, Schedule, ScheduleDevice, Setting, User


ROOM_TYPES = {
    "Salon": "living_room",
    "Kuchnia": "kitchen",
    "Łazienka": "bathroom",
    "Wejscie": "entry",
    "Wejście": "entry",
    "Mały Pokój": "room",
    "Kotłownia": "utility",
}


DEVICE_BLUEPRINTS = [
    {
        "controller_model": "switchBoxD",
        "controller_name": "HALOSPOTY",
        "ip_address": "192.168.1.201",
        "channels": [
            {
                "name": "Halospoty lewe",
                "room": "Wejscie",
                "type": "light",
                "priority": 5,
                "address_index": 0,
            },
            {
                "name": "Halospoty prawe",
                "room": "Wejscie",
                "type": "light",
                "priority": 5,
                "address_index": 1,
            },
        ],
    },
    {
        "controller_model": "switchBoxD",
        "controller_name": "KOTLOWNIA",
        "ip_address": "192.168.1.203",
        "channels": [
            {
                "name": "Piecyk",
                "room": "Kotłownia",
                "type": "heater",
                "priority": 2,
                "address_index": 0,
            },
            {
                "name": "Wiatrak",
                "room": "Kotłownia",
                "type": "fan",
                "priority": 4,
                "address_index": 1,
            },
        ],
    },
    {
        "controller_model": "switchBoxD",
        "controller_name": "KUCHNIA",
        "ip_address": "192.168.1.204",
        "channels": [
            {
                "name": "Mały Pokój",
                "room": "Mały Pokój",
                "type": "light",
                "priority": 5,
                "address_index": 0,
            },
            {
                "name": "Kuchnia",
                "room": "Kuchnia",
                "type": "light",
                "priority": 5,
                "address_index": 1,
            },
        ],
    },
    {
        "controller_model": "switchBoxD",
        "controller_name": "LAZIENKA",
        "ip_address": "192.168.1.207",
        "channels": [
            {
                "name": "Oświetlenie górne",
                "room": "Łazienka",
                "type": "light",
                "priority": 5,
                "address_index": 0,
            },
            {
                "name": "Wentylator",
                "room": "Łazienka",
                "type": "fan",
                "priority": 4,
                "address_index": 1,
            },
        ],
    },
    {
        "controller_model": "switchBox",
        "controller_name": "SCHODY",
        "ip_address": "192.168.1.208",
        "channels": [
            {
                "name": "Schody",
                "room": "Salon",
                "type": "light",
                "priority": 5,
                "address_index": 0,
            }
        ],
    },
    {
        "controller_model": "tempSensor",
        "controller_name": "tempSensor-salon",
        "ip_address": "192.168.1.209",
        "channels": [
            {
                "name": "Temperatura salon",
                "room": "Salon",
                "type": "temperature_sensor",
                "priority": 1,
                "address_index": 0,
                "initial_state": "21.6",
            }
        ],
    },
    {
        "controller_model": "switchBoxD",
        "controller_name": "Wejscie",
        "ip_address": "192.168.1.211",
        "channels": [
            {
                "name": "Zewnętrzne",
                "room": "Wejscie",
                "type": "light",
                "priority": 5,
                "address_index": 0,
            },
            {
                "name": "Wejście",
                "room": "Wejscie",
                "type": "light",
                "priority": 5,
                "address_index": 1,
            },
        ],
    },
]


def ensure_seed_data(api_key: str) -> None:
    if Home.query.first():
        ensure_setting("APIKEY", api_key)
        # Upewnij się, że istnieje przynajmniej jeden admin
        if not User.query.filter_by(role="admin").first():
            admin = User(username="admin", role="admin")
            admin.set_password("admin")
            db.session.add(admin)
            db.session.commit()
        return

    home = Home(name="Traugutta", address="Traugutta 6/5")
    db.session.add(home)
    db.session.flush()

    # Utwórz domyślnego administratora powiązanego z domem
    admin = User(username="admin", role="admin", home_id=home.id)
    admin.set_password("admin")
    db.session.add(admin)

    rooms = {}
    for room_name in ["Salon", "Kuchnia", "Łazienka", "Wejscie", "Mały Pokój", "Kotłownia"]:
        room = Room(home_id=home.id, name=room_name, type=ROOM_TYPES.get(room_name, "generic"))
        db.session.add(room)
        rooms[room_name] = room

    db.session.flush()

    created_devices = {}
    for blueprint in DEVICE_BLUEPRINTS:
        for channel in blueprint["channels"]:
            room = rooms[channel["room"]]
            initial_state = channel.get("initial_state", "off")
            capabilities = ["read"]
            if channel["type"] != "temperature_sensor":
                capabilities.extend(["toggle", "turn_on", "turn_off"])

            device = Device(
                room_id=room.id,
                name=channel["name"],
                type=channel["type"],
                protocol="rest_http",
                ip_address=blueprint["ip_address"],
                port=80,
                address_index=channel["address_index"],
                last_state=initial_state,
                priority=channel["priority"],
                controller_model=blueprint["controller_model"],
                controller_name=blueprint["controller_name"],
                capabilities=capabilities,
                meta={
                    "channel_name": channel["name"],
                    "channel_index": channel["address_index"],
                    "room_name": room.name,
                },
            )
            db.session.add(device)
            db.session.flush()
            created_devices[device.name] = device
            create_device_log(device, initial_state, source="seed")

    scene_exit = Scene(name="Wyjście z domu")
    scene_return = Scene(name="Powrót")
    db.session.add_all([scene_exit, scene_return])
    db.session.flush()

    for device_name in [
        "Halospoty lewe",
        "Halospoty prawe",
        "Kuchnia",
        "Oświetlenie górne",
        "Schody",
        "Zewnętrzne",
        "Wejście",
    ]:
        db.session.add(
            SceneDevice(
                scene_id=scene_exit.id,
                device_id=created_devices[device_name].id,
                target_state="off",
            )
        )

    for device_name in ["Zewnętrzne", "Wejście"]:
        db.session.add(
            SceneDevice(
                scene_id=scene_return.id,
                device_id=created_devices[device_name].id,
                target_state="on",
            )
        )

    schedule = Schedule(
        room_id=rooms["Wejscie"].id,
        name="Wieczorne światła wejścia",
        week_day="1-7",
        start_time="18:00",
        stop_time="23:00",
        is_enabled=True,
    )
    db.session.add(schedule)
    db.session.flush()

    for device_name in ["Zewnętrzne", "Wejście"]:
        db.session.add(
            ScheduleDevice(
                schedule_id=schedule.id,
                device_id=created_devices[device_name].id,
            )
        )

    ensure_setting("APIKEY", api_key)
    db.session.commit()


def ensure_setting(key: str, value: str) -> None:
    setting = Setting.query.filter_by(key=key).first()
    if setting:
        if setting.value != value:
            setting.value = value
            db.session.commit()
        return

    db.session.add(Setting(key=key, value=value))
    db.session.commit()
