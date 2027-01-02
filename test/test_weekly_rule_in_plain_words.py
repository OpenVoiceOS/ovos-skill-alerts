"""A request that names its days in the plural repeats, and one with a single day does not.

The dates come from the calendar of March 2026: the 3rd is a Tuesday. The requests
are made on it at 8:00 (BEFORE) and at 13:04 (AFTER).
"""
import datetime as dt
from unittest.mock import Mock, patch

import pytest
import time_machine
from ovos_bus_client.message import Message
from test_first_ring_of_a_repeat import (  # noqa: F401
    AFTER, BEFORE, _at, _create, _rings, module_run, run)
from test_move_to_a_past_time import Run, _march

from ovos_skill_alerts.util import Weekdays

TUESDAYS = [
    ("en-US", "set an alarm at 9 am on tuesdays"),
    ("en-US", "set an alarm on tuesdays at 9 am"),
    ("en-US", "set an alarm each tuesday at 9 am"),
    ("de-DE", "stelle einen Alarm dienstags um 9:00 Uhr"),
    ("es-ES", "pon una alarma los martes a las 9:00 de la mañana"),
    ("es-ES", "pon una alarma todos los martes a las 9:00 de la mañana"),
    ("fr-FR", "mets une alarme chaque mardi à 9:00 du matin"),
    ("fr-FR", "mets une alarme tous les mardis à 9:00 du matin"),
    ("fr-FR", "mets une alarme les mardis à 9:00 du matin"),
    ("it-IT", "imposta una sveglia tutti i martedì alle 9 di mattina"),
    ("nl-NL", "zet een wekker iedere dinsdag om 9:00 in de ochtend"),
    ("pt-PT", "cria um alarme cada terça-feira às 9:00 da manhã"),
    ("pt-PT", "cria um alarme todas as terças-feiras às 9 da manhã"),
    ("pt-PT", "cria um alarme todas as terças às 9 da manhã"),
    ("pt-PT", "cria um alarme às terças às 9 da manhã"),
    ("sv-SE", "ställ ett alarm varje tisdag klockan 9:00 på morgonen"),
]


@pytest.fixture
def own_run(tmp_path):
    with time_machine.travel(BEFORE, tick=False) as clock:
        run = Run(tmp_path, clock)
        yield run
        run.skill.shutdown()
        run.skill.default_shutdown()
        run.service.shutdown()


CHRONOLOGIA = "https://github.com/TigreGotico/chronologia/issues/2646"


@pytest.mark.parametrize("now, days", [(BEFORE, (3, 10, 17)), (AFTER, (10, 17, 24))])
@pytest.mark.parametrize("lang, utterance", TUESDAYS)
def test_one_day(run, lang, utterance, now, days):
    alert = _create(run, now, utterance, lang)
    assert set(alert.repeat_days) == {Weekdays.TUE}
    assert _rings(alert) == _at(9, *days)


@pytest.mark.parametrize("lang, utterance", TUESDAYS)
def test_the_scheduler_rings_each_week(own_run, lang, utterance):
    run = own_run
    _create(run, AFTER, utterance, lang)
    run.schedules(1)
    assert run.rings_by(_march(10, 8, 59)) == 0
    for count, day in enumerate((10, 17, 24), 1):
        assert run.rings_by(_march(day, 9, 0, 1)) == count
        assert run.rings_by(_march(day + 6, 9, 0, 1)) == count


@pytest.mark.parametrize("lang, utterance", [
    ("en-US", "set an alarm on mondays and thursdays at 9 am"),
    ("de-DE", "stelle einen Alarm montags und donnerstags um 9:00 Uhr"),
    ("es-ES", "pon una alarma los lunes y jueves a las 9:00 de la mañana"),
    ("es-ES", "pon una alarma todos los lunes y jueves a las 9:00 de la mañana"),
    ("fr-FR", "mets une alarme tous les lundis et jeudis à 9:00 du matin"),
    ("it-IT", "imposta una sveglia tutti i lunedì e giovedì alle 9 di mattina"),
    ("pt-PT", "cria um alarme às segundas e quintas às 9 da manhã"),
])
def test_two_days(run, lang, utterance):
    assert _rings(_create(run, AFTER, utterance, lang)) == _at(9, 5, 9, 12)


@pytest.mark.parametrize("lang, utterance", [
    ("en-US", "set an alarm each saturday and sunday at 9 am"),
    ("de-DE", "stelle einen Alarm samstags und sonntags um 9:00 Uhr"),
    ("es-ES", "pon una alarma los sábados y domingos a las 9:00 de la mañana"),
    ("fr-FR", "mets une alarme chaque samedi et dimanche à 9:00 du matin"),
    ("nl-NL", "zet een wekker iedere zaterdag en zondag om 9:00 in de ochtend"),
    ("pt-PT", "cria um alarme cada sábado e domingo às 9 da manhã"),
])
def test_the_first_of_two_days_is_not_lost(run, lang, utterance):
    assert _rings(_create(run, AFTER, utterance, lang)) == _at(9, 7, 8, 14)


def test_an_open_half_of_the_day_is_read_on_the_repeat_day(run):
    alert = _create(run, AFTER, "me lembre de pagar o aluguel toda terça às dez e meia",
                    "pt-BR", "reminder")
    assert _rings(alert) == _at(10, 10, 17, 24, minute=30)


@pytest.mark.parametrize("lang, utterance, name", [
    ("en-US", "remind me on sundays at 6 pm to call mum", "remind call mum"),
    ("en-US", "remind me to call mum on sundays at 6 pm", "remind call mum"),
    ("de-DE", "erinnere mich sonntags um 18:00 Uhr Mama anzurufen", "erinnere uhr mama anzurufen"),
    ("es-ES", "recuérdame llamar a mamá los domingos a las 18:00", "recuérdame llamar mamá"),
    ("fr-FR", "rappelle-moi tous les dimanches à 18:00 d'appeler maman", "rappelle-moi"),
    ("it-IT", "ricordami tutti i lunedì alle 18:00 di chiamare mamma", "ricordami chiamare mamma"),
    ("pt-PT", "lembra-me aos domingos às 18:00 de ligar à mãe", "lembra ligar à mãe"),
])
def test_a_reminder_keeps_its_text(run, lang, utterance, name):
    alert = _create(run, AFTER, utterance, lang, "reminder")
    assert _rings(alert) == _at(18, *((9, 16, 23) if lang == "it-IT" else (8, 15, 22)))
    assert alert.alert_name == name


def test_a_rule_with_an_end(run):
    alert = _create(run, AFTER, "set an alarm every tuesday at 9 am until june")
    assert set(alert.repeat_days) == {Weekdays.TUE}
    assert _rings(alert, 2) == _at(9, 10, 17)


@pytest.mark.xfail(strict=True, reason="a repeat drops the end that the words give (#627)")
def test_the_end_of_a_rule_is_kept(run):
    alert = _create(run, AFTER, "set an alarm every tuesday at 9 am until march 20")
    assert alert.until.date() == dt.date(2026, 3, 20)


@pytest.mark.parametrize("lang, utterance", [
    ("en-US", "set an alarm on tuesdays at 9 am until june"),
    ("en-US", "set an alarm on tuesdays at 9 am until march 20"),
    ("en-US", "set an alarm on mondays until june at 8"),
    ("en-US", "set an alarm on tuesdays in june at 9 am"),
    ("es-ES", "pon una alarma todos los lunes hasta junio a las 8"),
    ("fr-FR", "mets une alarme tous les lundis jusqu'en juin à 8h"),
    ("pt-PT", "cria um alarme todas as segundas até junho às 8"),
])
def test_a_plural_gives_no_repeat_that_loses_its_end(run, lang, utterance):
    assert not _create(run, AFTER, utterance, lang).has_repeat


FOUR_TIMES = [_march(3, 0, 30), BEFORE, AFTER, _march(3, 22, 30)]


# the 10th is a Tuesday and the 11th a Wednesday
@pytest.mark.parametrize("now", FOUR_TIMES)
@pytest.mark.parametrize("lang, utterance", [
    ("en-US", "set an alarm every tuesday except march 10 at 9 am"),
    ("en-US", "set an alarm on tuesdays except march 10 at 9 am"),
    ("en-US", "set an alarm every tuesday but not on march 10 at 9 am"),
    ("en-US", "set an alarm every monday and wednesday except march 11 at 7 am"),
    ("en-US", "set an alarm every weekday except friday at 7"),
    ("de-DE", "stelle einen wecker jeden dienstag außer am 10. märz um 9"),
    ("de-DE", "stelle einen wecker dienstags außer am 10. märz um 9"),
    ("es-ES", "pon una alarma todos los martes excepto el 10 de marzo a las 9"),
    ("es-ES", "pon una alarma los martes salvo el 10 de marzo a las 9"),
    ("fr-FR", "mets une alarme tous les mardis sauf le 10 mars à 9h"),
    ("it-IT", "imposta una sveglia ogni martedì tranne il 10 marzo alle 9"),
    ("pt-PT", "cria um alarme todas as terças exceto 10 de março às 9"),
    ("en-US", "set an alarm on tuesdays except holidays at 9 am"),
    ("en-US", "set an alarm on tuesdays but not on holidays at 9 am"),
    ("en-US", "set an alarm every monday and wednesday except holidays at 7"),
    ("pt-PT", "cria um alarme todas as terças exceto feriados às 9"),
    ("pt-PT", "cria um alarme às terças exceto feriados às 9"),
    # two clock times
    ("es-ES", "recuérdame los martes a las 8 y a las 20 tomar la pastilla"),
    ("es-ES", "pon una alarma los martes a las 8 de la mañana y a las 8 de la tarde"),
    ("fr-FR", "mets une alarme chaque mardi à 7h et à 21h"),
    ("fr-FR", "mets une alarme chaque mardi et jeudi à 7h et à 21h"),
    ("it-IT", "metti una sveglia tutti i martedì alle 8:00 e alle 20:00"),
    ("nl-NL", "herinner me iedere dinsdag om 8 uur en om 20 uur aan de pil"),
    ("nl-NL", "zet een wekker iedere dinsdag om 8:00 en 20:00"),
])
def test_a_rule_that_the_alert_cannot_keep_asks_for_the_time(run, lang, utterance, now):
    run.clock.move_to(now)
    with patch.multiple(run.skill, speak_dialog=Mock(),
                        get_response=Mock(return_value=None)):
        run.skill.handle_create_alarm(Message(
            "create_alarm.intent", {"utterance": utterance, "lang": lang}, {"lang": lang}))
        assert run.skill.get_response.call_args.args[0] == "alarm_ask_time"
    assert not run.manager.pending_alerts


# on the 4th no tuesday is today, and a day that has begun hides no mistake
@pytest.mark.parametrize("now", [BEFORE, AFTER, _march(4, 8)])
@pytest.mark.parametrize("kind, lang, utterance", [
    ("alarm", "en-US", "set an alarm every tuesday at 8 and at 20"),
    ("alarm", "en-US", "set an alarm every tuesday at 8 am and 8 pm"),
    ("alarm", "en-US", "set an alarm every day at 8 am and at 8 pm"),
    ("alarm", "en-US", "set an alarm every tuesday at 7:00 and at 7:30"),
    ("alarm", "es-ES", "pon una alarma los martes a las 8 y a las 20"),
    ("alarm", "fr-FR", "mets une alarme chaque jour à 7h et à 21h"),
    ("alarm", "de-DE", "stelle einen wecker jeden dienstag um 8 uhr und um 20 uhr"),
    ("alarm", "pt-PT", "cria um alarme todos os dias às 8h e às 20h"),
    ("alarm", "de-DE", "stelle einen wecker jeden tag um 7:15 uhr und um 20:30 uhr"),
    ("reminder", "en-US", "remind me every tuesday at 8 am and at 8 pm to take the pill"),
    ("reminder", "en-US", "remind me every two days at 8 am and at 8 pm to take the pill"),
    ("reminder", "en-US", "remind me every tuesday at 8 and at 20 until june to take the pill"),
    ("reminder", "es-ES", "recuérdame los martes a las 8 y a las 20 tomar la pastilla"),
    ("event", "en-US", "schedule a yoga class every tuesday at 8 am and at 8 pm"),
])
def test_a_rule_with_two_clocks_asks_for_the_time(run, kind, lang, utterance, now):
    """One alert rings at one time of the day, so it cannot keep the second clock."""
    run.clock.move_to(now)
    with patch.multiple(run.skill, speak_dialog=Mock(),
                        get_response=Mock(return_value=None)):
        getattr(run.skill, f"handle_create_{kind}")(Message(
            f"create_{kind}.intent", {"utterance": utterance, "lang": lang}, {"lang": lang}))
        asked = run.skill.get_response.call_args
    assert asked and asked.args[0] == ("alarm_ask_time" if kind == "alarm" else "reminder_ask_time")
    assert not [alert for alert in run.manager.pending_alerts.values() if alert.expiration]


@pytest.mark.parametrize("lang, utterance", [
    ("en-US", "remind me every day at 7:15 and at 20:30 about the tuesday meeting"),
    pytest.param("en-US", "remind me every day at 7:15 and at 20:30 starting tomorrow",
                 marks=pytest.mark.xfail(
                     strict=True, raises=AssertionError,
                     reason="https://github.com/OpenVoiceOS/ovos-skill-alerts/issues/695")),
    ("fr-FR", "rappelle-moi tous les jours à 7h15 et à 7h45 pour le rapport de vendredi"),
    ("it-IT", "ricordami ogni giorno alle 7:15 e alle 7:45 per il rapporto di venerdì"),
    ("pt-PT", "lembra-me todos os dias às 7:15 e às 7:45 para o relatório de sexta"),
])
def test_a_day_behind_two_clocks_hides_none_of_them(run, lang, utterance):
    run.clock.move_to(AFTER)
    with patch.multiple(run.skill, speak_dialog=Mock(), ask_for_prenotification=Mock(),
                        get_response=Mock(return_value=None)):
        run.skill.handle_create_reminder(Message(
            "create_reminder.intent", {"utterance": utterance, "lang": lang}, {"lang": lang}))
        asked = [call.args[0] for call in run.skill.get_response.call_args_list]
    assert "reminder_ask_time" in asked


@pytest.mark.xfail(strict=True, raises=AssertionError,
                   reason="https://github.com/OpenVoiceOS/ovos-skill-alerts/issues/680")
@pytest.mark.parametrize("kind, lang, utterance, hours", [
    ("alarm", "en-US", "set an alarm on friday at 8 am and at 8 pm", [8, 20]),
    ("alarm", "fr-FR", "mets une alarme vendredi à 7h et à 21h", [7, 21]),
    ("reminder", "en-US", "remind me on friday at 8 am and at 8 pm to take the pill", [8, 20]),
    ("reminder", "es-ES", "recuérdame el viernes a las 8 y a las 20 tomar la pastilla", [8, 20]),
])
def test_one_day_with_two_clocks(run, kind, lang, utterance, hours):
    """It makes an alert for each clock, or none when the answer to the question is empty."""
    run.clock.move_to(AFTER)
    with patch.multiple(run.skill, speak_dialog=Mock(),
                        get_response=Mock(return_value=None)):
        getattr(run.skill, f"handle_create_{kind}")(Message(
            f"create_{kind}.intent", {"utterance": utterance, "lang": lang}, {"lang": lang}))
    times = sorted(alert.expiration.replace(tzinfo=None)
                   for alert in run.manager.pending_alerts.values() if alert.expiration)
    assert times in ([], [dt.datetime(2026, 3, 6, hour) for hour in hours])


@pytest.mark.parametrize("lang, utterance, hour", [
    ("en-US", "remind me every day at 8 am about the 3 pm meeting", 8),
    ("en-US", "remind me every day at 8 am to eat and to call ben about the 3 pm meeting", 8),
    ("en-US", "remind me on tuesdays at 8 am to prepare for the meeting at 10 am", 8),
    ("en-US", "remind me at 6 pm every tuesday that the pool is open at 8 and at 20", 18),
    ("en-US", "remind me every day at 6 am about the trains at 7 am and 8 am", 6),
    ("en-US", "remind me every day at 6 am about the trains at 9:15 and 10:15", 6),
    ("en-US", "remind me every day at 8 am about the 3 pm and 4 pm meetings", 8),
    ("en-US", "remind me every day at 8 am to feed the cat at 9 am and at 6 pm", 8),
    ("en-US", "remind me every day at 8 am to feed the cat in the morning and in the evening", 8),
    ("en-US", "remind me every 2 days at 8 am about the trains at 9 am and 10 am", 8),
    ("en-US", "remind me every day at 8 am that the pool is open at 8 pm and 9 pm", 8),
    ("de-DE", "erinnere mich jeden tag um 7 uhr daran dass der laden um 8 uhr und um 9 uhr "
              "öffnet", 7),
    ("fr-FR", "rappelle-moi tous les jours à 7h que le bus part à 8h et à 9h", 7),
    ("pt-PT", "lembra-me todos os dias às 7h das reuniões das 15h e das 16h", 7),
    ("es-ES", "recuérdame todos los días a las 8 de la mañana las reuniones de las 15 y las 16", 8),
])
def test_a_clock_of_the_thing_is_no_second_clock(run, lang, utterance, hour):
    alert = _create(run, AFTER, utterance, lang, "reminder")
    assert (alert.expiration.hour, alert.expiration.minute) == (hour, 0)


@pytest.mark.parametrize("lang, utterance, answer, hour", [
    ("en-US", "set an alarm every tuesday at 8 am and at 8 pm", "at 8 am", 8),
    ("en-US", "set an alarm every tuesday at 8 am and at 8 pm", "8 in the evening", 20),
    ("en-US", "set an alarm every tuesday at 8 am and at 8 pm", "every tuesday at 8 am", 8),
    ("es-ES", "pon una alarma los martes a las 8 y a las 20", "a las 8 de la mañana", 8),
    ("es-ES", "pon una alarma los martes a las 8 y a las 20", "a las 20", 20),
    ("fr-FR", "mets une alarme chaque mardi à 7h et à 21h", "à 7h", 7),
    ("de-DE", "stelle einen wecker jeden dienstag um 8 uhr und um 20 uhr", "um 20 uhr", 20),
    ("en-US", "set an alarm on tuesdays at 8 am and 8 pm", "8 pm", 20),
    ("de-DE", "erinnere mich dienstags um 8 und um 20 uhr an die pille", "um 20 uhr", 20),
    ("fr-FR", "mets une alarme les mardis à 8h et à 20h", "à 8h", 8),
    ("pt-PT", "cria um alarme às terças às 8h e às 20h", "às 20h", 20),
])
def test_the_answer_gives_the_time_and_the_repeat_stays(run, lang, utterance, answer, hour):
    alert = _create(run, _march(4, 8), utterance, lang, answer=answer)
    assert set(alert.repeat_days) == {Weekdays.TUE}
    assert _rings(alert) == _at(hour, 10, 17, 24)


# the 9th is a Monday
@pytest.mark.parametrize("utterance, kind", [
    ("pon una alarma los lunes a las 8 y los martes a las 9", "alarm"),
    ("recuérdame los lunes a las 8 y los miércoles a las 10 ir a clase", "reminder"),
])
def test_a_second_repeat_is_no_second_clock(run, utterance, kind):
    alert = _create(run, AFTER, utterance, "es-ES", kind)
    assert (alert.expiration.day, alert.expiration.hour) == (9, 8)


# one request with two clock times and one with none, on the 4th at 8:00
@pytest.mark.parametrize("lang, utterances, answer, hour", [
    ("nl-NL", ("zet een wekker elke dinsdag om 8 uur en om 20 uur", "zet een wekker elke dinsdag"),
     "20 uur", 20),
    ("nl-NL", ("zet een wekker elke dinsdag om 8 uur en om 20 uur", "zet een wekker elke dinsdag"),
     "acht uur 's ochtends", 8),
    ("fr-FR", ("mets une alarme chaque mardi à 7h et à 21h", "mets une alarme chaque mardi"),
     "sept heures", 7),
    ("fr-FR", ("mets une alarme chaque mardi à 7h et à 21h", "mets une alarme chaque mardi"),
     "21 heures", 21),
    ("es-ES", ("pon una alarma los martes a las 8 y a las 20", "pon una alarma todos los martes"),
     "las 20 horas", 20),
    ("pt-PT", ("cria um alarme às terças às 8h e às 20h", "cria um alarme todas as terças"),
     "às 20 horas", 20),
    ("it-IT", ("metti una sveglia tutti i martedì alle 8:00 e alle 20:00",
               "metti una sveglia tutti i martedì"), "ore 20", 20),
    ("ca-ES", ("posa una alarma cada dimarts a les 8 i a les 20", "posa una alarma cada dimarts"),
     "les 20 hores", 20),
    ("gl-ES", ("pon unha alarma cada martes ás 8 e ás 20", "pon unha alarma cada martes"),
     "ás 20 horas", 20),
])
@pytest.mark.parametrize("which", [0, 1])
def test_an_hour_in_the_answer_is_no_length(run, lang, utterances, answer, hour, which):
    alert = _create(run, _march(4, 8), utterances[which], lang, answer=answer)
    assert _rings(alert) == _at(hour, 10, 17, 24)


@pytest.mark.parametrize("lang, utterance, answer, hour, minute", [
    ("en-US", "set an alarm", "in 20 minutes", 13, 24),
    ("nl-NL", "zet een wekker", "over 20 minuten", 13, 24),
    ("nl-NL", "zet een wekker", "over acht uur", 21, 4),
    ("fr-FR", "mets une alarme", "dans sept heures", 20, 4),
    ("es-ES", "pon una alarma", "en 8 horas", 21, 4),
])
def test_a_length_in_the_answer_counts_from_now(run, lang, utterance, answer, hour, minute):
    alert = _create(run, AFTER, utterance, lang, answer=answer)
    assert (alert.expiration.day, alert.expiration.hour, alert.expiration.minute) \
        == (3, hour, minute)


@pytest.mark.parametrize("lang, utterance, answer", [
    ("en-US", "set an alarm every tuesday at 8 am and at 8 pm", "at 8 am and at 8 pm"),
    ("en-US", "set an alarm every tuesday at 8 am and at 8 pm",
     "set an alarm every tuesday at 8 am and at 8 pm"),
    ("en-US", "set an alarm every tuesday at 8 am and at 8 pm", "every tuesday"),
    ("en-US", "set an alarm every tuesday at 8 am and at 8 pm", "the morning one"),
    ("en-US", "set an alarm every tuesday at 8 and at 20", "both"),
    ("en-US", "set an alarm every tuesday at 7:00 and at 7:30", "at 7:00 and at 7:30"),
    ("de-DE", "stelle einen wecker jeden dienstag um 8 uhr und um 20 uhr",
     "um 8 uhr und um 20 uhr"),
    ("es-ES", "pon una alarma los martes a las 8 y a las 20", "a las 8 y a las 20"),
])
def test_an_answer_without_one_clock_sets_nothing(run, lang, utterance, answer):
    run.clock.move_to(AFTER)
    with patch.multiple(run.skill, speak_dialog=Mock(),
                        get_response=lambda *_, validator, **__: validator(answer)):
        run.skill.handle_create_alarm(Message(
            "create_alarm.intent", {"utterance": utterance, "lang": lang}, {"lang": lang}))
        run.skill.speak_dialog.assert_called_once_with(
            "error_no_time", {"kind": "alarm"}, wait=True)
    assert not run.manager.pending_alerts


@pytest.mark.parametrize("now", FOUR_TIMES)
@pytest.mark.parametrize("lang, utterance", [
    ("en-US", "set an alarm on tuesdays apart from holidays at 9 am"),
    ("en-US", "set an alarm on tuesdays excluding holidays at 9 am"),
    ("de-DE", "stelle einen wecker dienstags außer feiertags um 9 uhr"),
    ("es-ES", "pon una alarma los martes excepto festivos a las 9"),
    ("es-ES", "pon una alarma los martes menos los festivos a las 9"),
    ("fr-FR", "mets une alarme tous les mardis sauf pendant les vacances à 9h"),
    ("it-IT", "metti una sveglia tutti i martedì eccetto i festivi alle 9"),
    ("nl-NL", "zet een wekker iedere dinsdag behalve op feestdagen om 9 uur"),
    ("pt-PT", "cria um alarme às terças menos nos feriados às 9"),
])
def test_a_plural_gives_no_repeat_that_loses_a_part(run, lang, utterance, now):
    assert not _create(run, now, utterance, lang, answer="9:00").has_repeat


# the 9th is a Monday
@pytest.mark.parametrize("lang, utterance", [
    ("en-US", "remind me on mondays at 8 not to eat bread"),
    ("en-US", "remind me to buy everything but milk on mondays at 8"),
    ("de-DE", "erinnere mich montags um 8 nicht zu rauchen"),
    ("es-ES", "recuérdame comer menos pan los lunes a las 8"),
    ("fr-FR", "rappelle-moi les lundis à 8h de ne pas fumer"),
    ("it-IT", "ricordami tutti i lunedì alle 8 di non fumare"),
    ("pt-PT", "lembra-me às segundas às 8 de não fumar"),
])
def test_a_task_with_a_negation_is_no_exception(run, lang, utterance):
    assert _rings(_create(run, AFTER, utterance, lang, "reminder")) == _at(8, 9, 16, 23)


@pytest.mark.xfail(strict=True, reason="a repeat drops its second clock time (#659)")
def test_two_clock_times_give_two_alerts(run):
    run.clock.move_to(AFTER)
    with patch.multiple(run.skill, speak_dialog=Mock(), _display_alert=Mock(),
                        _update_homescreen=Mock(), get_response=Mock(return_value=None)):
        run.skill.handle_create_alarm(Message(
            "create_alarm.intent", {"utterance": "set an alarm every tuesday at 8 am and 8 pm",
                                    "lang": "en-US"}, {"lang": "en-US"}))
    assert len(run.manager.pending_alerts) == 2


@pytest.mark.xfail(strict=True, reason="a repeat drops its exception (#658)")
@pytest.mark.parametrize("lang, utterance", [
    ("en-US", "set an alarm every tuesday at 9 am except march 10"),
    ("en-US", "set an alarm every tuesday except march 10 at 9 am"),
    ("nl-NL", "zet een wekker elke dinsdag behalve 10 maart om 9 uur"),
    ("sv-SE", "ställ ett larm varje tisdag utom den 10 mars klockan 9"),
])
def test_an_excepted_day_has_no_ring(run, lang, utterance):
    assert _rings(_create(run, AFTER, utterance, lang, answer="9 am"), 2) == _at(9, 17, 24)


@pytest.mark.xfail(strict=True, reason="a repeat drops its interval (#625)")
@pytest.mark.parametrize("lang, utterance", [
    ("en-US", "set an alarm every second tuesday at 8"),
    ("de-DE", "stelle einen wecker jeden zweiten dienstag um 8"),
])
def test_an_interval_of_two_weeks(run, lang, utterance):
    (first, _, _), (second, _, _) = _rings(_create(run, AFTER, utterance, lang), 2)
    assert second - first == 14


@pytest.mark.parametrize("lang, kind, utterance, day", [
    # (day of March, hour, minute) of the only ring
    ("en-US", "alarm", "set an alarm on tuesday at 9 am", (10, 9, 0)),
    ("en-US", "alarm", "set an alarm next tuesday at 9 am", (10, 9, 0)),
    ("de-DE", "alarm", "stelle einen Alarm am Dienstag um 9:00 Uhr", (10, 9, 0)),
    ("es-ES", "alarm", "pon una alarma el martes a las 9:00 de la mañana", (10, 9, 0)),
    ("fr-FR", "alarm", "mets une alarme mardi à 9:00 du matin", (10, 9, 0)),
    # open: Larousse and Grevisse give this singular both senses
    ("fr-FR", "alarm", "mets une alarme le mardi à 9:00 du matin", (10, 9, 0)),
    ("fr-FR", "alarm", "mets une alarme le mardi 10 mars à 9:00 du matin", (10, 9, 0)),
    ("it-IT", "alarm", "imposta una sveglia martedì alle 9 di mattina", (10, 9, 0)),
    # open too: https://ciberduvidas.iscte-iul.pt/consultorio/perguntas/as-segundas-feiras/31385
    ("pt-PT", "alarm", "cria um alarme à terça às 9 da manhã", (10, 9, 0)),
    ("pt-BR", "alarm", "crie um alarme ao sábado às 9 da manhã", (7, 9, 0)),
    ("pt-PT", "reminder", "lembra-me da reunião à segunda fase às 14", (3, 14, 0)),
    ("pt-PT", "reminder", "lembra-me de ir à segunda opção às 15", (3, 15, 0)),
    ("pt-PT", "reminder", "lembra-me de ir à quarta aula às 19", (3, 19, 0)),
    ("pt-PT", "reminder", "lembra-me de ir à quinta do avô às 15", (5, 15, 0)),
    ("nl-NL", "alarm", "zet een wekker op dinsdag om 9:00 in de ochtend", (10, 9, 0)),
    ("pt-PT", "alarm", "cria um alarme na terça às 9 da manhã", (10, 9, 0)),
    ("pt-PT", "alarm", "cria um alarme na terça-feira às 9 da manhã", (10, 9, 0)),
    ("sv-SE", "alarm", "ställ ett alarm på tisdag klockan 9:00 på morgonen", (10, 9, 0)),
    # the day is one of the thing
    ("en-US", "reminder", "remind me tomorrow at 9 am that the shop is closed on sundays", (4, 9, 0)),
    ("en-US", "reminder", "remind me at 9 pm that the shop is closed on sundays", (3, 21, 0)),
    ("en-US", "reminder", "remind me that the shop is closed on sundays at 9 am", (4, 9, 0)),
    ("en-US", "reminder", "remind me in 2 hours that we close on fridays", (3, 15, 4)),
    ("en-US", "reminder", "remind me on friday at 6 pm that we close on sundays", (6, 18, 0)),
    ("en-US", "reminder", "remind me of the tuesdays meeting at 9 am", (4, 9, 0)),
    ("en-US", "reminder", "remind me of the tuesday meeting at 9 am", (10, 9, 0)),
    ("en-US", "event", "add an event called taco tuesdays tomorrow at 6 pm", (4, 18, 0)),
    ("de-DE", "reminder", "erinnere mich morgen um 9:00 Uhr dass der Laden sonntags zu ist", (4, 9, 0)),
    ("de-DE", "reminder", "erinnere mich dass der Laden sonntags zu ist um 18:00 Uhr", (3, 18, 0)),
    ("es-ES", "reminder", "recuérdame a las 18:00 que la tienda cierra los domingos", (3, 18, 0)),
    ("es-ES", "reminder", "recuérdame que la tienda cierra los domingos a las 18:00", (3, 18, 0)),
    ("fr-FR", "reminder", "rappelle-moi que le magasin est fermé les dimanches à 18:00", (3, 18, 0)),
    ("fr-FR", "reminder", "rappelle-moi dans 2 heures que nous fermons les vendredis", (3, 15, 4)),
    ("it-IT", "reminder", "ricordami alle 18:00 che il negozio chiude tutti i venerdì", (3, 18, 0)),
    ("nl-NL", "reminder", "herinner me om 18:00 dat de winkel iedere zondag dicht is", (3, 18, 0)),
    ("pt-PT", "reminder", "lembra-me que a loja fecha aos domingos às 18:00", (3, 18, 0)),
    ("pt-PT", "reminder", "lembra-me às 18:00 de ir à segunda loja", (3, 18, 0)),
])
def test_one_ring(own_run, lang, kind, utterance, day):
    run = own_run
    alert = _create(run, AFTER, utterance, lang, kind)
    assert not alert.has_repeat
    assert _rings(alert, 1) == [day]
    run.schedules(1)
    assert run.rings_by(AFTER) == 0
    assert run.rings_by(_march(*day, 1)) == 1
    assert run.rings_by(_march(31, 23)) == 1


# the task stands between the day and the clock time; each Friday, first on 6 March
TASK_IN_THE_MIDDLE = [
    ("ca-ES", "recorda'm cada divendres pagar la neteja a les 10"),
    ("cs-CZ", "připomeň mi každý pátek zaplatit uklízečce v 10"),
    ("de-DE", "erinnere mich jeden freitag die putzhilfe zu bezahlen um 10"),
    ("de-DE", "erinnere mich freitags die putzhilfe zu bezahlen um 10 uhr"),
    ("en-US", "remind me every friday to pay the cleaner at 10 am"),
    ("en-US", "remind me on fridays to pay the cleaner at 10 am"),
    ("es-CO", "recuérdame los viernes pagar a la limpiadora a las 10"),
    ("es-ES", "recuérdame los viernes pagar a la limpiadora a las 10"),
    ("es-ES", "recuérdame cada viernes pagar a la limpiadora a las 10"),
    ("fa-IR", "هر جمعه به من یادآوری کن که پول بدهم ساعت 10"),
    ("fr-FR", "rappelle-moi les vendredis de payer le ménage à 10h"),
    ("fr-FR", "rappelle-moi chaque vendredi de payer le ménage à 10h"),
    ("gl-ES", "lémbrame cada venres pagar a limpeza ás 10"),
    ("it-IT", "ricordami tutti i venerdì di pagare le pulizie alle 10"),
    ("it-IT", "ricordami ogni venerdì di pagare le pulizie alle 10"),
    ("nb-NO", "minn meg på hver fredag å betale rengjøringen klokken 10"),
    ("nl-NL", "herinner me iedere vrijdag de schoonmaker te betalen om 10 uur"),
    ("nl-NL", "herinner me elke vrijdag de schoonmaker te betalen om 10 uur"),
    ("pl-PL", "przypomnij mi w każdy piątek zapłacić za sprzątanie o 10"),
    ("pt-BR", "me lembre toda sexta de pagar a faxina às 10"),
    ("pt-PT", "lembra-me cada sexta de pagar a limpeza às 10"),
    ("ru-RU", "напомни мне каждую пятницу заплатить за уборку в 10"),
    ("sv-SE", "påminn mig varje fredag att betala städaren klockan 10"),
    ("sv-FI", "påminn mig varje fredag att betala städaren klockan 10"),
    ("da-DK", "mind mig om hver fredag at betale rengøringen klokken 10"),
    ("en-US", "remind me every friday to pay the cleaner at 10"),
    ("fi-FI", "muistuta minua perjantaisin maksamaan siivoojalle kello 10"),
    ("hu-HU", "emlékeztess péntekenként kifizetni a takarítót 10 órakor"),
    ("pt-PT", "lembra-me às sextas de pagar a limpeza às 10"),
    ("ru-RU", "напомни мне по пятницам заплатить за уборку в 10"),
    ("en-US", "remind me on fridays to pay the cleaner at 10"),
]


@pytest.mark.parametrize("lang, utterance", TASK_IN_THE_MIDDLE + [
    pytest.param("eu-ES", "gogorarazi ostiralero garbitzailea ordaintzea 10:00etan",
                 marks=pytest.mark.xfail(strict=True, reason=CHRONOLOGIA))])
def test_a_task_between_the_day_and_the_clock_time(run, lang, utterance):
    alert = _create(run, AFTER, utterance, lang, "reminder")
    assert list(alert.repeat_days) == [4]
    assert _rings(alert, 1) == [(6, 10, 0)]


@pytest.mark.parametrize("lang, utterance, day", [
    ("en-US", "set an alarm every saturday at 8", (7, 8, 0)),
    ("nl-NL", "maak me iedere zaterdag wakker om 9 uur", (7, 9, 0)),
    ("sv-SE", "ställ ett larm varje lördag klockan 8", (7, 8, 0)),
    ("de-DE", "weck mich jeden samstag um 8", (7, 8, 0)),
    ("en-US", "wake me up on saturdays at 8", (7, 8, 0)),
    ("es-ES", "despiértame los sábados a las 8", (7, 8, 0)),
    ("pt-PT", "acorda-me aos sábados às 8", (7, 8, 0)),
    ("ru-RU", "разбуди меня по субботам в 9:00", (7, 9, 0)),
    ("fi-FI", "aseta herätys maanantaisin kello 9:00", (9, 9, 0)),
    ("en-US", "wake me up every monday and wednesday at 8", (4, 8, 0)),
    ("es-ES", "pon una alarma los lunes y jueves a las 6", (5, 6, 0)),
    # every other repeat starts at the next such hour
    ("en-US", "set an alarm every saturday and sunday at 8", (7, 20, 0)),
    ("en-US", "set an alarm every weekday at 8", (3, 20, 0)),
    ("en-US", "set an alarm every day at 8", (3, 20, 0)),
])
def test_a_bare_hour_beside_the_words_of_the_repeat(run, lang, utterance, day):
    alert = _create(run, AFTER, utterance, lang)
    assert alert.has_repeat
    assert _rings(alert, 1) == [day]


# the first ring of a request made on Tuesday the 3rd at 8:00 and at 13:04, and on Friday
# the 6th at 21:30
PARTS_OF_THE_DAY = [(lang, utterance, time, days) for time, days, rows in [
    ((20, 0), (3, 3, 10), [
        ("en-US", "set an alarm on tuesday evenings at 8"),
        ("en-US", "remind me on tuesday evenings at 8 to call mum"),
        ("en-US", "remind me to call mum on tuesday evenings at 8"),
        ("de-DE", "erinnere mich dienstags abends um 8 an den müll"),
        ("es-ES", "recuérdame los martes por la noche a las 8 cerrar"),
        ("fr-FR", "rappelle-moi les mardis soir à 8 heures de fermer"),
        ("it-IT", "ricordami tutti i martedì sera alle 8 di chiudere"),
        ("nl-NL", "herinner me iedere dinsdagavond om 8 uur aan de pil"),
        ("pt-PT", "lembra-me às terças à noite às 8 de fechar"),
    ]),
    ((20, 0), (6, 6, 13), [
        ("en-US", "remind me to take the bins out on friday evenings at 8"),
        ("de-DE", "erinnere mich freitags abends um 8 an den müll"),
    ]),
    ((21, 0), (6, 6, 13), [
        ("es-ES", "recuérdame los viernes por la noche a las 9 cerrar"),
        ("fr-FR", "rappelle-moi les vendredis soirs à 9 heures de fermer"),
        ("it-IT", "ricordami tutti i venerdì sera alle 9 di chiudere"),
        ("pt-PT", "lembra-me às sextas à noite às 9 de fechar"),
    ]),
    ((22, 0), (6, 6, 6), [
        ("en-US", "remind me on friday nights at 10 to lock up"),
        ("ca-ES", "posa una alarma cada divendres a la nit a les 10"),
        ("da-DK", "mind mig hver fredag aften klokken 10 om at låse"),
        ("gl-ES", "pon unha alarma cada venres pola noite ás 10"),
        ("nl-NL", "herinner me elke vrijdagavond om 10 uur de deur te sluiten"),
        ("sv-SE", "påminn mig varje fredag kväll klockan 10 att låsa"),
    ]),
    ((21, 0), (5, 5, 12), [("en-US", "remind me on thursday nights at 9 to take my pill")]),
    ((19, 0), (4, 4, 11), [("en-US", "remind me wednesday evenings at 7 to train")]),
    ((19, 0), (3, 3, 10), [
        ("en-US", "remind me on tuesdays and thursdays in the evening at 7")]),
    ((15, 0), (8, 8, 8), [("en-US", "remind me on sunday afternoons at 3 to call mum")]),
    ((9, 0), (7, 7, 7), [
        ("en-US", "wake me up on saturday mornings at 9"),
        ("de-DE", "weck mich samstags morgens um 9"),
        ("es-ES", "despiértame los sábados por la mañana a las 9"),
        ("fr-FR", "réveille-moi les samedis matin à 9 heures"),
        ("pt-PT", "acorda-me aos sábados de manhã às 9"),
    ]),
] for lang, utterance in rows]


@pytest.mark.parametrize("now, index", [(BEFORE, 0), (AFTER, 1), (_march(6, 21, 30), 2)])
@pytest.mark.parametrize("lang, utterance, time, days", PARTS_OF_THE_DAY)
def test_the_part_of_the_day_of_a_plural(run, lang, utterance, time, days, now, index):
    alert = _create(run, now, utterance, lang, "reminder")
    assert alert.has_repeat
    assert _rings(alert, 1) == [(days[index], *time)]


@pytest.mark.parametrize("lang, utterance, day", [
    ("en-US", "remind me on friday nights at 10 pm to lock up", (6, 22, 0)),
    ("en-US", "wake me up on monday mornings at 7 am", (9, 7, 0)),
    ("de-DE", "erinnere mich jeden freitagabend um 9 an den müll", (6, 21, 0)),
    pytest.param("sv-SE", "påminn mig varje fredagskväll klockan 10 att låsa", (6, 22, 0),
                 marks=pytest.mark.xfail(strict=True, reason=CHRONOLOGIA)),
    ("nl-NL", "herinner me elke vrijdagmiddag om 3 uur aan de koffie", (6, 15, 0)),
    ("es-ES", "recuérdame cada viernes noche a las 10 cerrar", (6, 22, 0)),
    ("gl-ES", "pon unha alarma cada venres noite ás 10", (6, 22, 0)),
])
def test_a_weekday_and_a_part_of_the_day(run, lang, utterance, day):
    alert = _create(run, AFTER, utterance, lang, "reminder")
    assert alert.has_repeat
    assert _rings(alert, 1) == [day]


@pytest.mark.xfail(strict=True, reason="the part of the day is not read with the hour (#480)")
@pytest.mark.parametrize("lang, utterance, day", [
    ("ca-ES", "posa una alarma cada matí a les 8", (4, 8, 0)),
    ("cs-CZ", "nastav budík každé ráno v 8", (4, 8, 0)),
    ("da-DK", "sæt en alarm hver morgen klokken 8", (4, 8, 0)),
    ("de-DE", "stelle jeden morgen um 8 einen wecker", (4, 8, 0)),
    ("en-US", "set an alarm every morning at 8", (4, 8, 0)),
    ("es-ES", "pon una alarma cada mañana a las 8", (4, 8, 0)),
    ("fa-IR", "هر روز صبح ساعت 8 یک هشدار ایجاد کنید", (4, 8, 0)),
    ("pt-BR", "crie um alarme toda manhã às 8", (4, 8, 0)),
    ("ru-RU", "поставь будильник каждое утро в 8", (4, 8, 0)),
])
def test_a_bare_hour_of_every_morning(run, lang, utterance, day):
    assert _rings(_create(run, AFTER, utterance, lang), 1) == [day]


@pytest.mark.parametrize("lang, utterance, day", [
    ("es-ES", "recuérdame cada noche a las 9 tomar la pastilla", (3, 21, 0)),
    ("es-ES", "recuérdame cada noche a las 8 cerrar la puerta", (3, 20, 0)),
    ("es-ES", "recuérdame cada noche a las 10 cerrar la puerta", (3, 22, 0)),
    ("es-ES", "recuérdame cada noche a las 8 y media cerrar la puerta", (3, 20, 30)),
    ("es-ES", "pon una alarma cada noche a las 9", (3, 21, 0)),
    ("gl-ES", "pon unha alarma cada noite ás 9", (3, 21, 0)),
    ("it-IT", "ricordami ogni notte alle 10 di chiudere la porta", (3, 22, 0)),
    ("nl-NL", "herinner me elke nacht om 10 uur de deur te sluiten", (3, 22, 0)),
    ("nl-NL", "herinner me elke middag om 3 uur aan de koffie", (3, 15, 0)),
    ("sv-SE", "påminn mig varje natt klockan 10 att låsa dörren", (3, 22, 0)),
    ("da-DK", "mind mig hver nat klokken 10 om at låse døren", (3, 22, 0)),
    ("en-US", "remind me to take my 8 o'clock pill every evening at 8", (3, 20, 0)),
])
def test_an_hour_of_every_night(run, lang, utterance, day):
    alert = _create(run, AFTER, utterance, lang, "reminder")
    assert len(alert.repeat_days) == 7
    assert _rings(alert, 1) == [day]


@pytest.mark.parametrize("lang, utterance", [
    ("ca-ES", "posa una alarma cada divendres a la nit a les 9"),
    ("cs-CZ", "nastav budík každý pátek večer v 9"),
    ("da-DK", "sæt en alarm hver fredag aften klokken 9"),
    ("de-DE", "stelle jeden freitag abend um 9 einen wecker"),
    ("en-US", "set an alarm every friday night at 9"),
    ("es-CO", "pon una alarma cada viernes por la noche a las 9"),
    ("es-ES", "pon una alarma cada viernes por la noche a las 9"),
    ("fa-IR", "هر جمعه شب ساعت 9 یک هشدار ایجاد کنید"),
    ("fi-FI", "aseta herätys joka perjantai illalla kello 9"),
    ("fr-FR", "mets une alarme chaque vendredi soir à 9 heures"),
    ("gl-ES", "pon unha alarma cada venres pola noite ás 9"),
    ("hu-HU", "állíts be ébresztőt minden pénteken este 9 órakor"),
    ("it-IT", "imposta una sveglia ogni venerdì sera alle 9"),
    ("nb-NO", "sett en alarm hver fredag kveld klokken 9"),
    ("nl-NL", "zet een wekker elke vrijdagavond om 9 uur"),
    ("pl-PL", "ustaw budzik w każdy piątek wieczorem o 9"),
    ("pt-PT", "cria um alarme todas as sextas à noite às 9"),
    ("ru-RU", "поставь будильник каждую пятницу вечером в 9"),
    ("sv-FI", "ställ ett larm varje fredag kväll klockan 9"),
    ("sv-SE", "ställ ett larm varje fredag kväll klockan 9"),
    pytest.param("pt-BR", "crie um alarme toda sexta à noite às 9",
                 marks=pytest.mark.xfail(strict=True, reason='"à noite" makes each alert daily (#656)')),
])
def test_an_hour_of_a_weekday_evening(run, lang, utterance):
    alert = _create(run, AFTER, utterance, lang)
    assert list(alert.repeat_days) == [4]
    assert _rings(alert, 1) == [(6, 21, 0)]


# said on Tuesday 3 March at 13:04, with the day of March, the hour and the minute of the ring
CLAUSES = [
    ("en-US", "remind me to buy bread because the bakery is closed on mondays at 6 pm", (3, 18, 0)),
    ("en-US", "remind me to buy milk since the shop closes early on saturdays at 5 pm", (3, 17, 0)),
    ("en-US", "remind me to ask whether the gym opens on sundays at 5 pm", (3, 17, 0)),
    ("en-US", "remind me to call the plumber who works on thursdays at 3 pm", (3, 15, 0)),
    ("de-DE", "erinnere mich milch zu kaufen weil der laden sonntags zu ist um 17 uhr", (3, 17, 0)),
    ("de-DE", "erinnere mich zu fragen ob sie sonntags offen haben um 17 uhr", (3, 17, 0)),
    ("fr-FR", "rappelle-moi d'acheter du pain car la boulangerie est fermée les lundis à 18h",
     (3, 18, 0)),
    ("fr-FR", "rappelle-moi d'appeler le médecin qui travaille les mardis à 9h", (4, 9, 0)),
    ("fr-FR", "rappelle-moi pourquoi je ne travaille pas les vendredis à 8h", (4, 8, 0)),
    ("fr-FR", "rappelle-moi d'acheter du lait parce qu'elle ferme les dimanches à 17h", (3, 17, 0)),
    ("es-ES", "recuérdame comprar leche porque la tienda cierra los domingos a las 17", (3, 17, 0)),
    ("es-CO", "recuérdame preguntar si abren los domingos a las 17", (3, 17, 0)),
    ("pt-PT", "lembra-me de comprar pão porque a padaria fecha às segundas às 18", (3, 18, 0)),
    ("pt-BR", "me lembre de ligar ao médico que trabalha às terças às 17", (3, 17, 0)),
    ("en-US", "remind me to buy milk as the store closes early on sundays at 5 pm", (3, 17, 0)),
    ("en-US", "remind me to buy milk cause the store closes on sundays at 5 pm", (3, 17, 0)),
    ("en-US", "remind me to buy milk before the store closes on sundays at 5 pm", (3, 17, 0)),
    ("en-US", "remind me to buy milk before it closes on sundays at 5 pm", (3, 17, 0)),
    ("en-US", "remind me that we swim after school on mondays at 5 pm", (3, 17, 0)),
    ("de-DE", "erinnere mich milch zu kaufen bevor der laden samstags schließt um 17 uhr", (3, 17, 0)),
    ("es-ES", "recuérdame comprar leche pues la tienda cierra los domingos a las 17", (3, 17, 0)),
    ("es-CO", "recuérdame comprar leche antes de que la tienda cierre los domingos a las 17",
     (3, 17, 0)),
    ("fr-FR", "rappelle-moi d'acheter du lait avant que le magasin ferme les dimanches à 17h",
     (3, 17, 0)),
    ("nl-NL", "herinner me melk te kopen voordat de winkel iedere zondag sluit om 17 uur", (8, 17, 0)),
]


@pytest.mark.parametrize("lang, utterance, day", CLAUSES)
def test_a_reason_a_question_and_a_relative_clause(run, lang, utterance, day):
    alert = _create(run, AFTER, utterance, lang, "reminder")
    assert not alert.has_repeat
    assert _rings(alert, 1) == [day]


@pytest.mark.parametrize("lang, utterance, day", [
    ("en-US", "remind me to wash up after dinner on tuesdays at 8 pm", (3, 20, 0)),
    ("en-US", "remind me to take my pill before bed on tuesdays at 10 pm", (3, 22, 0)),
    ("en-US", "remind me to look after the plants on sundays at 10 am", (8, 10, 0)),
    ("en-US", "remind me to walk the dog before work on mondays at 7 am", (9, 7, 0)),
    ("en-US", "remind me to work until late on thursdays at 6 pm", (5, 18, 0)),
    ("en-US", "remind me to take my pills as well on mondays at 9 am", (9, 9, 0)),
    ("en-US", "remind me after work on mondays at 7 pm to call mum", (9, 19, 0)),
    ("de-DE", "erinnere mich blumen sowie tomaten sonntags um 10 uhr zu gießen", (8, 10, 0)),
    ("es-ES", "recuérdame tomar la pastilla según la receta los martes a las 20:00", (3, 20, 0)),
    ("nl-NL", "herinner me zoals altijd iedere dinsdag om 20:00 aan de pil", (3, 20, 0)),
    ("pt-PT", "lembra-me apenas às segundas às 9 da manhã de ligar à mãe", (9, 9, 0)),
    ("pt-BR", "me lembre de tomar o remédio conforme a receita às terças às 20:00", (3, 20, 0)),
])
def test_a_word_before_a_noun_begins_no_clause(run, lang, utterance, day):
    alert = _create(run, AFTER, utterance, lang, "reminder")
    assert len(alert.repeat_days) == 1
    assert _rings(alert, 1) == [day]


SINGLE_DAYS = [
    ("en-US", "alarm", "wake me up on saturday and sunday at 8", (7, 8, 0)),
    ("en-US", "alarm", "wake me up on monday and tuesday at 6", (9, 6, 0)),
    ("en-US", "alarm", "set an alarm at 9 am on monday and thursday", (5, 9, 0)),
    ("en-US", "event", "create an event wedding on friday and saturday at 3 pm", (6, 15, 0)),
    ("de-DE", "alarm", "weck mich am samstag und sonntag um 8", (7, 8, 0)),
    ("es-ES", "alarm", "despiértame el sábado y domingo a las 8", (7, 8, 0)),
    ("fr-FR", "alarm", "mets une alarme le samedi et dimanche à 8h", (7, 8, 0)),
    ("nl-NL", "alarm", "zet een wekker op zaterdag en zondag om 8 uur", (7, 8, 0)),
    ("pt-PT", "alarm", "põe um alarme no sábado e domingo às 8", (7, 8, 0)),
    ("pt-PT", "alarm", "põe um alarme à segunda e quinta às 9", (5, 9, 0)),
]


@pytest.mark.parametrize("lang, kind, utterance, _", SINGLE_DAYS)
def test_a_list_of_single_days_is_no_repeat(run, lang, kind, utterance, _):
    assert not _create(run, AFTER, utterance, lang, kind).has_repeat


@pytest.mark.xfail(strict=True, reason="a list of single days loses its clock time (#652)")
@pytest.mark.parametrize("lang, kind, utterance, day", SINGLE_DAYS)
def test_a_list_of_single_days_keeps_its_clock_time(run, lang, kind, utterance, day):
    assert _rings(_create(run, AFTER, utterance, lang, kind), 1) == [day]


@pytest.mark.parametrize("utterance", [
    "add an event party on saturday and sunday",
    "remind me on saturday and sunday to feed the cat",
])
def test_a_list_of_single_days_keeps_its_date(run, utterance):
    alert = _create(run, AFTER, utterance, kind="event" if "event" in utterance else "reminder")
    assert alert.expiration.date() == dt.date(2026, 3, 7)


@pytest.mark.parametrize("lang, utterance, repeats", [
    # a language with no clause.voc
    ("ru-RU", "поставь будильник по понедельникам в 9:00", True),
    ("ru-RU", "напомни мне по понедельникам в 9:00 полить цветы", True),
    ("ru-RU", "напомни что магазин закрыт по понедельникам в 9:00", False),
    ("fi-FI", "aseta herätys maanantaisin kello 9:00", True),
    ("fi-FI", "muistuta minua että kauppa on kiinni maanantaisin kello 9:00", False),
    ("en-US", "remind me to take out the trash on tuesdays at 8 pm", True),
    ("en-US", "please remind me on mondays at 9 am to water the plants", True),
    ("ru-RU", "напоминай мне по будням в 8:00 полить цветы", True),
    ("nl-NL", "zet een wekker op werkdagen om 9 uur", True),
])
def test_the_words_in_front_of_the_day(run, lang, utterance, repeats):
    kind = "reminder" if "remind" in utterance or "напом" in utterance \
        or "muistuta" in utterance else "alarm"
    assert _create(run, AFTER, utterance, lang, kind).has_repeat == repeats


@pytest.mark.parametrize("lang, utterance", [
    ("it-IT", "ricordami che il negozio chiude tutti i venerdì alle 18:00"),
    ("nl-NL", "herinner me eraan dat de winkel iedere zondag dicht is om 18:00"),
])
def test_a_day_in_a_clause_is_no_repeat(run, lang, utterance):
    assert not _create(run, AFTER, utterance, lang, "reminder").has_repeat


@pytest.mark.parametrize("lang, utterance, said", [
    ("en-US", "set an alarm on tuesdays at 9 am", "Tuesday"),
    ("de-DE", "stelle einen Alarm dienstags um 9:00 Uhr", "dienstag"),
    ("es-ES", "pon una alarma los martes a las 9:00 de la mañana", "Martes"),
    ("fr-FR", "mets une alarme tous les mardis à 9:00 du matin", "Mardi"),
    ("it-IT", "imposta una sveglia tutti i martedì alle 9 di mattina", "Martedì"),
    ("nl-NL", "zet een wekker iedere dinsdag om 9:00 in de ochtend", "dinsdag"),
    ("pt-PT", "cria um alarme às terças às 9 da manhã", "Terça-feira"),
    ("sv-SE", "ställ ett alarm varje tisdag klockan 9:00 på morgonen", "tisdag"),
])
def test_the_answer_says_the_repeat(run, lang, utterance, said):
    run.clock.move_to(AFTER)
    with patch.multiple(run.skill, speak=Mock(), _display_alert=Mock(),
                        _update_homescreen=Mock()):
        run.skill.handle_create_alarm(Message(
            "create_alarm.intent", {"utterance": utterance, "lang": lang}, {"lang": lang}))
        dialog = run.skill.speak.call_args[0][0]
    assert said.lower() in dialog.lower()


@pytest.mark.parametrize("lang, utterance, days", [
    pytest.param(*row, marks=pytest.mark.xfail(strict=True, reason=CHRONOLOGIA)) for row in [
        ("de-DE", "stelle einen Alarm an jedem Dienstag um 9:00 Uhr", (10, 17, 24)),
        ("nl-NL", "zet een wekker op dinsdagen om 9:00 in de ochtend", (10, 17, 24)),
        ("nl-NL", "zet een wekker dinsdags om 9:00 in de ochtend", (10, 17, 24)),
        ("it-IT", "imposta una sveglia tutti i sabati alle 9 di mattina", (7, 14, 21)),
        ("it-IT", "imposta una sveglia tutte le domeniche alle 9 di mattina", (8, 15, 22)),
        ("sv-SE", "ställ ett alarm på tisdagar klockan 9:00 på morgonen", (10, 17, 24)),
        ("en-US", "set an alarm on tuesdays and on thursdays at 9 am", (5, 10, 12)),
        ("fr-FR", "mets une alarme chaque lundi et chaque jeudi à 9:00 du matin", (5, 9, 12)),
        ("es-ES", "pon una alarma todos los lunes y los jueves a las 9:00 de la mañana",
         (5, 9, 12)),
        ("pt-PT", "cria um alarme às terças e às quintas às 9 da manhã", (5, 10, 12)),
    ]])
def test_rules_that_chronologia_does_not_read(run, lang, utterance, days):
    assert _rings(_create(run, AFTER, utterance, lang)) == _at(9, *days)


@pytest.mark.parametrize("lang, utterance", [
    ("pt-PT", "lembra-me de ligar à quinta pessoa às 18:00"),
    ("pt-BR", "me lembre de ir à segunda fase às 14"),
])
def test_an_ordinal_before_a_noun_is_no_day(run, lang, utterance):
    assert not _create(run, AFTER, utterance, lang, "reminder").has_repeat
