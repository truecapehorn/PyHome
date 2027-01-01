from __future__ import annotations

import unittest
from unittest.mock import patch

from app import create_app
from app.config import Config
from app.extensions import db
from app.models import Device, Room


class FlaskTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        with (
            patch.object(Config, "SQLALCHEMY_DATABASE_URI", "sqlite://"),
            patch.object(Config, "API_KEY", "test-api-key"),
            patch("app.start_scheduler"),
            patch("app._resolve_last_change_date", return_value="test"),
        ):
            cls.app = create_app()
        cls.app.config["TESTING"] = True

    def setUp(self) -> None:
        self._app_context = self.app.app_context()
        self._app_context.push()
        db.session.remove()
        db.drop_all()
        db.create_all()
        self.client = self.app.test_client()

    def tearDown(self) -> None:
        db.session.remove()
        self._app_context.pop()

    def api_headers(self) -> dict[str, str]:
        return {"X-API-Key": self.app.config["API_KEY"]}

    def create_device(self, *, device_type: str = "light", name: str = "Test light") -> Device:
        room = Room(name="Test room")
        db.session.add(room)
        db.session.flush()
        device = Device(
            room_id=room.id,
            name=name,
            type=device_type,
            ip_address="127.0.0.1",
            controller_model="Test",
            controller_name="Test controller",
            meta={},
        )
        db.session.add(device)
        db.session.commit()
        return device
