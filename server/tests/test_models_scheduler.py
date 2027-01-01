from __future__ import annotations

from unittest.mock import patch

from app.models import User
from app.services.scheduler import _resolve_trigger_time, weekday_matches

from .base import FlaskTestCase


class UserPermissionTests(FlaskTestCase):
    def test_admin_always_receives_all_permissions(self) -> None:
        user = User(username="admin", role="admin", permissions={"can_access_admin": False})

        self.assertTrue(user.has_permission("can_access_admin"))
        self.assertTrue(user.has_permission("can_edit_automations"))

    def test_user_permissions_merge_with_defaults(self) -> None:
        user = User(
            username="operator",
            role="user",
            permissions={"can_edit_scenes": True},
        )

        self.assertTrue(user.has_permission("can_edit_scenes"))
        self.assertTrue(user.has_permission("can_control_devices"))
        self.assertFalse(user.has_permission("can_access_admin"))


class SchedulerHelpersTests(FlaskTestCase):
    def test_weekday_matching_supports_single_days_ranges_and_lists(self) -> None:
        self.assertTrue(weekday_matches("1, 3-5", 1))
        self.assertTrue(weekday_matches("1, 3-5", 4))
        self.assertFalse(weekday_matches("1, 3-5", 2))
        self.assertFalse(weekday_matches("1, 3-5", 6))

    def test_fixed_time_trigger_is_returned_unchanged(self) -> None:
        self.assertEqual(_resolve_trigger_time("time", "08:15", 0), "08:15")
        self.assertIsNone(_resolve_trigger_time("none", "08:15", 0))

    def test_sun_trigger_applies_offset_and_clamps_to_day(self) -> None:
        with patch(
            "app.services.weather.get_sun_times_today",
            return_value={"sunrise": "06:30", "sunset": "18:45"},
        ):
            self.assertEqual(_resolve_trigger_time("sunrise", "", -45), "05:45")
            self.assertEqual(_resolve_trigger_time("sunset", "", 30), "19:15")
            self.assertEqual(_resolve_trigger_time("sunrise", "", -500), "00:00")
            self.assertEqual(_resolve_trigger_time("sunset", "", 500), "23:59")

    def test_sun_trigger_returns_none_when_weather_data_is_unavailable(self) -> None:
        with patch("app.services.weather.get_sun_times_today", return_value=None):
            self.assertIsNone(_resolve_trigger_time("sunrise", "", 0))
