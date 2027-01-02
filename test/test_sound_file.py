"""An alert rings when its sound file is a full path, and when the file is gone.

The real ringing code runs, and the tests read the file that each sound plays.
A file that is not found gives the default sound of an alarm or a timer. A
reminder and an event have no default sound, so the skill speaks them.
"""
import datetime as dt
from pathlib import Path
from unittest.mock import Mock, patch

import pytest
import time_machine
from test_move_to_a_past_time import Run

import ovos_skill_alerts
from ovos_skill_alerts.util import AlertType
from ovos_skill_alerts.util.config import find_resource_file

NOW = dt.datetime(2026, 3, 4, 22, tzinfo=dt.timezone.utc)
SEVEN = dt.datetime(2026, 3, 5, 7, tzinfo=dt.timezone.utc)
SOUNDS = Path(ovos_skill_alerts.__file__).parent / "res" / "snd"
#: the setting of the sound and the default sound of each type
DEFAULT = {AlertType.ALARM: ("sound_alarm", "default-alarm.wav"),
           AlertType.TIMER: ("sound_timer", "default-timer.wav")}
NO_FILES = ["{home}/gone.mp3", "{home}", ".", "*", "**beep.mp3", "gone.mp3", 5, True, ["beep.mp3"]]


class Ringer:
    """The skill with its real scheduler, in a home folder of its own."""

    def __init__(self, home, clock):
        self.home, self.clock = home, clock
        # the skill waits 3 seconds for each answer that does not come
        with patch("ovos_bus_client.apis.gui.can_use_gui", return_value=False):
            self.run = Run(home, clock)
        self.run.bus.on("mycroft.volume.get", lambda message: self.run.bus.emit(
            message.response({"percent": 0.5})))
        self.run.manager._callback_expiration = self.run.skill._alert_expired
        self.run.skill.settings.update(speak_alarm=False, speak_timer=False)
        self.wav = home / ".mycroft" / "gym.wav"
        self.wav.parent.mkdir()
        self.wav.touch()

    def path(self, name):
        return name.format(home=self.home) if isinstance(name, str) else name

    def rings(self, kind, **kwargs):
        """The files that play, and the dialogs, when an alert rings."""
        self.run.add(SEVEN, kind=kind, **kwargs)
        # the skill waits one second between two sounds
        with patch("ovos_skill_alerts.play_audio") as play, \
                patch("ovos_skill_alerts.time") as clock, \
                patch.object(self.run.skill, "speak_dialog", Mock()) as speak:
            clock.time.side_effect = range(0, 1000, 20)
            self.clock.move_to(SEVEN)
            self.run.service.tick()
        return [Path(call.args[0]) for call in play.call_args_list], \
            [call.args[0] for call in speak.call_args_list]


@pytest.fixture
def ringer(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    # every skill with this id reads the settings that a test stores
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    with time_machine.travel(NOW, tick=False) as clock:
        ringer = Ringer(tmp_path, clock)
        yield ringer
        ringer.run.skill.shutdown()
        ringer.run.skill.default_shutdown()
        ringer.run.service.shutdown()


@pytest.mark.parametrize("name", NO_FILES + [None, ""])
@pytest.mark.parametrize("kind", DEFAULT)
def test_a_setting_that_is_no_file_gives_the_default_sound(ringer, kind, name):
    setting, default = DEFAULT[kind]
    ringer.run.skill.settings[setting] = ringer.path(name)
    assert ringer.rings(kind) == ([SOUNDS / default] * 60, [])


@pytest.mark.parametrize("name", NO_FILES)
@pytest.mark.parametrize("kind", DEFAULT)
def test_an_alert_without_its_file_plays_the_sound_of_the_settings(ringer, kind, name):
    ringer.run.skill.settings[DEFAULT[kind][0]] = str(ringer.wav)
    assert ringer.rings(kind, audio_file=ringer.path(name)) == ([ringer.wav] * 60, [])


@pytest.mark.parametrize("name", NO_FILES)
@pytest.mark.parametrize("kind", [AlertType.REMINDER, AlertType.EVENT])
def test_a_reminder_without_its_file_is_spoken(ringer, kind, name):
    played, spoken = ringer.rings(kind, audio_file=ringer.path(name))
    assert (played, set(spoken)) == ([], {"expired_reminder"})


@pytest.mark.parametrize("kind", DEFAULT)
def test_a_full_path_in_the_settings_plays(ringer, kind):
    ringer.run.skill.settings[DEFAULT[kind][0]] = str(ringer.wav)
    assert ringer.rings(kind) == ([ringer.wav] * 60, [])


@pytest.mark.parametrize("kind", [
    AlertType.ALARM, AlertType.TIMER, AlertType.REMINDER, AlertType.EVENT])
def test_the_file_of_an_alert_plays(ringer, kind):
    """A new alert with the name "gym" gets this file from the folder ~/.mycroft."""
    file = find_resource_file("gym", ["wav"])
    assert file == str(ringer.wav)
    assert ringer.rings(kind, audio_file=file) == (
        [ringer.wav] * 60, ["expired_audio_alert_intro"])


def test_a_file_that_is_gone_is_one_error_in_the_log(ringer):
    ringer.run.skill.settings["sound_alarm"] = ringer.path("{home}/gone.mp3")
    with patch("ovos_skill_alerts.LOG.error") as error:
        ringer.rings(AlertType.ALARM)
    error.assert_called_once_with(f"This is no sound file: '{ringer.home}/gone.mp3'")
