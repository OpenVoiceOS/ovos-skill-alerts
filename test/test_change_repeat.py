"""A spoken change of the repeat days is stored, and the alarm rings on these days.

The real handler, storage and scheduler run together. The clock stands at
Wednesday 4 March 2026, 22:00.
"""
import datetime as dt
from unittest.mock import Mock, patch

import pytest
from ovos_bus_client.message import Message
from test_move_to_a_past_time import _march, run  # noqa: F401

from ovos_skill_alerts.util import EVERYDAY, WEEKDAYS, WEEKENDS, Weekdays


def _change(run, utterance, lang="en-US", **data):
    speak = Mock()
    with patch.multiple(run.skill, speak_dialog=speak, _display_alert=Mock()):
        run.skill.handle_change_repeat(Message(
            "change_repeat.intent", {"utterance": utterance, "lang": lang, **data}, {"lang": lang}))
    assert speak.call_args[0][0] == "alert_rescheduled_repeat"
    alert, = run.manager.pending_alerts.values()
    return alert


def _rings(alert, count):
    times = [alert.expiration] + [alert.advance() for _ in range(count - 1)]
    return [(time.day, time.hour) for time in times]


@pytest.mark.parametrize("lang, utterance, days", [
    ("en-US", "change the alarm for tomorrow to a daily alarm", EVERYDAY),
    ("en-US", "change my alarm to repeat every day", EVERYDAY),
    ("en-US", "change my alarm to repeat on weekdays", WEEKDAYS),
    ("en-US", "change my alarm to repeat on weekends", WEEKENDS),
    ("en-US", "change my alarm to repeat every monday and friday", {Weekdays.MON, Weekdays.FRI}),
    ("de-DE", "ändere meinen Alarm so, dass er jeden Tag wiederholt wird", EVERYDAY),
])
def test_the_new_days_are_stored(run, lang, utterance, days):
    run.add(_march(5, 7))
    alert = _change(run, utterance, lang)
    assert alert.repeat_days == set(days)
    assert alert.data["repeat_days"] == sorted(int(day) for day in days)


def test_the_slot_of_the_intent_file(run):
    run.add(_march(5, 7))
    alert = _change(run, "change my alarm to repeat every monday", repeat="monday")
    assert alert.repeat_days == {Weekdays.MON}


@pytest.mark.parametrize("old, utterance, rings", [
    ({"repeat_days": set(EVERYDAY)}, "change my alarm to repeat every friday",
     [(6, 7), (13, 7), (20, 7)]),
    ({"repeat_frequency": dt.timedelta(days=1)}, "change my alarm to repeat every friday",
     [(6, 7), (13, 7), (20, 7)]),
    ({"repeat_days": set(EVERYDAY)}, "change my alarm to repeat every 2 days",
     [(6, 7), (8, 7), (10, 7)]),
])
def test_a_repeating_alarm_takes_the_new_rule(run, old, utterance, rings):
    run.add(_march(5, 7), **old)
    assert _rings(_change(run, utterance), 3) == rings


@pytest.mark.xfail(strict=True, reason="the first ring is not on a repeat day (#619)")
def test_an_alarm_that_rang_once_starts_on_a_repeat_day(run):
    run.add(_march(5, 7))
    assert _rings(_change(run, "change my alarm to repeat every monday"), 2) == [(9, 7), (16, 7)]


def test_the_alarm_rings_on_the_new_days(run):
    run.add(_march(5, 7))
    _change(run, "change my alarm to repeat every day")
    assert [run.rings_by(_march(day, 7, 0, 1)) for day in (5, 6, 7)] == [1, 2, 3]
