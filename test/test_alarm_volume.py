"""An alarm always plays its sound, whatever its volume and timeout settings are.

The real ringing code runs. A speaker on the bus follows the volume messages,
and the tests read the volume that each sound is heard at.
"""
import datetime as dt
import time
from unittest.mock import Mock, patch

import pytest
import time_machine

from test_move_to_a_past_time import Run

NOW = dt.datetime(2026, 3, 4, 22, tzinfo=dt.timezone.utc)
SEVEN = dt.datetime(2026, 3, 5, 7, tzinfo=dt.timezone.utc)


class Speaker:
    """The volume control of a device, from 0 to 1."""

    def __init__(self, bus):
        self.volume = 0.5
        self.heard = []
        bus.on("mycroft.volume.get", lambda message: bus.emit(
            message.response({"percent": self.volume})))
        bus.on("mycroft.volume.set", lambda message: self._turn_to(message.data["percent"]))
        bus.on("mycroft.volume.increase", lambda message: self._turn_to(
            self.volume + message.data.get("percent", 0.1)))

    def _turn_to(self, volume):
        # after a ring, the skill sends the answer to its question for the volume
        if isinstance(volume, (int, float)):
            self.volume = min(1, round(volume, 2))

    def play(self, sound):
        self.heard.append(self.volume)
        return Mock()


@pytest.fixture
def heard(tmp_path, monkeypatch):
    """``heard(**settings)`` rings an alarm and gives the volume of each sound."""
    # every skill with this id reads the settings that a test stores
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    with time_machine.travel(NOW, tick=False) as clock:
        run = Run(tmp_path, clock)
        speaker = Speaker(run.bus)
        run.manager._callback_expiration = run.skill._alert_expired

        def _heard(**settings):
            run.skill.settings.update(settings)
            run.add(SEVEN)
            # the skill waits one second between two sounds
            with patch("ovos_skill_alerts.play_audio", side_effect=speaker.play), \
                    patch("ovos_skill_alerts.time", Mock()):
                clock.move_to(SEVEN)
                run.service.tick()
                deadline = time.monotonic() + 3
                while not run.manager.missed_alerts and time.monotonic() < deadline:
                    time.sleep(0.02)
            return speaker.heard

        yield _heard
        run.skill.shutdown()
        run.skill.default_shutdown()
        run.service.shutdown()


@pytest.mark.parametrize("volume", [90, None, "loud", -5])
def test_the_volume_goes_up_from_10_percent_to_the_volume_that_is_set(heard, volume):
    """A volume that is negative or not a number counts as the default, 90."""
    levels = heard(play_volume=volume)
    assert len(levels) == 60
    assert levels == sorted(levels)
    assert (levels[0], levels[30]) == (0.1, 0.9)
    assert set(levels) == {0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9}


@pytest.mark.parametrize("volume", [100, 150])
def test_the_volume_goes_up_to_the_loudest(heard, volume):
    levels = heard(play_volume=volume)
    assert (len(levels), levels[0], levels[30]) == (60, 0.1, 1)


@pytest.mark.parametrize("volume", [0, 5, 9, 10])
def test_an_alarm_that_escalates_rings_at_10_percent_or_more(heard, volume):
    assert heard(play_volume=volume) == [0.1] * 60


@pytest.mark.parametrize("volume, level", [(90, 0.9), (5, 0.1)])
def test_a_timeout_that_is_too_short_for_the_steps(heard, volume, level):
    assert heard(timeout_min=0.25, play_volume=volume) == [level] * 15


def test_a_low_volume_without_escalation_is_kept(heard):
    assert heard(play_volume=5, escalate_volume=False) == [0.05] * 60


@pytest.mark.parametrize("minutes", [0, -1, "long"])
def test_a_timeout_that_is_no_length_counts_as_one_minute(heard, minutes):
    assert len(heard(timeout_min=minutes)) == 60


@pytest.mark.parametrize("volume", [None, "loud"])
def test_a_volume_that_is_not_a_number_without_escalation(heard, volume):
    assert set(heard(play_volume=volume, escalate_volume=False)) == {0.9}
