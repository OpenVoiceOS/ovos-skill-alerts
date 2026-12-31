"""After an alarm, the volume is what it was before."""
import datetime as dt
from threading import RLock
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest
from ovos_config.locale import get_default_tz
from ovos_utils.messagebus import FakeBus

from ovos_skill_alerts import AlertSkill
from ovos_skill_alerts.util import AlertState, AlertType
from ovos_skill_alerts.util.alert import Alert

ALARM_VOLUME = 0.9


class Device:
    """A device with a volume. ``answers`` says whether it tells the volume."""

    def __init__(self, volume, answers=True):
        self.volume, self.sent, self.bus = volume, [], FakeBus()
        self.bus.on("mycroft.volume.set", self._set)
        if answers:
            self.bus.on("mycroft.volume.get", self._tell)

    def _set(self, message):
        self.volume = message.data["percent"]
        self.sent.append(self.volume)

    def _tell(self, message):
        self.bus.emit(message.response({"percent": self.volume, "muted": False}))


def _alert(alert_type=AlertType.ALARM):
    return Alert.create(
        expiration=dt.datetime.now(get_default_tz()) + dt.timedelta(hours=1),
        alert_name="alert", alert_type=alert_type)


def _skill(device, *alerts, timeout=0):
    alerts = {alert.ident: alert for alert in alerts}
    skill = SimpleNamespace(
        bus=device.bus, settings={"escalate_volume": False}, play_volume=ALARM_VOLUME,
        alert_timeout_seconds=timeout, alarm_sound_file="beep.mp3",
        timer_sound_file="beep.mp3", speak_alarm=False, speak_timer=False,
        snooze_duration=dt.timedelta(minutes=5), deactivate=Mock(),
        original_volume=None, _loud_alerts=set(), _volume_lock=RLock(),
        _display_expiration=Mock(), _delete_homescreen_notification=Mock(),
        _release_gui_alarm=Mock(), _update_homescreen=Mock(), _speak_notify_expired=Mock(),
        alert_manager=Mock(get_alert=alerts.get,
                           get_alert_status=Mock(return_value=AlertState.ACTIVE)))
    for name in ("_raise_volume", "_restore_volume", "_ring"):
        if hasattr(AlertSkill, name):
            setattr(skill, name, getattr(AlertSkill, name).__get__(skill))
    return skill


ENDS = {
    "timeout": lambda skill, alarm: None,
    "dismissal": lambda skill, alarm: AlertSkill._dismiss_alert(skill, alarm.ident),
    "snooze": lambda skill, alarm: AlertSkill._snooze_alert(skill, alarm),
}


def _ring_and_end(device, end):
    alarm = _alert()
    skill = _skill(device, alarm)
    with patch("ovos_skill_alerts.play_audio"):
        AlertSkill._play_notify_expired(skill, alarm)
    end(skill, alarm)


@pytest.mark.parametrize("volume", [0.3, 0.0])
@pytest.mark.parametrize("end", ENDS.values(), ids=ENDS)
def test_the_volume_comes_back(volume, end):
    device = Device(volume)
    _ring_and_end(device, end)
    assert device.sent[0] == ALARM_VOLUME
    assert device.volume == volume


@pytest.mark.parametrize("end", ENDS.values(), ids=ENDS)
def test_an_unknown_volume_is_not_set(end):
    device = Device(0.3, answers=False)
    _ring_and_end(device, end)
    assert device.sent == [ALARM_VOLUME]


def test_an_alert_that_is_spoken_puts_the_volume_back():
    """A reminder with no sound of its own is spoken."""
    device, reminder = Device(0.3), _alert(AlertType.REMINDER)
    AlertSkill._play_notify_expired(_skill(device, reminder), reminder)
    assert (device.sent[0], device.volume) == (ALARM_VOLUME, 0.3)


@pytest.mark.parametrize("alarm_ends_first", [False, True])
def test_a_timer_during_an_alarm(alarm_ends_first):
    """The alert volume holds until both have ended, and then the first volume returns."""
    device, during, plays = Device(0.3), [], []
    alarm, timer = _alert(), _alert(AlertType.TIMER)
    skill = _skill(device, alarm, timer, timeout=1)

    def play(sound):
        plays.append(sound)
        if len(plays) == 1:  # the alarm rings, and the timer goes off
            AlertSkill._play_notify_expired(skill, timer)
            if not alarm_ends_first:
                during.append(device.volume)
        elif alarm_ends_first:  # the timer rings
            AlertSkill._dismiss_alert(skill, alarm.ident)
            during.append(device.volume)
        return Mock()

    with patch("ovos_skill_alerts.play_audio", side_effect=play):
        AlertSkill._play_notify_expired(skill, alarm)
    assert during == [ALARM_VOLUME]
    assert device.volume == 0.3


def _ring_a_timer(skill, device):
    """Whether the volume from before returns after a timer the next day."""
    device.volume = 0.4
    timer = _alert(AlertType.TIMER)
    with patch("ovos_skill_alerts.play_audio"):
        AlertSkill._play_notify_expired(skill, timer)
    return device.volume == 0.4


def test_a_media_alarm_that_nobody_dismisses():
    device, alarm = Device(0.3), _alert()
    alarm.ocp_request = {"uri": "http://example.com/a.mp3"}
    skill = _skill(device, alarm)
    with patch("ovos_skill_alerts.ocp_request", return_value=True):
        AlertSkill._play_notify_expired(skill, alarm)
    assert device.volume == 0.3
    assert _ring_a_timer(skill, device)


def test_a_sound_that_cannot_play():
    """play_audio gives None when the device has no player."""
    device, alarm = Device(0.3), _alert()
    skill = _skill(device, alarm, timeout=1)
    with patch("ovos_skill_alerts.play_audio", return_value=None), \
            pytest.raises(AttributeError):
        AlertSkill._play_notify_expired(skill, alarm)
    assert device.volume == 0.3
    skill.alert_timeout_seconds = 0
    assert _ring_a_timer(skill, device)
