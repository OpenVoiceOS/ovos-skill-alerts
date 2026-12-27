"""Numbered answers to either alert picker must refer to an offered choice."""
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from ovos_skill_alerts import AlertSkill


@pytest.mark.parametrize("pick", [AlertSkill._pick_one_by_name, AlertSkill._pick_one_by_time])
@pytest.mark.parametrize("answer, expected", [
    ("five", None), ("-1", None), ("zero", None), ("one", 0), ("two", 1)
])
def test_numbered_alert_selection(pick, answer, expected, monkeypatch):
    monkeypatch.setattr("ovos_skill_alerts.util.parse_utils.get_default_lang", lambda: "en-US")
    now = datetime.now(UTC)
    alerts = [SimpleNamespace(alert_name="timer", expiration=now + timedelta(hours=i))
              for i in (1, 2)]

    def respond(dialog, validator, data):
        # get_response retries on False and returns None if the user cancels.
        result = validator(answer)
        if expected is None:
            assert result is False
            return None
        return result

    skill = SimpleNamespace(lang="en-US", use_24hour=True, speak=Mock(),
                            speak_dialog=Mock(), ask_selection=Mock(return_value=None),
                            get_response=respond)
    chosen = pick(skill, alerts)
    assert chosen is (alerts[expected] if expected is not None else None)
