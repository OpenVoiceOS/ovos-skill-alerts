"""A cancel finds an alert that the storage holds under a name of ovos-date-parser."""
import datetime as dt
import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from ovos_bus_client.message import Message
from ovos_config.locale import get_default_tz
from ovos_utils.fakebus import FakeBus
from ovos_workshop.skills.ovos import OVOSSkill

from ovos_skill_alerts import AlertSkill
from ovos_skill_alerts.util import AlertType
from ovos_skill_alerts.util.alert import Alert
from ovos_skill_alerts.util.alert_manager import AlertManager

SKILL_ID = "ovos-skill-alerts"


def _at(hour, minute):
    return (dt.datetime.now(get_default_tz()) + dt.timedelta(days=2)).replace(
        hour=hour, minute=minute, second=0, microsecond=0)


def _in(**length):
    return dt.datetime.now(get_default_tz()).replace(microsecond=0) + dt.timedelta(**length)


def _names_after(utterance, stored, alert_type, lang, tmp_path):
    """The names that stay after the cancel of ``utterance``.

    :param stored: the names in the storage, each with its time
    """
    alerts = [Alert.create(expiration=when, alert_name=name, alert_type=alert_type, lang=lang)
              for name, when in stored.items()]
    (tmp_path / "alerts.json").write_text(json.dumps(
        {"missed": {}, "pending": {alert.ident: alert.serialize for alert in alerts}}))
    owner = OVOSSkill(skill_id=SKILL_ID, bus=FakeBus())
    manager = AlertManager(str(tmp_path), owner, (Mock(), Mock()))
    assert len(manager.pending_alerts) == len(stored)
    skill = SimpleNamespace(lang=lang, alert_manager=manager, speak_dialog=Mock(),
                            ask_selection=Mock(), get_response=Mock(return_value=None),
                            _cancel_alert=manager.rm_alert)
    for name in ("_get_alerts_list", "_resolve_requested_alert", "_pick_one_by_name"):
        setattr(skill, name, getattr(AlertSkill, name).__get__(skill))
    AlertSkill.handle_cancel_alert(skill, Message(
        "cancel_alert.intent", {"utterance": utterance, "lang": lang}, {"lang": lang}))
    owner.default_shutdown()
    return sorted(alert.alert_name for alert in manager.pending_alerts.values())


@pytest.mark.parametrize("lang, utterance, stored, cancelled", [
    ("en-US", "cancel the half past six in the evening alarm",
     {"6:30 AM alarm": (6, 30), "6:30 PM alarm": (18, 30), "swim": (9, 0)}, "6:30 PM alarm"),
    ("en-US", "cancel the swim alarm",
     {"6:30 AM alarm": (6, 30), "6:30 PM alarm": (18, 30), "swim alarm": (9, 0)}, "swim alarm"),
    ("de-DE", "lösche den Wecker um halb sieben abends",
     {"06:30 uhr morgens wecker": (6, 30), "06:30 uhr abends wecker": (18, 30),
      "schwimmen": (9, 0)}, "06:30 uhr abends wecker"),
])
def test_one_stored_alarm_is_cancelled(lang, utterance, stored, cancelled, tmp_path):
    left = _names_after(utterance, {name: _at(*time) for name, time in stored.items()},
                        AlertType.ALARM, lang, tmp_path)
    assert left == sorted(set(stored) - {cancelled})


@pytest.mark.parametrize("utterance", [
    pytest.param("cancel the 45 minute timer", marks=pytest.mark.xfail(
        strict=True, reason="#553: the length is read as a point in time")),
    "cancel the forty five minutes timer",
])
def test_a_timer_is_cancelled_by_its_length(utterance, tmp_path):
    left = _names_after(utterance, {"twenty five minutes timer": _in(minutes=25),
                                    "forty five minutes timer": _in(minutes=40)},
                        AlertType.TIMER, "en-US", tmp_path)
    assert left == ["twenty five minutes timer"]
