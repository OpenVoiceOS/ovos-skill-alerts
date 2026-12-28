"""The clock of the alarm screen on a 12-hour device, in the language of the alarm."""
import datetime as dt
from unittest.mock import patch

import pytest

from ovos_skill_alerts.util.alert import Alert, AlertType
from ovos_skill_alerts.util.ui_models import build_alarm_data


@pytest.mark.parametrize("lang, hour, minute, digits, period", [
    ("en-US", 9, 5, "9:05", "AM"),
    ("en-US", 18, 30, "6:30", "PM"),
    ("de-DE", 9, 5, "09:05 uhr", "morgens"),
    ("de-DE", 18, 30, "06:30 uhr", "abends"),
    ("de-DE", 0, 5, "12:05 uhr", "nachts"),
    # these two have a clock of 24 hours only, so no word follows the digits
    ("kab", 18, 30, "18:30", ""),
    ("pl-PL", 18, 30, "18:30", ""),
])
def test_digits_and_day_period_have_their_own_field(lang, hour, minute, digits, period):
    tomorrow = dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=1)
    alarm = Alert.create(
        expiration=tomorrow.replace(hour=hour, minute=minute, second=0, microsecond=0),
        alert_name="test", alert_type=AlertType.ALARM, lang=lang)
    with patch("ovos_skill_alerts.util.ui_models.use_24h_format", return_value=False):
        display = build_alarm_data(alarm)
    assert (display["alarmTime"], display["alarmAmPm"]) == (digits, period)
