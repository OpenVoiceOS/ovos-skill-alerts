"""An event that moves keeps its length, and rings once.

Each event is made by voice, moved by voice and listed by voice, through the real
handlers, storage and scheduler. The clock stands at Wednesday 4 March 2026, 22:00.
"""
import datetime as dt
from unittest.mock import Mock, patch

import pytest
from ovos_bus_client.message import Message
from test_move_to_a_past_time import DAILY, _march, run  # noqa: F401

from ovos_skill_alerts.util import AlertType


def _say(run, handler, utterance, lang="en-US"):
    """The names of the dialogs that the skill speaks."""
    speak = Mock()
    with patch.multiple(run.skill, speak_dialog=speak, _display_alert=Mock(),
                        _display_alerts=Mock(), _update_homescreen=Mock(),
                        ask_for_prenotification=Mock()):
        getattr(run.skill, handler)(Message("", {"utterance": utterance, "lang": lang},
                                            {"lang": lang}))
    return [call[0][0] for call in speak.call_args_list]


def _stored(run):
    alert, = run.manager.pending_alerts.values()
    return alert.expiration, alert.until


CREATE = {
    "en-US": "add an event called gym on friday at 9 am for one hour",
    "de-DE": "erstelle einen Termin am Freitag um 9:00 Uhr für eine Stunde",
    "es-ES": "añade un evento el viernes a las 9:00 de la mañana durante una hora",
    "fr-FR": "ajoute un événement vendredi à 9:00 du matin pendant une heure",
    "nl-NL": "maak een afspraak vrijdag om 9:00 in de ochtend gedurende 1 uur",
    "pt-PT": "adiciona um evento na sexta-feira às 9:00 da manhã durante uma hora",
}


@pytest.mark.parametrize("lang", CREATE)
@pytest.mark.parametrize("words, start, end", [
    ("to tomorrow at 9 am", _march(5, 9), _march(5, 10)),
    ("to saturday at 9 am", _march(7, 9), _march(7, 10)),
    ("to 6 pm", _march(6, 18), _march(6, 19)),
    ("by one hour", _march(6, 10), _march(6, 11)),
    ("two hours earlier", _march(6, 7), _march(6, 8)),
])
def test_the_end_moves_with_the_start(run, lang, words, start, end):
    _say(run, "handle_create_event", CREATE[lang], lang)
    assert _stored(run) == (_march(6, 9), _march(6, 10))
    _say(run, "handle_reschedule_alert", f"move my event {words}")
    assert _stored(run) == (start, end)
    for day, name in ((5, "thursday"), (6, "friday"), (7, "saturday")):
        listed = _say(run, "handle_event_timeframe_check", f"are there any events on {name}")
        assert ("list_alert_timeframe_intro" in listed) == (day == start.day)
    assert [run.rings_by(start + dt.timedelta(days=day, seconds=1)) for day in range(3)] == [1] * 3


def test_an_event_that_moves_over_midnight(run):
    run.add(_march(6, 23), AlertType.EVENT, until=_march(7, 1))
    _say(run, "handle_reschedule_alert", "move my event to saturday at 11 pm")
    assert _stored(run) == (_march(7, 23), _march(8, 1))


def test_a_length_is_the_same_over_a_clock_change(run):
    """Chicago: 02:00 is 03:00 on Sunday 8 March. The zone of the alert is that of the test."""
    run.add(_march(6, 1), AlertType.EVENT, until=_march(6, 4))
    _say(run, "handle_reschedule_alert", "move my event to sunday at 1 am")
    start, end = _stored(run)
    assert end.timestamp() - start.timestamp() == 3 * 3600


def test_an_event_of_some_days_keeps_its_days(run):
    run.add(_march(6, 9), AlertType.EVENT, until=_march(8, 10))
    _say(run, "handle_reschedule_alert", "move my event to saturday at 9 am")
    assert _stored(run) == (_march(7, 9), _march(9, 10))


def test_the_end_of_the_day_is_no_end_of_a_clock_time(run):
    ident = run.add(_march(6, 0), AlertType.EVENT)
    run.manager._pending_alerts[ident].is_all_day = True
    _say(run, "handle_reschedule_alert", "move my event to saturday at 9 am")
    assert _stored(run) == (_march(7, 9), None)


@pytest.mark.parametrize("words, start, end", [
    ("to 9 am", _march(5, 9), _march(6, 12)),
    ("to saturday at 9 am", _march(7, 9), _march(7, 9)),
])
@pytest.mark.parametrize("repeat", [DAILY, {}])
def test_the_end_of_a_series_stays_and_is_not_before_its_ring(run, words, start, end, repeat):
    """An alarm with an end and no other repeat rings each day until then."""
    run.add(_march(5, 7), until=_march(6, 12), **repeat)
    run.ask(f"move my alarm {words}")
    assert _stored(run) == (start, end)
