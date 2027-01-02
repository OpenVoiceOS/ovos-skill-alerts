"""A new or a moved alert never starts at the past start of a clock range.

"From 9 in the morning to 3 in the afternoon", said at 13:04, is a range that
runs. A question asks about that range. An alert takes that of tomorrow. The real
handlers and the real alert manager run on Tuesday 27 June 2017.
"""
import datetime as dt
from unittest.mock import Mock, patch

import pytest
import time_machine
from ovos_bus_client.message import Message
from ovos_config.locale import get_default_tz
from ovos_utils.fakebus import FakeBus

from ovos_skill_alerts import AlertSkill
from ovos_skill_alerts.util import AlertType
from ovos_skill_alerts.util.alert import Alert
from ovos_skill_alerts.util.parse_utils import (parse_timeframe_from_message,
                                                validate_dt_or_delta)

TZ = get_default_tz()


def _june(day, hour, minute=0):
    return dt.datetime(2017, 6, day, hour, minute, tzinfo=TZ)


class Run:
    def __init__(self, home):
        bus = FakeBus()
        # the skill asks for a GUI at its start, and waits 3 seconds for an answer
        bus.on("gui.status.request", lambda message: bus.emit(
            message.response({"connected": False})))
        self.skill = AlertSkill(bus=bus, skill_id="ovos-skill-alerts",
                                alerts_path=str(home / "alerts"))
        self.manager = self.skill.alert_manager

    def say(self, intent, utterance, lang, answer=None):
        """The dialogs with which the handler of the intent asks for an answer."""
        message = Message("", {"lang": lang}, {"lang": lang})

        def reply(dialog, *args, validator, **kwargs):
            if answer and dialog.endswith("_ask_time"):
                with patch("ovos_skill_alerts.util.parse_utils.dig_for_message",
                           return_value=message):
                    return validator(answer)

        ask = Mock(side_effect=reply)
        with patch.multiple(self.skill, speak_dialog=Mock(), _display_alert=Mock(),
                            get_response=ask,
                            ask_yesno=Mock(return_value="yes")):
            getattr(self.skill, f"handle_{intent}")(Message(
                f"{intent}.intent", {"utterance": utterance, "lang": lang}, {"lang": lang}))
        return [call[0][0] for call in ask.call_args_list]

    def starts(self):
        return [alert.expiration for alert in self.manager.pending_alerts.values()]


@pytest.fixture(scope="module")
def skill_run(tmp_path_factory):
    with time_machine.travel(_june(27, 13, 4), tick=False):
        run = Run(tmp_path_factory.mktemp("skill"))
        yield run
        run.skill.shutdown()
        run.skill.default_shutdown()


@pytest.fixture
def run(skill_run):
    yield skill_run
    for ident in list(skill_run.manager.pending_alerts):
        skill_run.manager.rm_alert(ident)


@pytest.mark.parametrize("intent, lang, utterance", [
    ("create_event", "en-US", "add a meeting from 9 in the morning to 3 in the afternoon"),
    ("create_reminder", "en-US", "set a reminder from 9 am to 3 pm"),
    ("create_alarm", "en-US", "set an alarm from 9 in the morning to 3 in the afternoon"),
    ("create_event", "de-DE", "plane ein Treffen von 9 Uhr morgens bis 3 Uhr nachmittags"),
    ("create_event", "de-DE", "plane ein Treffen von 9 bis 3 Uhr nachmittags"),
    ("create_reminder", "de-DE", "erstelle eine Erinnerung von 9 bis 3 Uhr nachmittags"),
    ("create_event", "es-ES", "añade una cita de 9 de la mañana a 3 de la tarde"),
    ("create_event", "es-ES", "añade una cita de 9 a 3 de la tarde"),
    ("create_event", "fr-FR", "ajoute un rendez-vous de 9h du matin à 3h de l'après-midi"),
    ("create_event", "pt-PT", "adiciona um compromisso das 9 da manhã às 3 da tarde"),
    ("create_event", "nl-NL", "plan een afspraak van 9:00 tot 15:00"),
    ("create_event", "da-DK", "tilføj en aftale fra 9 om morgenen til 3 om eftermiddagen"),
])
def test_an_entry_from_a_range_that_runs_starts_tomorrow(run, intent, lang, utterance):
    run.say(intent, utterance, lang)
    assert run.starts() == [_june(28, 9)]


@pytest.mark.parametrize("lang, utterance", [
    ("en-US", "add a meeting from 8 to 10 in the evening"),
    ("de-DE", "plane ein Treffen von 8 bis 10 Uhr abends"),
    ("es-ES", "añade una cita de 8 a 10 de la noche"),
    ("fr-FR", "ajoute un rendez-vous de 8h à 10h du soir"),
    ("pt-PT", "adiciona um compromisso das 8 às 10 da noite"),
    ("nl-NL", "plan een afspraak van 20:00 tot 22:00"),
    ("da-DK", "tilføj en aftale fra 8 til 10 om aftenen"),
])
def test_an_evening_range_that_runs_starts_tomorrow(run, lang, utterance):
    with time_machine.travel(_june(27, 20, 30), tick=False):
        run.say("create_event", utterance, lang)
        assert run.starts() == [_june(28, 20)]


@pytest.mark.parametrize("lang, utterance, start", [
    ("en-US", "add a meeting from 3 to 5 in the afternoon", _june(27, 15)),
    ("en-US", "add a meeting from 9 am to 11 am", _june(28, 9)),
    ("en-US", "add a meeting from 9 to 11 in the morning", _june(28, 9)),
    ("de-DE", "plane ein Treffen von 3 bis 5 Uhr nachmittags", _june(27, 15)),
    ("en-US", "add a meeting tomorrow from 9 in the morning to 3 in the afternoon", _june(28, 9)),
])
def test_a_range_that_does_not_run_keeps_its_start(run, lang, utterance, start):
    run.say("create_event", utterance, lang)
    assert run.starts() == [start]


@pytest.mark.parametrize("lang, utterance", [
    ("en-US", "add a meeting today from 9 in the morning to 3 in the afternoon"),
    ("de-DE", "plane heute ein Treffen von 9 bis 3 Uhr nachmittags"),
    ("es-ES", "añade una cita hoy de 9 a 3 de la tarde"),
    ("en-US", "add a meeting on tuesday from 9 in the morning to 3 in the afternoon"),
    ("en-US", "add a meeting this afternoon from 1 to 5"),
    ("it-IT", "aggiungi un appuntamento questo pomeriggio dalle 13 alle 17"),
    ("ru-RU", "добавь встречу этим днём с 13 до 17"),
    ("de-DE", "plane diesen Nachmittag ein Treffen von 13 bis 17 Uhr"),
    ("fr-FR", "ajoute un rendez-vous cet après-midi de 13h à 17h"),
    ("pt-PT", "adiciona um compromisso esta tarde das 13h às 17h"),
])
def test_a_range_that_the_user_puts_on_today_does_not_move_to_tomorrow(run, lang, utterance):
    assert run.say("create_event", utterance, lang) == ["reminder_ask_time"]
    assert run.starts() == [None]


@pytest.mark.parametrize("now, utterance, start", [
    (_june(27, 23, 4), "add a meeting from 10 in the evening to 6 in the morning", _june(28, 22)),
    (_june(28, 1, 4), "add a meeting from 10 in the evening to 6 in the morning", _june(28, 22)),
    (_june(27, 23, 4), "add a meeting from 8 to 12 in the evening", _june(28, 20)),
])
def test_a_range_past_midnight(run, now, utterance, start):
    with time_machine.travel(now, tick=False):
        run.say("create_event", utterance, "en-US")
        assert run.starts() == [start]


@pytest.mark.parametrize("utterance, start", [
    ("set a reminder every day from 8 to 10 in the evening", _june(28, 20)),
    ("set a reminder every tuesday from 8 to 10 in the evening",
     dt.datetime(2017, 7, 4, 20, tzinfo=TZ)),
])
def test_a_repeating_entry_waits_for_its_next_day(run, utterance, start):
    with time_machine.travel(_june(27, 20, 30), tick=False):
        run.say("create_reminder", utterance, "en-US")
        assert run.starts() == [start]


@pytest.mark.parametrize("lang, utterance", [
    ("en-US", "move my gym appointment to from 9 in the morning to 3 in the afternoon"),
    ("de-DE", "verschiebe meinen gym Termin auf von 9 bis 3 Uhr nachmittags"),
])
def test_an_alert_of_today_moves_to_the_next_range(run, lang, utterance):
    run.manager.add_alert(Alert.create(expiration=_june(27, 18), alert_name="gym",
                                       alert_type=AlertType.EVENT))
    run.say("reschedule_alert", utterance, lang)
    assert run.starts() == [_june(28, 9)]


@pytest.mark.parametrize("lang, utterance, hour", [
    ("en-US", "move my gym appointment to from 9 in the morning to 3 in the afternoon", 9),
    ("en-US", "move my gym appointment to from 10 in the evening to 6 in the morning", 22),
    ("en-US", "move my gym appointment to from 11 pm to 1 am", 23),
    ("en-US", "move my gym appointment to from 9 am to 3 pm utc", 9),
    ("de-DE", "verschiebe meinen gym Termin auf von 22 bis 6 Uhr", 22),
])
def test_a_moved_alert_keeps_its_own_day(run, lang, utterance, hour):
    run.manager.add_alert(Alert.create(expiration=_june(30, 18), alert_name="gym",
                                       alert_type=AlertType.EVENT))
    run.say("reschedule_alert", utterance, lang)
    assert run.starts() == [_june(30, hour)]


@pytest.mark.parametrize("intent, lang, utterance, start", [
    ("create_alarm", "en-US", "set an alarm at 5 pm utc", _june(27, 17)),
    ("create_alarm", "en-US", "set an alarm for 3 pm est", _june(27, 15)),
    ("create_reminder", "en-US", "set a reminder tomorrow at 9 am pst to call", _june(28, 9)),
    ("create_alarm", "de-DE", "stelle einen Wecker um 17 Uhr MEZ", _june(27, 17)),
    ("create_alarm", "pt-PT", "põe um alarme às 17h UTC", _june(27, 17)),
    ("create_alarm", "fr-FR", "mets une alarme à 17h UTC", _june(27, 17)),
    ("create_alarm", "es-ES", "pon una alarma a las 17:00 UTC", _june(27, 17)),
    ("create_event", "en-US", "add a meeting from 3 pm to 5 pm utc", _june(27, 15)),
    ("create_event", "en-US", "add a meeting from 9 am to 3 pm est", _june(28, 9)),
    ("create_event", "de-DE", "plane ein Treffen von 9 bis 15 Uhr MEZ", _june(28, 9)),
])
def test_a_time_with_a_zone(run, intent, lang, utterance, start):
    run.say(intent, utterance, lang)
    assert run.starts() == [start]


def test_a_move_to_a_time_with_a_zone(run):
    run.manager.add_alert(Alert.create(expiration=_june(27, 18), alert_name="gym",
                                       alert_type=AlertType.EVENT))
    run.say("reschedule_alert", "move my gym appointment to 5 pm utc", "en-US")
    assert run.starts() == [_june(27, 17)]


@pytest.mark.parametrize("utterance, answer, start", [
    ("set a reminder every tuesday to call mom", "from 8 to 10 in the evening",
     dt.datetime(2017, 7, 4, 20, tzinfo=TZ)),
    ("set a reminder every friday to call mom", "from 8 to 10 in the evening", _june(30, 20)),
    ("set a reminder every day to call mom", "from 8 to 10 in the evening", _june(28, 20)),
    ("set a reminder to call mom", "from 8 to 10 in the evening", _june(28, 20)),
    ("set a reminder to call mom", "at 9 pm est", _june(27, 21)),
])
def test_a_reminder_that_gets_its_time_by_an_answer(run, utterance, answer, start):
    with time_machine.travel(_june(27, 20, 30), tick=False):
        assert run.say("create_reminder", utterance, "en-US", answer) == ["reminder_ask_time"]
        assert run.starts() == [start]


@pytest.mark.parametrize("answer, lang", [
    ("from 9 in the morning to 3 in the afternoon", "en-US"),
    ("von 9 bis 3 Uhr nachmittags", "de-DE"),
])
def test_an_answer_to_what_time_is_the_next_range(run, answer, lang):
    with patch("ovos_skill_alerts.util.parse_utils.dig_for_message",
               return_value=Message("", {"lang": lang}, {"lang": lang})):
        assert validate_dt_or_delta(answer) == _june(28, 9)


@pytest.mark.parametrize("utterance", [
    "add a meeting from noon to 5 pm",
    "add a meeting from 12 noon to 3 in the afternoon",
    "add a meeting from noon to midnight",
])
def test_a_range_from_noon(run, utterance):
    run.say("create_event", utterance, "en-US")
    assert run.starts() == [_june(28, 12)]


def test_a_part_of_the_day_that_runs_stays_today(run):
    with time_machine.travel(_june(27, 14, 4), tick=False):
        run.say("create_reminder", "remind me this afternoon to call mom", "en-US")
        assert [start.date() for start in run.starts()] == [dt.date(2017, 6, 27)]


@pytest.mark.parametrize("lang, utterance", [
    ("en-US", "what events do I have from 8 to 5 in the afternoon"),
    ("de-DE", "welche Termine habe ich von 8 bis 5 Uhr nachmittags"),
])
def test_a_question_keeps_the_range_that_runs(run, lang, utterance):
    begin, _ = parse_timeframe_from_message(
        Message("list_alerts.intent", {"utterance": utterance, "lang": lang}, {"lang": lang}))
    assert begin == _june(27, 8)
