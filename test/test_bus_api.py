"""ovos.alerts.create / ovos.alerts.cancel: what other skills may ask of alerts.

A calendar skill sets "remind me an hour before", a shopping-list skill adds
"milk" to the list alerts keeps - over the bus, quietly (the asking skill
speaks). The real skill and AlertManager on a FakeBus, with a store on disk.
"""
import datetime as dt
import json
import tempfile
from unittest.mock import Mock

import pytest
import time_machine
from ovos_bus_client.message import Message
from ovos_utils.fakebus import FakeBus

from ovos_skill_alerts import AlertSkill
from ovos_skill_alerts.util import AlertType
from ovos_skill_alerts.util.parse_utils import has_default_name


@pytest.fixture
def skill():
    bus = FakeBus()
    s = AlertSkill(bus=bus, skill_id="ovos-skill-alerts.openvoiceos", alerts_path=tempfile.mkdtemp())
    s.speak = Mock()
    s.speak_dialog = Mock()
    s._update_homescreen = Mock()
    yield s
    s.shutdown()
    s.default_shutdown()


def ask(skill, msg_type, data):
    got = []
    skill.bus.on(msg_type + ".response", got.append)
    skill.bus.emit(Message(msg_type, data))
    skill.bus.remove(msg_type + ".response", got.append)
    assert got, f"no {msg_type}.response"
    return got[-1].data


def pending(skill):
    return skill.alert_manager.get_alerts()["pending"]


def test_a_reminder_from_another_skill(skill):
    at = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=2)).replace(microsecond=0)
    r = ask(skill, "ovos.alerts.create", {"alert_type": "reminder", "name": "Emils fodbold",
                                          "expiration": at.isoformat()})
    assert r["ok"] is True and r["ident"]
    alert = skill.alert_manager.get_alert(r["ident"])
    assert alert.alert_type == AlertType.REMINDER and alert.alert_name == "Emils fodbold"
    assert alert.expiration == at
    assert json.loads(r["alert"])["alert_name"] == "Emils fodbold"
    skill.speak.assert_not_called()
    skill.speak_dialog.assert_not_called()


def test_a_timer_by_duration_gets_a_default_name(skill):
    r = ask(skill, "ovos.alerts.create", {"alert_type": "timer", "duration": 600})
    alert = skill.alert_manager.get_alert(r["ident"])
    assert alert.alert_type == AlertType.TIMER and alert.alert_name
    left = (alert.expiration - dt.datetime.now(alert.expiration.tzinfo)).total_seconds()
    assert 590 < left <= 600


@pytest.mark.parametrize("second", [0.0, 0.4, 0.999999])
@pytest.mark.parametrize("duration, name", [
    (45, "forty-five seconds timer"), (600, "ten minutes timer"), (7200, "two hours timer")])
def test_the_default_name_of_a_timer_is_its_whole_length(skill, second, duration, name):
    """The clock goes on while the skill works."""
    start = dt.datetime(2026, 3, 4, 10, tzinfo=dt.timezone.utc) + dt.timedelta(seconds=second)
    with time_machine.travel(start, tick=True):
        r = ask(skill, "ovos.alerts.create", {"alert_type": "timer", "duration": duration,
                                              "lang": "en-US"})
        alert = skill.alert_manager.get_alert(r["ident"])
        assert alert.alert_name == name
        assert has_default_name(alert, "en-US")
        skill.alert_manager.rm_alert(r["ident"])


def test_a_weekly_alarm(skill):
    at = dt.datetime.now(dt.timezone.utc).replace(microsecond=0) + dt.timedelta(days=1)
    r = ask(skill, "ovos.alerts.create", {"alert_type": "alarm", "expiration": at.isoformat(),
                                          "repeat_days": [0, 2, 4]})
    alert = skill.alert_manager.get_alert(r["ident"])
    assert {d.value for d in alert.repeat_days} == {0, 2, 4}


def test_a_list_and_its_items(skill):
    r = ask(skill, "ovos.alerts.create", {"alert_type": "todo", "name": "Indkøb"})
    assert r["ok"]
    listed = r["ident"]
    # by name, case aside - an empty list is found too
    milk = ask(skill, "ovos.alerts.create", {"alert_type": "todo", "name": "mælk", "list": "indkøb"})
    bread = ask(skill, "ovos.alerts.create", {"alert_type": "todo", "name": "brød", "list": listed})
    assert milk["ok"] and bread["ok"]
    assert set(skill.alert_manager.get_alert(listed).children) == {milk["ident"], bread["ident"]}
    # done: off the list, the list stays
    assert ask(skill, "ovos.alerts.cancel", {"ident": milk["ident"]}) == {"ok": True, "ident": milk["ident"]}
    names = [a.alert_name for a in pending(skill)]
    assert "mælk" not in names and "brød" in names and "Indkøb" in names


def test_a_list_twice_is_refused(skill):
    ask(skill, "ovos.alerts.create", {"alert_type": "todo", "name": "Indkøb"})
    r = ask(skill, "ovos.alerts.create", {"alert_type": "todo", "name": "indkøb"})
    assert r["ok"] is False and "exists" in r["error"]


def test_cancel_removes_and_answers(skill):
    at = dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=1)
    r = ask(skill, "ovos.alerts.create", {"alert_type": "event", "name": "Tandlæge",
                                          "expiration": at.isoformat()})
    assert ask(skill, "ovos.alerts.cancel", {"ident": r["ident"]})["ok"] is True
    assert r["ident"] not in [a.ident for a in pending(skill)]
    assert ask(skill, "ovos.alerts.cancel", {"ident": r["ident"]})["ok"] is False


@pytest.mark.parametrize("data", [
    {},
    {"alert_type": "nap"},
    {"alert_type": "reminder", "name": "no time"},
    {"alert_type": "todo"},
    {"alert_type": "todo", "name": "x", "list": "no such list"},
    {"alert_type": "alarm", "expiration": "tomorrow-ish"},
])
def test_what_can_not_be_made_is_answered_not_raised(skill, data):
    r = ask(skill, "ovos.alerts.create", data)
    assert r["ok"] is False and r["error"]
    assert pending(skill) == []


def test_a_past_time_is_refused(skill):
    past = ask(skill, "ovos.alerts.create", {"alert_type": "alarm", "expiration": "2000-01-01T00:00"})
    assert past["ok"] is False and past["error"] == "expiration is in the past"
    timer = ask(skill, "ovos.alerts.create", {"alert_type": "timer", "duration": -60})
    assert timer["ok"] is False and timer["error"] == "expiration is in the past"
    assert pending(skill) == []


def test_a_repeating_alarm_with_a_past_anchor_is_kept(skill):
    daily = ask(skill, "ovos.alerts.create", {"alert_type": "alarm", "expiration": "2000-01-01T07:00",
                                              "repeat_days": [0, 1, 2, 3, 4, 5, 6]})
    assert daily["ok"] is True
    assert len(pending(skill)) == 1


def test_an_alert_whose_until_has_passed_is_refused(skill):
    ended = ask(skill, "ovos.alerts.create", {"alert_type": "alarm", "expiration": "2000-01-01T07:00",
                                              "until": "2000-02-01T07:00", "repeat_days": [0, 1, 2, 3, 4, 5, 6]})
    assert ended["ok"] is False and ended["error"] == "expiration is in the past"
    assert pending(skill) == []


def test_an_unhashable_ident_is_answered_not_raised(skill):
    cancelled = ask(skill, "ovos.alerts.cancel", {"ident": ["x"]})
    assert cancelled["ok"] is False and cancelled["error"] == "ident must be a string"


def test_cancelling_a_list_cancels_its_items(skill):
    listed = ask(skill, "ovos.alerts.create", {"alert_type": "todo", "name": "Indkøb"})["ident"]
    ask(skill, "ovos.alerts.create", {"alert_type": "todo", "name": "mælk", "list": listed})
    ask(skill, "ovos.alerts.create", {"alert_type": "todo", "name": "brød", "list": listed})
    assert ask(skill, "ovos.alerts.cancel", {"ident": listed}) == {"ok": True, "ident": listed}
    assert pending(skill) == []
