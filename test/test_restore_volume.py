"""After an alarm, the volume is what it was before."""
import datetime as dt
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest
from ovos_config.locale import get_default_tz
from ovos_utils.messagebus import FakeBus

from ovos_skill_alerts import AlertSkill
from ovos_skill_alerts.util import AlertState, AlertType
from ovos_skill_alerts.util.alert import Alert

ALARM_VOLUME = 0.9


def _ring(volume):
    """Ring an alarm until its timeout. ``volume`` is what the device answers, or None."""
    bus, sent = FakeBus(), []
    bus.on("mycroft.volume.set", lambda m: sent.append(m.data["percent"]))
    if volume is not None:
        bus.on("mycroft.volume.get",
               lambda m: bus.emit(m.response({"percent": volume, "muted": False})))
    alarm = Alert.create(
        expiration=dt.datetime.now(get_default_tz()) + dt.timedelta(hours=1),
        alert_name="alarm", alert_type=AlertType.ALARM)
    skill = SimpleNamespace(
        bus=bus, settings={"escalate_volume": False}, play_volume=ALARM_VOLUME,
        alert_timeout_seconds=0, alarm_sound_file="beep.mp3", speak_alarm=False,
        snooze_duration=dt.timedelta(minutes=5), deactivate=Mock(),
        _display_expiration=Mock(), _delete_homescreen_notification=Mock(),
        _release_gui_alarm=Mock(), _update_homescreen=Mock(),
        alert_manager=Mock(get_alert=Mock(return_value=alarm),
                           get_alert_status=Mock(return_value=AlertState.ACTIVE)))
    skill._restore_volume = lambda: AlertSkill._restore_volume(skill)
    with patch("ovos_skill_alerts.play_audio"):
        AlertSkill._play_notify_expired(skill, alarm)
    return skill, alarm, sent


ENDS = {
    "timeout": lambda skill, alarm: None,
    "dismissal": lambda skill, alarm: AlertSkill._dismiss_alert(skill, alarm.ident),
    "snooze": lambda skill, alarm: AlertSkill._snooze_alert(skill, alarm),
}


@pytest.mark.parametrize("volume", [0.3, 0.0])
@pytest.mark.parametrize("end", ENDS.values(), ids=ENDS)
def test_the_volume_comes_back(volume, end):
    skill, alarm, sent = _ring(volume)
    end(skill, alarm)
    assert sent[0] == ALARM_VOLUME
    assert sent[1:] == [volume] * len(sent[1:])
    assert len(sent) > 1


@pytest.mark.parametrize("end", ENDS.values(), ids=ENDS)
def test_an_unknown_volume_is_not_set(end):
    skill, alarm, sent = _ring(None)
    end(skill, alarm)
    assert sent == [ALARM_VOLUME]
