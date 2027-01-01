from __future__ import annotations

from app.models import DeviceLog
from app.services.device_service import control_device, resolve_target_state

from .base import FlaskTestCase


class DeviceServiceTests(FlaskTestCase):
    def test_target_resolution_handles_toggle_and_brightness_bounds(self) -> None:
        device = self.create_device()
        device.last_state = "on"
        device.meta = {"brightness": 45}

        self.assertEqual(resolve_target_state(device, "toggle", None), "off")
        self.assertEqual(resolve_target_state(device, "set_brightness", "140"), "brightness:100")
        self.assertEqual(resolve_target_state(device, "set_brightness", "-5"), "brightness:1")

    def test_mock_control_updates_state_and_records_device_log(self) -> None:
        device = self.create_device()

        control_device(device, "turn_on", source="test")

        self.assertEqual(device.last_state, "on")
        self.assertEqual(DeviceLog.query.filter_by(device_id=device.id).one().value, "on")

    def test_control_rejects_disabled_devices_and_sensor_actions(self) -> None:
        disabled = self.create_device()
        disabled.enabled = False
        sensor = self.create_device(device_type="temperature_sensor")

        with self.assertRaises(ValueError):
            control_device(disabled, "turn_on")
        with self.assertRaises(ValueError):
            control_device(sensor, "turn_on")
