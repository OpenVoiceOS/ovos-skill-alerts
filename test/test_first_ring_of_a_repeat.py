"""A new alert that repeats on weekdays rings first on the first of these days ahead.

The real skill, its storage and its scheduler run together. The dates come from
the calendar of March 2026: the 3rd is a Tuesday. In the zone of the tests the
clock goes from 2:00 to 3:00 on Sunday the 8th.
"""
import datetime as dt
from unittest.mock import Mock, patch

import pytest
import time_machine
from ovos_bus_client.message import Message
from test_move_to_a_past_time import Run, _march

from ovos_skill_alerts.util import AlertType, Weekdays

BEFORE = _march(3, 8)
AFTER = _march(3, 13, 4)


@pytest.fixture(scope="module")
def module_run(tmp_path_factory):
    with time_machine.travel(BEFORE, tick=False) as clock:
        run = Run(tmp_path_factory.mktemp("skill"), clock)
        yield run
        run.skill.shutdown()
        run.skill.default_shutdown()
        run.service.shutdown()


@pytest.fixture
def run(module_run):
    yield module_run
    for ident in list(module_run.manager.pending_alerts):
        module_run.manager.rm_alert(ident)


def _create(run, now, utterance, lang="en-US", kind="alarm", answer=None):
    """:param answer: what the user says when the skill asks for the time"""
    run.clock.move_to(now)
    with patch.multiple(run.skill, speak_dialog=Mock(), ask_for_prenotification=Mock(),
                        _display_alert=Mock(), _update_homescreen=Mock(),
                        get_response=lambda *_, validator, **__: validator(answer)):
        getattr(run.skill, f"handle_create_{kind}")(Message(
            f"create_{kind}.intent", {"utterance": utterance, "lang": lang}, {"lang": lang}))
    alert, = run.manager.pending_alerts.values()
    return alert


def _rings(alert, count=3):
    """The next rings, as (day of March, hour, minute)."""
    times = [alert.expiration] + [alert.advance() for _ in range(count - 1)]
    return [((time.date() - dt.date(2026, 2, 28)).days, time.hour, time.minute)
            for time in times]


def _at(hour, *days, minute=0):
    return [(day, hour, minute) for day in days]


@pytest.mark.parametrize("now, days", [(BEFORE, (3, 10, 17)), (AFTER, (10, 17, 24))])
@pytest.mark.parametrize("lang, utterance", [
    ("en-US", "set an alarm every tuesday at 9 am"),
    ("de-DE", "stelle einen Alarm jeden Dienstag um 9:00 Uhr"),
    ("es-ES", "pon una alarma cada martes a las 9:00 de la mañana"),
    ("nl-NL", "zet een wekker elke dinsdag om 9:00 in de ochtend"),
])
def test_one_weekday(run, lang, utterance, now, days):
    assert _rings(_create(run, now, utterance, lang)) == _at(9, *days)


@pytest.mark.parametrize("now", [BEFORE, AFTER])
@pytest.mark.parametrize("lang, utterance", [
    ("en-US", "set an alarm every monday and thursday at 9 am"),
    ("de-DE", "stelle einen Alarm jeden Montag und Donnerstag um 9:00 Uhr"),
    ("es-ES", "pon una alarma cada lunes y jueves a las 9:00 de la mañana"),
    ("fr-FR", "mets une alarme tous les lundi et jeudi à 9:00 du matin"),
    ("nl-NL", "zet een wekker elke maandag en donderdag om 9:00 in de ochtend"),
])
def test_two_weekdays(run, lang, utterance, now):
    assert _rings(_create(run, now, utterance, lang)) == _at(9, 5, 9, 12)


WEEKENDS = [
    ("en-US", "set an alarm every weekend at {} am"),
    ("de-DE", "stelle einen Alarm wochenends um {} Uhr"),
    ("es-ES", "pon una alarma los fines de semana a las {} de la mañana"),
    ("fr-FR", "mets une alarme les week-ends à {} du matin"),
    ("pt-PT", "cria um alarme nos fins de semana às {} da manhã"),
    ("nl-NL", "zet een wekker in het weekend om {} in de ochtend"),
]


@pytest.mark.parametrize("now", [BEFORE, AFTER])
@pytest.mark.parametrize("lang, utterance", WEEKENDS)
def test_weekends(run, lang, utterance, now):
    assert _rings(_create(run, now, utterance.format("9:00"), lang)) == _at(9, 7, 8, 14)


@pytest.mark.parametrize("lang, utterance", WEEKENDS)
def test_a_first_ring_in_the_hour_that_the_clock_skips(run, lang, utterance):
    alert = _create(run, _march(7, 13), utterance.format("2:30"), lang)
    assert _rings(alert) == [(8, 3, 30), (14, 2, 30), (15, 2, 30)]


@pytest.mark.parametrize("lang, utterance", [
    ("en-US", "set an alarm every weekday at {} am"),
    ("de-DE", "stelle einen Alarm wochentags um {} Uhr"),
    ("es-ES", "pon una alarma los días laborables a las {} de la mañana"),
    ("fr-FR", "mets une alarme les jours de la semaine à {} du matin"),
    ("pt-PT", "cria um alarme nos dias úteis às {} da manhã"),
    ("nl-NL", "zet een wekker op weekdagen om {} in de ochtend"),
])
def test_weekdays_from_a_friday_night_and_over_the_clock_change(run, lang, utterance):
    alert = _create(run, _march(6, 23, 30), utterance.format("6:30"), lang)
    assert _rings(alert) == _at(6, 9, 10, 11, minute=30)
    run.manager.rm_alert(alert.ident)
    alert = _create(run, _march(7, 13), utterance.format("2:30"), lang)
    assert _rings(alert) == _at(2, 9, 10, 11, minute=30)


def test_a_time_after_midnight(run):
    alert = _create(run, _march(3, 23, 30), "set an alarm every tuesday at 12:30 am")
    assert _rings(alert) == _at(0, 10, 17, 24, minute=30)


@pytest.mark.parametrize("kind, utterance", [
    ("reminder", "remind me every tuesday at 9 am to call bob"),
    ("event", "add an event every tuesday at 9 am called gym"),
    ("event", "schedule a meeting every tuesday from 9 am to 11 am"),
])
def test_reminders_and_events(run, kind, utterance):
    assert _rings(_create(run, AFTER, utterance, kind=kind)) == _at(9, 10, 17, 24)


@pytest.mark.parametrize("answer, rings", [
    ("at 9 am", _at(9, 6, 13, 20)),
    ("tomorrow at 7 am", _at(7, 4, 6, 13)),
    ("thursday at 7 am", _at(7, 5, 6, 13)),
    ("in 2 hours", _at(15, 3, 6, 13, minute=4)),
])
@pytest.mark.parametrize("kind, utterance", [
    ("alarm", "set an alarm every friday"),
    ("reminder", "remind me every friday to call bob"),
])
def test_a_time_that_comes_as_an_answer(run, kind, utterance, answer, rings):
    assert _rings(_create(run, AFTER, utterance, kind=kind, answer=answer)) == rings


@pytest.mark.parametrize("lang, utterance, answer", [
    ("de-DE", "stelle einen Alarm jeden Freitag", "morgen um 7:00 Uhr"),
    ("es-ES", "pon una alarma cada viernes", "mañana a las 7:00"),
    ("fr-FR", "mets une alarme tous les vendredi", "demain à 7:00"),
    ("nl-NL", "zet een wekker elke vrijdag", "morgen om 7:00"),
])
def test_a_day_in_the_answer(run, lang, utterance, answer):
    assert _rings(_create(run, AFTER, utterance, lang, answer=answer)) == _at(7, 4, 6, 13)


def test_a_day_in_the_answer_in_portuguese(run):
    alert = _create(run, _march(6, 13), "cria um alarme nos dias úteis", "pt-PT",
                    answer="amanhã às 7:00")
    assert _rings(alert) == _at(7, 7, 9, 10)


@pytest.mark.parametrize("lang, utterance", [
    ("en-US", "remind me in 2 hours and every monday to call the clinic"),
    ("de-DE", "erinnere mich in 2 Stunden und jeden Montag an die Klinik"),
    ("es-ES", "recuérdame en 2 horas y cada lunes llamar a la clínica"),
    ("fr-FR", "rappelle-moi dans 2 heures et tous les lundi d'appeler la clinique"),
    ("nl-NL", "herinner me over 2 uur en elke maandag aan de kliniek"),
])
def test_a_length_from_now_rings_first(run, lang, utterance):
    alert = _create(run, AFTER, utterance, lang, "reminder")
    assert _rings(alert) == _at(15, 3, 9, 16, minute=4)


def test_a_length_from_now_rings_first_in_portuguese(run):
    alert = _create(run, _march(7, 13), "acorda-me daqui a 2 horas e nos dias úteis", "pt-PT")
    assert _rings(alert) == _at(15, 7, 9, 10)


@pytest.mark.parametrize("utterance, days", [
    ("stelle einen Wecker jeden Montag Morgen um 7 Uhr", (9, 16, 23)),
    ("stelle einen Wecker jeden Freitag Morgen um 7 Uhr", (6, 13, 20)),
    ("stelle einen Wecker morgen um 7 Uhr und jeden Montag", (4, 9, 16)),
])
def test_morgen_behind_a_weekday_is_the_morning(run, utterance, days):
    assert _rings(_create(run, AFTER, utterance, "de-DE")) == _at(7, *days)


def test_a_first_day_that_the_request_names(run):
    alert = _create(run, _march(6, 13), "wake me up tomorrow at 7 am and every weekday")
    assert _rings(alert) == _at(7, 7, 9, 10)


@pytest.mark.parametrize("lang, utterance", [
    ("en-US", "set an alarm every tuesday at 9 am until april 20"),
    ("es-ES", "pon una alarma cada martes a las 9:00 de la mañana"),
])
def test_a_word_for_another_date_is_no_repeat_day(run, lang, utterance):
    assert _create(run, AFTER, utterance, lang).repeat_days == {Weekdays.TUE}


@pytest.mark.parametrize("utterance, every_ring, rings", [
    ("move my gym alarm to 9 am", "yes", _at(9, 10, 17, 24)),
    ("move my gym alarm to thursday at 9 am", "yes", _at(9, 5, 10, 17)),
])
def test_a_series_that_moves(run, utterance, every_ring, rings):
    run.clock.move_to(AFTER)
    run.add(_march(3, 18), repeat_days={Weekdays.TUE})
    run.ask(utterance, every_ring=every_ring)
    alert, = run.manager.pending_alerts.values()
    assert _rings(alert) == rings


def test_a_snoozed_ring_leaves_the_series_on_its_day(run):
    run.clock.move_to(BEFORE)
    ident = run.add(_march(3, 9), AlertType.ALARM, repeat_days={Weekdays.TUE})
    run.rings_by(_march(3, 9, 0, 1))
    run.manager.snooze_alert(ident, dt.timedelta(minutes=10))
    series, snoozed = (run.manager.pending_alerts[key] for key in (ident, f"snoozed_{ident}"))
    assert _rings(series) == _at(9, 10, 17, 24)
    assert snoozed.expiration == _march(3, 9, 10, 1) and not snoozed.has_repeat


@pytest.mark.xfail(strict=True, reason="a named weekday is no repeat in these words (#624)")
@pytest.mark.parametrize("lang, utterance", [
    ("en-US", "set an alarm at 9 am on tuesdays"),
    ("fr-FR", "mets une alarme chaque mardi à 9:00 du matin"),
    ("pt-PT", "cria um alarme cada terça-feira às 9:00 da manhã"),
])
def test_a_weekday_that_is_not_read_as_a_repeat(run, lang, utterance):
    assert _create(run, AFTER, utterance, lang).repeat_days == {Weekdays.TUE}


@pytest.mark.xfail(strict=True, reason="an alert holds weekdays or a number of seconds (#625)")
@pytest.mark.parametrize("utterance, rings", [
    ("set an alarm every other tuesday at 9 am", _at(9, 10, 24, 38)),
    ("set an alarm every month on the 5th at 9 am", _at(9, 5, 36, 66)),
])
def test_a_rule_that_is_not_weekly(run, utterance, rings):
    assert _rings(_create(run, AFTER, utterance)) == rings


@pytest.mark.xfail(strict=True, reason="a start day is taken as the first ring (#626)")
@pytest.mark.parametrize("utterance, days", [
    ("set an alarm every tuesday at 9 am starting tomorrow", (10, 17, 24)),
    ("set an alarm every friday at 9 am from march 18", (20, 27, 34)),
    ("set an alarm daily at 9 am starting friday", (6, 7, 8)),
])
def test_a_start_day(run, utterance, days):
    assert _rings(_create(run, AFTER, utterance)) == _at(9, *days)


@pytest.mark.xfail(strict=True, reason="a length in an alarm hides the clock (#646)")
def test_a_length_of_the_repeat(run):
    alert = _create(run, AFTER, "set an alarm every friday at 7 am for 3 weeks")
    assert _rings(alert) == _at(7, 6, 13, 20)


@pytest.mark.xfail(strict=True, reason="a day in the text of a reminder is taken as its day (#637)")
@pytest.mark.parametrize("lang, utterance, rings", [
    ("en-US", "remind me every sunday at 6 pm to prepare for monday", _at(18, 8, 15, 22)),
    ("en-US", "remind me every monday at 9 am about the march report", _at(9, 9, 16, 23)),
    ("es-ES", "recuérdame cada viernes a las 9:00 de la mañana preparar la reunión de mañana",
     _at(9, 6, 13, 20)),
    ("de-DE", "erinnere mich jeden Sonntag um 20 Uhr an morgen", _at(20, 8, 15, 22)),
])
def test_a_day_in_the_text_of_a_reminder(run, lang, utterance, rings):
    assert _rings(_create(run, AFTER, utterance, lang, "reminder")) == rings


@pytest.mark.xfail(strict=True, reason="the time takes the end of the repeat (#627)")
def test_an_end_day(run):
    alert = _create(run, AFTER, "set an alarm every tuesday at 9 am until april 20")
    assert alert.until and alert.until.date() == dt.date(2026, 4, 20)
