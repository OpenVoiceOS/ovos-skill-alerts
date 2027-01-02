"""A spoken change of the repeat days is stored, and the alarm rings on these days.

The real handler, storage and scheduler run together. The clock stands at
Wednesday 4 March 2026, 22:00.
"""
import datetime as dt
from unittest.mock import Mock, patch

import pytest
from ovos_bus_client.message import Message
from test_move_to_a_past_time import TZ, _march, run  # noqa: F401

from ovos_skill_alerts.util import AlertType, EVERYDAY, WEEKDAYS, WEEKENDS, Weekdays


def _change(run, utterance, lang="en-US", dialog="alert_rescheduled_repeat", **data):
    speak = Mock()
    with patch.multiple(run.skill, speak_dialog=speak, _display_alert=Mock()):
        run.skill.handle_change_repeat(Message(
            "change_repeat.intent", {"utterance": utterance, "lang": lang, **data}, {"lang": lang}))
    assert speak.call_args[0][0] == dialog
    alert, = run.manager.pending_alerts.values()
    return alert


def _create(run, utterance, lang="en-US"):
    with patch.multiple(run.skill, speak_dialog=Mock(), _display_alert=Mock()):
        run.skill.handle_create_alarm(Message(
            "create_alarm.intent", {"utterance": utterance, "lang": lang}, {"lang": lang}))
    run.schedules(1)


def _rings(
alert, count):
    times = [alert.expiration] + [alert.advance() for _ in range(count - 1)]
    return [(time.day, time.hour) for time in times]


@pytest.mark.parametrize("lang, utterance, days", [
    ("en-US", "change the alarm for tomorrow to a daily alarm", EVERYDAY),
    ("en-US", "change my alarm to repeat every day", EVERYDAY),
    ("en-US", "change my alarm to repeat on weekdays", WEEKDAYS),
    ("en-US", "change my alarm to repeat on weekends", WEEKENDS),
    ("en-US", "change my alarm to repeat every monday and friday", {Weekdays.MON, Weekdays.FRI}),
    ("de-DE", "ändere meinen Alarm so, dass er jeden Tag wiederholt wird", EVERYDAY),
])
def test_the_new_days_are_stored(run, lang, utterance, days):
    run.add(_march(5, 7))
    alert = _change(run, utterance, lang)
    assert alert.repeat_days == set(days)
    assert alert.data["repeat_days"] == sorted(int(day) for day in days)


def test_the_slot_of_the_intent_file(run):
    run.add(_march(5, 7))
    alert = _change(run, "change my alarm to repeat every monday", repeat="monday")
    assert alert.repeat_days == {Weekdays.MON}


@pytest.mark.parametrize("old, utterance, rings", [
    ({"repeat_days": set(EVERYDAY)}, "change my alarm to repeat every friday",
     [(6, 7), (13, 7), (20, 7)]),
    ({"repeat_frequency": dt.timedelta(days=1)}, "change my alarm to repeat every friday",
     [(6, 7), (13, 7), (20, 7)]),
    ({"repeat_days": set(EVERYDAY)}, "change my alarm to repeat every 2 days",
     [(5, 7), (7, 7), (9, 7)]),
])
def test_a_repeating_alarm_takes_the_new_rule(run, old, utterance, rings):
    run.add(_march(5, 7), **old)
    assert _rings(_change(run, utterance), 3) == rings


def test_an_alarm_that_rang_once_starts_on_a_repeat_day(run):
    run.add(_march(5, 7))
    assert _rings(_change(run, "change my alarm to repeat every monday"), 2) == [(9, 7), (16, 7)]


def test_the_alarm_rings_on_the_new_days(run):
    run.add(_march(5, 7))
    _change(run, "change my alarm to repeat every day")
    assert [run.rings_by(_march(day, 7, 0, 1)) for day in (5, 6, 7)] == [1, 2, 3]


TO_FRIDAYS = {
    "en-US": "change my alarm to repeat every friday",
    "de-DE": "ändere meinen Alarm so, dass er jeden Freitag wiederholt wird",
    "es-ES": "cambia mi alarma para repetir cada viernes",
    "fr-FR": "change mon alarme pour répéter chaque vendredi",
    "nl-NL": "verander mijn wekker naar elke vrijdag",
    "pt-PT": "muda o meu alarme para repetir cada sexta-feira",
}


@pytest.mark.parametrize("lang, utterance", [
    ("en-US", "set an alarm every day at 7 am"),
    ("de-DE", "stelle einen Wecker jeden Tag um 7 Uhr morgens"),
    ("es-ES", "pon una alarma cada día a las 7 de la mañana"),
    ("fr-FR", "mets une alarme tous les jours à 7 heures du matin"),
    ("nl-NL", "zet een wekker elke dag om 7 uur 's ochtends"),
    ("pt-PT", "define um alarme todos os dias às 7 da manhã"),
])
def test_a_daily_alarm_set_by_voice_moves_to_fridays(run, lang, utterance):
    _create(run, utterance, lang)
    assert _rings(_change(run, TO_FRIDAYS[lang], lang), 3) == [(6, 7), (13, 7), (20, 7)]


@pytest.mark.parametrize("lang, utterance", [
    ("en-US", "change my alarm to repeat every 2 hours"),
    ("de-DE", "ändere meinen Alarm so, dass er alle 2 Stunden wiederholt wird"),
    ("es-ES", "cambia mi alarma para repetir cada 2 horas"),
    ("fr-FR", "change mon alarme pour répéter toutes les 2 heures"),
    ("nl-NL", "verander mijn wekker naar elke 2 uur"),
    ("pt-PT", "muda o meu alarme para repetir cada 2 horas"),
])
def test_a_length_starts_at_the_next_ring(run, lang, utterance):
    run.add(_march(5, 7), repeat_days=set(EVERYDAY))
    assert _rings(_change(run, utterance, lang), 3) == [(5, 7), (5, 9), (5, 11)]


@pytest.mark.parametrize("hours", [2, 12])
def test_days_after_a_length_keep_the_time_of_the_next_ring(run, hours):
    run.add(_march(4, 23), repeat_frequency=dt.timedelta(hours=hours))
    alert = _change(run, TO_FRIDAYS["en-US"])
    assert _rings(alert, 3) == [(6, 23), (13, 23), (20, 23)]


def test_new_days_can_come_before_the_old_next_ring(run):
    run.add(_march(9, 7), repeat_days={Weekdays.MON})
    assert _rings(_change(run, TO_FRIDAYS["en-US"]), 3) == [(6, 7), (13, 7), (20, 7)]


@pytest.mark.parametrize("old", [
    {"repeat_days": set(EVERYDAY)}, {"repeat_days": {Weekdays.MON}},
    {"repeat_frequency": dt.timedelta(days=1)}, {},
])
def test_an_alarm_that_has_not_started_keeps_its_first_day(run, old):
    """1 June 2026 is a Monday."""
    run.add(dt.datetime(2026, 6, 1, 7, tzinfo=TZ), **old)
    alert = _change(run, TO_FRIDAYS["en-US"])
    assert alert.expiration.month == 6
    assert _rings(alert, 3) == [(5, 7), (12, 7), (19, 7)]


def test_a_first_day_named_by_voice_stays_the_first_day(run):
    _create(run, "set an alarm on june 1 at 7 am and every monday")
    alert = _change(run, TO_FRIDAYS["en-US"])
    assert alert.expiration.month == 6
    assert _rings(alert, 3) == [(5, 7), (12, 7), (19, 7)]


TO_MONDAYS = [
    ("en-US", "change my alarm to repeat every monday"),
    ("de-DE", "ändere meinen Alarm so, dass er jeden Montag wiederholt wird"),
    ("es-ES", "cambia mi alarma para repetir cada lunes"),
    ("fr-FR", "change mon alarme pour répéter chaque lundi"),
    ("nl-NL", "verander mijn wekker naar elke maandag"),
    ("pt-PT", "muda o meu alarme para repetir cada segunda-feira"),
]


@pytest.mark.parametrize("lang, utterance", TO_MONDAYS)
def test_an_alarm_that_ends_before_the_new_days_stays_as_it_is(run, lang, utterance):
    ident = run.add(_march(5, 7), repeat_days=set(EVERYDAY), until=_march(7, 12))
    before = dict(run.manager.pending_alerts[ident].data)
    alert = _change(run, utterance, lang, dialog="alert_repeat_after_end")
    assert alert.data == before
    assert [run.rings_by(_march(day, 7, 0, 1)) for day in (5, 6, 7, 8)] == [1, 2, 3, 3]


def test_an_alarm_set_by_voice_with_an_end_stays_as_it_is(run):
    _create(run, "pon una alarma cada día a las 7:30 de la mañana hasta el domingo", "es-ES")
    alert, = run.manager.pending_alerts.values()
    assert alert.until.date() == dt.date(2026, 3, 8)
    _change(run, "cambia mi alarma para repetir cada lunes", "es-ES",
            dialog="alert_repeat_after_end")
    assert [run.rings_by(_march(day, 7, 30, 1)) for day in (5, 6)] == [1, 2]


def test_the_new_days_ring_up_to_the_end(run):
    run.add(_march(5, 7), repeat_days=set(EVERYDAY), until=_march(14, 12))
    alert = _change(run, TO_FRIDAYS["en-US"])
    assert alert.until == _march(14, 12)
    assert [run.rings_by(_march(day, 7, 0, 1)) for day in (6, 13, 20)] == [1, 2, 2]


UNTIL_SUNDAY = {
    "es-ES": ("pon una alarma mañana a las 7:30 de la mañana hasta el domingo",
              "cambia mi alarma para repetir cada día", "cambia mi alarma para repetir cada lunes"),
    "fr-FR": ("mets une alarme demain à 7 heures du matin jusqu'à dimanche",
              "change mon alarme pour répéter tous les jours",
              "change mon alarme pour répéter chaque lundi"),
    "it-IT": ("imposta una sveglia domani alle 7 di mattina fino a domenica",
              "cambia la mia sveglia per ripetere ogni giorno",
              "cambia la mia sveglia per ripetere ogni lunedì"),
}


@pytest.mark.parametrize("lang", UNTIL_SUNDAY)
def test_an_alarm_with_an_end_alone_keeps_it(run, lang):
    """It rings each day until its end, so this is the end of a series."""
    create, daily, mondays = UNTIL_SUNDAY[lang]
    _create(run, create, lang)
    until = next(iter(run.manager.pending_alerts.values())).until
    assert until.date() == dt.date(2026, 3, 8)
    _change(run, mondays, lang, dialog="alert_repeat_after_end")
    assert _change(run, daily, lang).until == until


@pytest.mark.parametrize("lang, create, minute", [
    ("es-ES", "pon una alarma a las 7:30 de la mañana hasta el domingo", 30),
    ("fr-FR", "mets une alarme à 7 heures du matin jusqu'à dimanche", 0),
])
def test_an_alarm_with_an_end_alone_stops_at_it(run, lang, create, minute):
    _create(run, create, lang)
    _change(run, UNTIL_SUNDAY[lang][1], lang)
    assert [run.rings_by(_march(day, 7, minute, 1)) for day in (5, 6, 7, 8, 9)] == [1, 2, 3, 3, 3]


@pytest.mark.parametrize("kind, noun", [
    (AlertType.ALARM, "alarm"), (AlertType.REMINDER, "reminder"),
])
@pytest.mark.parametrize("repeat, dialog, rings", [
    ("day", "alert_rescheduled_repeat", [1, 2, 2, 2]),
    ("2 days", "alert_rescheduled_repeat", [1, 1, 1, 1]),
    ("friday", "alert_rescheduled_repeat", [0, 1, 1, 1]),
    ("saturday", "alert_repeat_after_end", [1, 2, 2, 2]),
])
def test_a_stored_end_alone_is_the_end_of_the_new_repeat(run, kind, noun, repeat, dialog, rings):
    run.add(_march(5, 7), kind, until=_march(6, 12))
    speak = Mock()
    with patch.multiple(run.skill, speak_dialog=speak, _display_alert=Mock()):
        run.skill.handle_change_repeat(Message(
            "change_repeat.intent", {"utterance": f"change my {noun} to repeat every {repeat}",
                                     "lang": "en-US"}, {"lang": "en-US"}))
    assert speak.call_args[0][0] == dialog
    assert [run.rings_by(_march(day, 7, 0, 1)) for day in (5, 6, 7, 8)] == rings


def test_the_end_of_an_event_is_not_the_end_of_its_repeat(run):
    run.add(_march(5, 15), AlertType.EVENT, until=_march(5, 17))
    with patch.multiple(run.skill, speak_dialog=Mock(), _display_alert=Mock()):
        run.skill.handle_change_repeat(Message(
            "change_repeat.intent", {"utterance": "change my event to repeat every friday",
                                     "lang": "en-US"}, {"lang": "en-US"}))
    alert, = run.manager.pending_alerts.values()
    assert _rings(alert, 3) == [(6, 15), (13, 15), (20, 15)]


@pytest.mark.xfail(strict=True, reason="a change of the repeat is read wrong (#642)")
@pytest.mark.parametrize("lang, utterance, days, rings", [
    ("en-US", "change my alarm from every friday to every monday", {Weekdays.FRI},
     [(9, 7), (16, 7), (23, 7)]),
    ("de-DE", "ändere meinen Alarm von jeden Freitag auf jeden Montag", {Weekdays.FRI},
     [(9, 7), (16, 7), (23, 7)]),
    ("es-ES", "cambia mi alarma de cada viernes a cada lunes", {Weekdays.FRI},
     [(9, 7), (16, 7), (23, 7)]),
    ("en-US", "change my alarm to repeat every friday at 9 am", EVERYDAY,
     [(6, 9), (13, 9), (20, 9)]),
    ("pt-PT", "muda o meu alarme para repetir cada sexta-feira às 9 da manhã", EVERYDAY,
     [(6, 9), (13, 9), (20, 9)]),
    ("sv-SE", "ändra mitt alarm till att upprepas varje fredag", EVERYDAY,
     [(6, 7), (13, 7), (20, 7)]),
])
def test_a_change_that_is_read_wrong(run, lang, utterance, days, rings):
    run.add(_march(6 if days == {Weekdays.FRI} else 5, 7), repeat_days=set(days))
    assert _rings(_change(run, utterance, lang), 3) == rings


@pytest.mark.xfail(strict=True, reason="the time of the snooze is kept (#642)")
def test_a_snoozed_alarm_repeats_at_its_first_time(run):
    ident = run.add(_march(4, 23))
    run.rings_by(_march(4, 23, 0, 1))
    run.manager.snooze_alert(ident, dt.timedelta(minutes=10))
    alert = _change(run, TO_FRIDAYS["en-US"])
    assert alert.expiration == _march(6, 23)
