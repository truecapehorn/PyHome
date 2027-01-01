from __future__ import annotations

from unittest.mock import patch

from app.extensions import db
from app.models import Automation, AutomationAction, DeviceGroup, Scene, SceneDevice, Schedule, Temperature, User

from .base import FlaskTestCase


class ApiTests(FlaskTestCase):
    def test_health_is_public_and_devices_require_api_key(self) -> None:
        health = self.client.get("/api/health")
        devices = self.client.get("/api/devices")
        wrong_key = self.client.get("/api/devices", headers={"X-API-Key": "wrong"})

        self.assertEqual(health.status_code, 200)
        self.assertEqual(health.json["status"], "ok")
        self.assertEqual(devices.status_code, 401)
        self.assertEqual(wrong_key.status_code, 401)

    def test_weather_endpoint_reports_cached_data_or_unavailable(self) -> None:
        with patch("app.routes.api.weather_service.get_cached_weather", return_value=None):
            unavailable = self.client.get("/api/weather", headers=self.api_headers())
        with patch(
            "app.routes.api.weather_service.get_cached_weather",
            return_value={"temperature": 18},
        ):
            available = self.client.get("/api/weather", headers=self.api_headers())

        self.assertEqual(unavailable.status_code, 503)
        self.assertEqual(available.status_code, 200)
        self.assertEqual(available.json["temperature"], 18)

    def test_device_list_returns_payload_with_valid_api_key(self) -> None:
        device = self.create_device()

        response = self.client.get("/api/devices", headers=self.api_headers())

        self.assertEqual(response.status_code, 200)
        self.assertEqual([item["name"] for item in response.json], [device.name])

    def test_client_login_checks_credentials_and_returns_permissions(self) -> None:
        user = User(username="operator", role="user")
        user.set_password("secret")
        db.session.add(user)
        db.session.commit()

        response = self.client.post(
            "/api/auth/login",
            json={"username": "operator", "password": "secret"},
        )
        rejected = self.client.post(
            "/api/auth/login",
            json={"username": "operator", "password": "wrong"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json["permissions"]["can_control_devices"])
        self.assertEqual(response.json["api_key"], self.app.config["API_KEY"])
        self.assertEqual(rejected.status_code, 401)

    def test_client_password_change_validates_and_updates_password(self) -> None:
        user = User(username="operator", role="user")
        user.set_password("oldpass")
        db.session.add(user)
        db.session.commit()

        too_short = self.client.post(
            "/api/auth/change-password",
            json={
                "username": "operator",
                "current_password": "oldpass",
                "new_password": "abc",
            },
        )
        changed = self.client.post(
            "/api/auth/change-password",
            json={
                "username": "operator",
                "current_password": "oldpass",
                "new_password": "newpass",
            },
        )

        self.assertEqual(too_short.status_code, 400)
        self.assertEqual(changed.status_code, 200)
        self.assertTrue(user.check_password("newpass"))

    def test_timer_rejects_non_numeric_minutes_and_clamps_negative_minutes(self) -> None:
        device = self.create_device()

        rejected = self.client.patch(
            f"/api/device/{device.id}/timer",
            json={"auto_off_minutes": "invalid"},
            headers=self.api_headers(),
        )
        updated = self.client.patch(
            f"/api/device/{device.id}/timer",
            json={"auto_off_minutes": -5, "auto_off_enabled": True},
            headers=self.api_headers(),
        )

        self.assertEqual(rejected.status_code, 400)
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.json["meta"]["auto_off_minutes"], 0)
        self.assertTrue(updated.json["meta"]["auto_off_enabled"])

    def test_temperature_endpoint_validates_and_persists_reading(self) -> None:
        device = self.create_device(device_type="temperature_sensor")

        missing = self.client.post(
            f"/api/device/{device.id}/temperature",
            json={},
            headers=self.api_headers(),
        )
        with patch("app.routes.api.evaluate_automations_for_temperature") as evaluate:
            response = self.client.post(
                f"/api/device/{device.id}/temperature",
                json={"value": "21.5", "unit": "C"},
                headers=self.api_headers(),
            )

        self.assertEqual(missing.status_code, 400)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json["value"], 21.5)
        self.assertEqual(Temperature.query.count(), 1)
        evaluate.assert_called_once()

    def test_create_scene_defaults_invalid_target_to_on(self) -> None:
        device = self.create_device()

        response = self.client.post(
            "/api/scenes",
            json={
                "name": "Evening",
                "devices": [
                    {"device_id": device.id, "target_state": "brightness:80"},
                    {"device_id": device.id, "target_state": "brightness:101"},
                ],
            },
            headers=self.api_headers(),
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(
            [item["target_state"] for item in response.json["devices"]],
            ["brightness:80", "on"],
        )
        self.assertEqual(Scene.query.count(), 1)
        self.assertEqual(SceneDevice.query.count(), 2)

        scene_id = response.json["id"]
        updated = self.client.put(
            f"/api/scenes/{scene_id}",
            json={"name": "Updated evening", "devices": [{"device_id": device.id, "target_state": "off"}]},
            headers=self.api_headers(),
        )
        deleted = self.client.delete(
            f"/api/scenes/{scene_id}",
            headers=self.api_headers(),
        )

        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.json["name"], "Updated evening")
        self.assertEqual(updated.json["devices"][0]["target_state"], "off")
        self.assertEqual(deleted.status_code, 200)
        self.assertEqual(Scene.query.count(), 0)
        self.assertEqual(SceneDevice.query.count(), 0)

    def test_create_schedule_clamps_brightness_to_supported_range(self) -> None:
        device = self.create_device()

        response = self.client.post(
            "/api/schedules",
            json={
                "name": "Morning",
                "device_ids": [
                    {"device_id": device.id, "target_brightness": 120},
                ],
            },
            headers=self.api_headers(),
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json["devices"][0]["target_brightness"], 100)

    def test_schedule_can_be_updated_and_deleted(self) -> None:
        schedule = Schedule(
            name="Old name",
            week_day="1-7",
            start_time="08:00",
            stop_time="09:00",
        )
        db.session.add(schedule)
        db.session.commit()

        updated = self.client.put(
            f"/api/schedules/{schedule.id}",
            json={"name": "New name", "start_time": "09:30"},
            headers=self.api_headers(),
        )
        deleted = self.client.delete(
            f"/api/schedules/{schedule.id}",
            headers=self.api_headers(),
        )

        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.json["name"], "New name")
        self.assertEqual(updated.json["start_time"], "09:30")
        self.assertEqual(deleted.status_code, 200)
        self.assertEqual(Schedule.query.count(), 0)

    def test_automation_crud_validates_trigger_and_persists_actions(self) -> None:
        device = self.create_device()
        invalid = self.client.post(
            "/api/automations",
            json={
                "name": "Invalid",
                "trigger_type": "unknown",
                "trigger_device_id": device.id,
            },
            headers=self.api_headers(),
        )
        created = self.client.post(
            "/api/automations",
            json={
                "name": "Heating",
                "trigger_type": "temp_above",
                "trigger_device_id": device.id,
                "trigger_value": 22.5,
                "start_delay": -10,
                "actions": [{"device_id": device.id, "target_state": "invalid"}],
            },
            headers=self.api_headers(),
        )
        automation_id = created.json["id"]
        updated = self.client.put(
            f"/api/automations/{automation_id}",
            json={
                "name": "Updated heating",
                "trigger_type": "device_off",
                "actions": [{"device_id": device.id, "target_state": "off"}],
            },
            headers=self.api_headers(),
        )
        deleted = self.client.delete(
            f"/api/automations/{automation_id}",
            headers=self.api_headers(),
        )

        self.assertEqual(invalid.status_code, 400)
        self.assertEqual(created.status_code, 201)
        self.assertEqual(created.json["trigger_value"], 22.5)
        self.assertEqual(created.json["start_delay"], 0)
        self.assertEqual(created.json["actions"][0]["target_state"], "on")
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.json["name"], "Updated heating")
        self.assertEqual(updated.json["actions"][0]["target_state"], "off")
        self.assertEqual(deleted.status_code, 200)
        self.assertEqual(Automation.query.count(), 0)
        self.assertEqual(AutomationAction.query.count(), 0)

    def test_group_control_skips_sensor_devices(self) -> None:
        switch = self.create_device()
        sensor = self.create_device(device_type="temperature_sensor", name="Sensor")
        created = self.client.post(
            "/api/groups",
            json={"name": "All", "device_ids": [switch.id, sensor.id]},
            headers=self.api_headers(),
        )
        group_id = created.json["id"]

        invalid_action = self.client.post(
            f"/api/groups/{group_id}/control",
            json={"action": "invalid"},
            headers=self.api_headers(),
        )
        with patch("app.routes.api.control_device") as control:
            response = self.client.post(
                f"/api/groups/{group_id}/control",
                json={"action": "on"},
                headers=self.api_headers(),
            )

        self.assertEqual(created.status_code, 201)
        self.assertEqual(invalid_action.status_code, 400)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json["status"], "ok")
        self.assertEqual(response.json["group"]["device_count"], 1)
        control.assert_called_once()

        updated = self.client.put(
            f"/api/groups/{group_id}",
            json={"name": "Switches", "device_ids": [switch.id]},
            headers=self.api_headers(),
        )
        deleted = self.client.delete(
            f"/api/groups/{group_id}",
            headers=self.api_headers(),
        )
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.json["name"], "Switches")
        self.assertEqual(deleted.status_code, 200)
        self.assertEqual(DeviceGroup.query.count(), 0)

    def test_backup_export_contains_saved_devices(self) -> None:
        device = self.create_device()

        response = self.client.get("/backup/export")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json["schema_version"], 1)
        self.assertEqual(response.json["devices"][0]["name"], device.name)

    def test_activation_rejects_invalid_scene_state(self) -> None:
        scene = Scene(name="Evening")
        db.session.add(scene)
        db.session.commit()

        response = self.client.post(
            f"/api/scenes/{scene.id}/activate",
            json={"state": "toggle"},
            headers=self.api_headers(),
        )

        self.assertEqual(response.status_code, 400)
