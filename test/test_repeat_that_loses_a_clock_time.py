"""A repeat with two clock times that sets one alert, and the skill does not say so.

Each test is a known failure with an open issue. The requests are made on Tuesday 3 March
2026 at 13:04, and the answers on the 4th at 8:00.
"""
from unittest.mock import ANY, Mock, patch

import pytest
from ovos_bus_client.message import Message
from test_first_ring_of_a_repeat import AFTER, _at, _rings, module_run, run  # noqa: F401
from test_move_to_a_past_time import _march

from ovos_skill_alerts.util import EVERYDAY, WEEKDAYS, WEEKENDS, Weekdays

ISSUES = "OpenVoiceOS/ovos-skill-alerts#"
MON, TUE = {Weekdays.MON}, {Weekdays.TUE}


def _say(run, handler, utterance, lang, now=AFTER, answer=None):
    """What the skill asks."""
    run.clock.move_to(now)
    ask = Mock(side_effect=lambda *_, validator, **__: validator(answer) if answer else None)
    with patch.multiple(run.skill, speak_dialog=Mock(), _display_alert=Mock(),
                        _update_homescreen=Mock(), get_response=ask):
        getattr(run.skill, f"handle_{handler}")(Message(
            f"{handler}.intent", {"utterance": utterance, "lang": lang}, {"lang": lang}))
    return [call.args[0] for call in ask.call_args_list]


@pytest.mark.xfail(strict=True, raises=AssertionError, reason=ISSUES + "694")
@pytest.mark.parametrize("utterance", [
    "set an alarm every day at 8 or at 9",
    "set an alarm every day at 8 or 9",
    "set an alarm every day at 7, 12 and 20",
    "set an alarm every day at 8 am and again at 8 pm",
])
def test_clock_times_that_no_and_joins(run, utterance):
    assert _say(run, "create_alarm", utterance, "en-US") == ["alarm_ask_time"]


@pytest.mark.xfail(strict=True, raises=AssertionError, reason=ISSUES + "700")
def test_twice_a_day(run):
    assert _say(run, "create_alarm", "set an alarm twice a day at 8 and 20",
                "en-US") == ["alarm_ask_time"]


@pytest.mark.xfail(strict=True, raises=AssertionError, reason=ISSUES + "695")
@pytest.mark.parametrize("lang, utterance", [
    ("en-US", "set an alarm at 7:00 and at 7:30 every tuesday"),
    ("en-US", "set an alarm every day at 7:00 and at 7:30 for the friday report"),
    ("en-US", "set an alarm every day at 7:15 am, and 8:30 am"),
    ("en-US", "set an alarm every day at 7:00, 7:15 and 7:30"),
    ("de-DE", "stelle einen wecker jeden dienstag um 7:15 uhr und um 20:30 uhr"),
    ("de-DE", "stelle einen wecker am wochenende um 9:00 und um 9:30 uhr"),
    ("es-ES", "pon una alarma los fines de semana a las 9:00 y a las 9:30"),
    ("nl-NL", "zet een wekker elke dinsdag om 7:15 uur en om 20:30 uur"),
    ("pl-PL", "ustaw alarm w każdy wtorek o 7:15 i o 20:30"),
])
def test_clock_times_with_different_minutes(run, lang, utterance):
    assert _say(run, "create_alarm", utterance, lang) == ["alarm_ask_time"]


@pytest.mark.xfail(strict=True, raises=AssertionError, reason=ISSUES + "659")
def test_italian_two_hours_are_no_hour_and_minutes(run):
    """ "Alle 8 e alle 20" is no 8:20."""
    assert _say(run, "create_alarm", "metti una sveglia ogni martedì alle 8 e alle 20",
                "it-IT") == ["alarm_ask_time"]


@pytest.mark.xfail(strict=True, raises=AssertionError, reason=ISSUES + "642")
def test_a_change_to_two_clock_times(run):
    run.add(_march(5, 7))
    assert _say(run, "change_repeat", "change my alarm to repeat on tuesdays at 8 am and 8 pm",
                "en-US") == ["alarm_ask_time"]


@pytest.mark.xfail(strict=True, raises=AssertionError, reason=ISSUES + "696")
@pytest.mark.parametrize("lang, utterance, alerts", [
    ("en-US", "set an alarm every morning at 8 and every evening at 8",
     [(EVERYDAY, _march(4, 8)), (EVERYDAY, _march(3, 20))]),
    ("en-US", "set an alarm every monday at 8 and every tuesday at 9",
     [(MON, _march(9, 8)), (TUE, _march(10, 9))]),
    ("en-US", "set an alarm on mondays at 8 am and on tuesdays at 9 am",
     [(MON, _march(9, 8)), (TUE, _march(10, 9))]),
    ("en-US", "set an alarm on weekdays at 7 am and on weekends at 9 am",
     [(WEEKDAYS, _march(4, 7)), (WEEKENDS, _march(7, 9))]),
    ("en-US", "set an alarm every day at 8 am and on friday at 9 am",
     [(EVERYDAY, _march(4, 8)), (None, _march(6, 9))]),
    ("en-US", "set an alarm every day at 7:15 am and at 8:30 tonight",
     [(EVERYDAY, _march(4, 7, 15)), (None, _march(3, 20, 30))]),
    ("es-ES", "pon una alarma los lunes a las 8 y los martes a las 9",
     [(MON, _march(9, 8)), (TUE, _march(10, 9))]),
    ("fr-FR", "mets une alarme tous les jours à 8h et le dimanche à 10h",
     # "le dimanche" is one Sunday or each Sunday
     [(EVERYDAY, _march(4, 8)), (ANY, _march(8, 10))]),
])
def test_two_repeats(run, lang, utterance, alerts):
    _say(run, "create_alarm", utterance, lang)
    stored = [(alert.repeat_days, alert.expiration)
              for alert in run.manager.pending_alerts.values()]
    assert sorted(stored, key=lambda row: row[1]) == sorted(alerts, key=lambda row: row[1])


def _rings_after(run, utterance, lang, answer):
    """The next rings of each alarm that a request and its answer set."""
    _say(run, "create_alarm", utterance, lang, _march(4, 8), answer)
    return [_rings(alert) for alert in run.manager.pending_alerts.values()]


@pytest.mark.xfail(strict=True, raises=AssertionError, reason=ISSUES + "697")
def test_a_quarter_past_eight_as_the_answer(run):
    assert _rings_after(run, "set an alarm every tuesday at 8 am and at 8 pm", "en-US",
                        "a quarter past eight") == [_at(8, 10, 17, 24, minute=15)]


@pytest.mark.xfail(strict=True, raises=AssertionError, reason=ISSUES + "698")
@pytest.mark.parametrize("lang, utterances, answer, hour", [
    ("es-ES", ("pon una alarma los martes a las 8 y a las 20", "pon una alarma todos los martes"),
     "20 horas", 20),
    ("pt-PT", ("cria um alarme às terças às 8h e às 20h", "cria um alarme todas as terças"),
     "20 horas", 20),
    ("gl-ES", ("pon unha alarma cada martes ás 8 e ás 20", "pon unha alarma cada martes"),
     "20 horas", 20),
    ("it-IT", ("metti una sveglia tutti i martedì alle 8:00 e alle 20:00",
               "metti una sveglia tutti i martedì"), "otto ore", 8),
    ("ca-ES", ("posa una alarma cada dimarts a les 8 i a les 20", "posa una alarma cada dimarts"),
     "vuit hores", 8),
])
@pytest.mark.parametrize("which", [0, 1])
def test_a_bare_hour_as_the_answer(run, lang, utterances, answer, hour, which):
    assert _rings_after(run, utterances[which], lang, answer) == [_at(hour, 10, 17, 24)]
