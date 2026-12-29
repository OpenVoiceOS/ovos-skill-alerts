"""A request that names one clock time cancels the alarm at that time and no other."""
import datetime as dt
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest
import time_machine
from ovos_bus_client.message import Message
from ovos_config.locale import get_default_tz

from ovos_skill_alerts import AlertSkill
from ovos_skill_alerts.util import AlertType
from ovos_skill_alerts.util.alert import Alert
from ovos_skill_alerts.util.alert_manager import alert_time_in_range, is_alert_type
from ovos_skill_alerts.util.parse_utils import parse_timeframe_from_message

STORED = ["06:00", "06:30", "09:00", "10:05", "12:10", "16:00", "18:30", "19:30", "20:15", "22:05"]

ASKS = "pick_multiple_entries"


class _Asked(Exception):
    """The skill asks the user to pick one of these names, and nothing is cancelled yet."""


def _ask_selection(names, numeric):
    raise _Asked(names)


def _left(utterance, lang, now, stored=STORED, full_clock=True, reminders=(), repeat=None):
    """The names that stay after the request, and the dialog that the skill speaks.

    When the skill asks, the names are the ones that it offers.

    :param stored: the alarms, each at its next occurrence: "07:00" or "07:00 gym"
    :param reminders: the same for reminders
    """
    today = dt.datetime(2026, 3, 4, tzinfo=get_default_tz())
    with time_machine.travel(today.replace(hour=now), tick=False), \
            patch("ovos_skill_alerts.util.parse_utils.use_24h_format", return_value=full_clock):
        alerts = {}
        for entry in (*stored, *reminders):
            time, _, name = entry.partition(" ")
            hour, minute = map(int, time.split(":"))
            when = today.replace(hour=hour, minute=minute)
            if (hour, minute) <= (now, 0):
                when += dt.timedelta(days=1)
            alert = Alert.create(
                expiration=when, alert_name=name or f"stored {time}", repeat_frequency=repeat,
                alert_type=AlertType.REMINDER if entry in reminders else AlertType.ALARM)
            alerts[alert.ident] = alert
        skill = SimpleNamespace(
            lang=lang, speak_dialog=Mock(), _cancel_alert=alerts.pop,
            _get_alerts_list=lambda kind, **_: [
                alert for alert in alerts.values() if is_alert_type(alert, kind)],
            alert_manager=SimpleNamespace(get_alerts_in_timeframe=lambda begin, end, kind: [
                alert for alert in alerts.values() if is_alert_type(alert, kind)
                and alert_time_in_range(begin, end, alert.expiration, alert.until)]),
            ask_selection=_ask_selection)
        skill._pick_one_by_name = AlertSkill._pick_one_by_name.__get__(skill)
        skill._resolve_requested_alert = AlertSkill._resolve_requested_alert.__get__(skill)
        try:
            AlertSkill.handle_cancel_alert(skill, Message(
                "cancel_alert.intent", {"utterance": utterance, "lang": lang}, {"lang": lang}))
        except _Asked as question:
            assert len(alerts) == len(stored) + len(reminders)
            return [name.removeprefix("stored ") for name in question.args[0]], ASKS
    return [alert.alert_name.removeprefix("stored ") for alert in alerts.values()], \
        skill.speak_dialog.call_args[0][0]


@pytest.mark.parametrize("now", [3, 10, 20])
@pytest.mark.parametrize("full_clock", [True, False])
@pytest.mark.parametrize("lang, utterance, cancelled", [
    ("en-US", "cancel the alarm at half past six in the evening", "18:30"),
    ("en-US", "cancel the alarm at 6:30 am", "06:30"),
    ("en-US", "cancel the 18:30 alarm", "18:30"),
    ("es-ES", "cancela la alarma de las seis y media de la tarde", "18:30"),
    ("es-ES", "cancela la alarma de las ocho y cuarto de la noche", "20:15"),
    ("es-ES", "cancela la alarma de las doce y diez del mediodía", "12:10"),
    ("es-ES", "cancela la alarma de las 18:30", "18:30"),
    ("fr-FR", "annule l'alarme de six heures et demie du soir", "18:30"),
    ("fr-FR", "annule l'alarme de dix heures cinq du soir", "22:05"),
    ("fr-FR", "annule l'alarme de six heures du matin", "06:00"),
    ("fr-FR", "annule l'alarme de 18h30", "18:30"),
    ("ca-ES", "cancel·la l'alarma de les deu i cinc del vespre", "22:05"),
    ("ca-ES", "cancel·la l'alarma de dos quarts de set de la tarda", "18:30"),
    ("ca-ES", "cancel·la l'alarma de les vint-i-dues hores i cinc", "22:05"),
    ("pt-PT", "cancela o alarme das seis e meia da tarde", "18:30"),
    ("pt-PT", "cancela o alarme das dez e cinco da noite", "22:05"),
    ("pt-BR", "cancela o alarme das 18:30", "18:30"),
    ("it-IT", "annulla la sveglia delle dieci e cinque di sera", "22:05"),
    ("it-IT", "annulla la sveglia delle sei e mezza di sera", "18:30"),
    ("it-IT", "annulla la sveglia delle 18:30", "18:30"),
    ("gl-ES", "cancela a alarma das seis e media da tarde", "18:30"),
    ("gl-ES", "cancela a alarma das 18:30", "18:30"),
    ("pl-PL", "anuluj alarm o wpół do siódmej wieczorem", "18:30"),
    ("pl-PL", "anuluj alarm na 18:30", "18:30"),
    ("de-DE", "lösche den Wecker um halb sieben abends", "18:30"),
    ("de-DE", "lösche den Wecker um fünf nach zehn abends", "22:05"),
    ("de-DE", "lösche den Wecker um 18:30 Uhr", "18:30"),
    ("da-DK", "slet alarmen klokken 18:30", "18:30"),
    ("nb-NO", "avbryt alarmen klokken 18:30", "18:30"),
])
def test_only_the_alarm_at_the_time_is_cancelled(lang, utterance, cancelled, full_clock, now):
    left, dialog = _left(utterance, lang, now, full_clock=full_clock)
    assert left == [time for time in STORED if time != cancelled]
    assert dialog == "confirm_cancel_alert"

    others = [time for time in STORED if time != cancelled]
    for stored in (others, ["09:00"]):
        assert _left(utterance, lang, now, stored, full_clock=full_clock) == \
            (stored, "error_nothing_to_cancel")


@pytest.mark.parametrize("now", [3, 10, 20])
@pytest.mark.parametrize("full_clock", [True, False])
@pytest.mark.parametrize("lang, utterance", [
    ("en-US", "cancel the alarm at half past six"),
    ("es-ES", "cancela la alarma de las seis y media"),
    ("pt-PT", "cancela o alarme das seis e meia"),
    ("it-IT", "annulla la sveglia delle sei e mezza"),
    ("de-DE", "lösche den Wecker um halb sieben"),
    ("nl-NL", "annuleer de wekker van half zeven"),
    ("da-DK", "slet alarmen klokken halv syv"),
    ("sv-SE", "ta bort larmet klockan halv sju"),
    ("nb-NO", "slett alarmen klokken halv sju"),
])
def test_an_open_half_of_the_day(lang, utterance, full_clock, now):
    assert _left(utterance, lang, now, ["06:30", "09:00", "18:30"], full_clock) == \
        (["06:30", "18:30"], ASKS)
    for only in ("06:30", "18:30"):
        assert _left(utterance, lang, now, [only, "09:00"], full_clock) == \
            (["09:00"], "confirm_cancel_alert")


@pytest.mark.parametrize("now", [3, 10, 14, 23])
@pytest.mark.parametrize("full_clock", [True, False])
@pytest.mark.parametrize("lang, utterance", [
    ("en-US", "delete the alarm at 7 called gym"),
    ("en-US", "cancel the gym alarm at 7"),
    ("en-US", "cancel my 7 o'clock gym alarm"),
    ("de-DE", "lösche den gym Wecker um sieben"),
    ("es-ES", "cancela la alarma gym de las siete"),
    ("ca-ES", "cancel·la l'alarma gym de les set"),
    ("sv-SE", "ta bort larmet gym klockan sju"),
    ("da-DK", "slet alarmen gym klokken syv"),
    ("nb-NO", "slett alarmen gym klokken sju"),
    ("nl-NL", "verwijder de gym wekker van zeven uur"),
])
def test_a_name_in_the_request_leaves_the_other_names(lang, utterance, full_clock, now):
    assert _left(utterance, lang, now, ["07:00 gym", "19:00 dinner"], full_clock) == \
        (["dinner"], "confirm_cancel_alert")
    at_eight = ["08:00 gym", "19:00 dinner"]
    assert _left(utterance, lang, now, at_eight, full_clock) == \
        (["gym", "dinner"], "error_nothing_to_cancel")


@pytest.mark.parametrize("now", [3, 10])
@pytest.mark.parametrize("utterance, stays", [
    ("cancel the work alarm at 7", ["homework", "pills"]),
    ("cancel the homework alarm at 7", ["work", "pills"]),
])
def test_a_name_is_whole_words_and_the_alarm_can_repeat(utterance, stays, now):
    stored = ["07:00 work", "07:00 homework", "19:00 pills"]
    assert _left(utterance, "en-US", now, stored, repeat=dt.timedelta(days=1)) == \
        (stays, "confirm_cancel_alert")


def test_the_clock_of_a_name_is_not_the_time_of_the_request():
    assert _left("cancel the 8 am meds alarm at 7 am", "en-US", 3, ["07:00 8 am meds", "08:00"]) == \
        (["08:00"], "confirm_cancel_alert")


@pytest.mark.parametrize("lang, utterance", [
    ("sv-SE", "avbryt larmet klockan nio fyrtiofem"),
    ("nl-NL", "annuleer het alarm van negen uur vijfenveertig"),
    ("fr-FR", "annule l'alarme de midi quarante"),
    ("da-DK", "slet alarmen klokken fem over halv fem om eftermiddagen"),
    ("cs-CZ", "zruš budík na čtyři nula pět v noci"),
    ("pl-PL", "anuluj alarm na dziesiąta dwadzieścia pięć wieczorem"),
    ("pl-PL", "anuluj alarm na za pięć dwunasta rano"),
    ("ca-ES", "cancel·la l'alarma de les nou en punt de la nit"),
])
@pytest.mark.parametrize("now", [3, 10])
def test_a_time_that_is_read_in_part_cancels_no_other_alarm(lang, utterance, now):
    # 19:30 is the middle of the Polish evening
    stored = ["00:00", "05:00", "09:00", "12:00", "16:30", "19:30", "21:00"]
    assert _left(utterance, lang, now, stored) == (stored, "error_nothing_to_cancel")
    assert _left(utterance, lang, now, ["09:45"]) == ([], "confirm_cancel_alert")


@pytest.mark.parametrize("lang, utterance, time", [
    pytest.param(lang, utterance, time, marks=pytest.mark.xfail(
        strict=True, reason=f"the time is read wrong: TigreGotico/chronologia#{issue}"))
    for lang, utterance, time, issue in [
        ("en-US", "cancel the quarter to twelve a.m. alarm", "11:45", 2417),
        ("nl-NL", "annuleer het alarm van tien voor twaalf 's avonds", "23:50", 2417),
        ("de-DE", "lösche den Wecker um halb zwölf morgens", "11:30", 2417),
        ("da-DK", "slet alarmen klokken halv tolv om morgenen", "11:30", 2417),
        ("sv-SE", "avbryt larmet klockan fem i tolv på morgonen", "11:55", 2417),
        ("ru-RU", "отмени будильник на без четверти двенадцать утра", "11:45", 2417),
        ("sv-SE", "avbryt larmet klockan tjugo minuter över åtta på morgonen", "08:20", 1839),
        ("it-IT", "annulla la sveglia delle otto e tre quarti della mattina", "08:45", 2419),
    ]
])
def test_a_time_that_is_read_wrong(lang, utterance, time):
    assert _left(utterance, lang, 10, [time]) == ([], "confirm_cancel_alert")


def test_the_name_finds_an_alarm_when_the_time_is_unsure():
    assert _left("cancel the alarm stored 09:00 at 7 am or 8 am", "en-US", 3) == \
        ([time for time in STORED if time != "09:00"], "confirm_cancel_alert")


@pytest.mark.parametrize("lang, utterance", [
    ("en-US", "cancel the 7 am alarm tomorrow"),
    ("en-US", "cancel tomorrow's alarm at 7 am"),
    ("de-DE", "lösche den 7 Uhr Wecker am Montag"),
    ("fr-FR", "annule l'alarme de demain à sept heures"),
])
def test_a_day_next_to_the_time_cancels_no_other_alarm(lang, utterance):
    assert _left(utterance, lang, 3, ["06:00", "07:00", "09:00"]) == \
        (["06:00", "09:00"], "confirm_cancel_alert")


@pytest.mark.parametrize("lang, utterance, cancelled", [
    ("en-US", "cancel the alarms between 6:30 and 7:15 pm", ["18:30"]),
    ("en-US", "cancel the alarms between half past six and eight pm", ["18:30", "19:30"]),
    ("da-DK", "slet alarmerne mellem halv syv og otte om aftenen", ["18:30", "19:30"]),
    ("sv-SE", "avbryt alarm mellan halv sju och åtta på kvällen", ["18:30", "19:30"]),
    ("de-DE", "lösche die Wecker zwischen halb sieben und acht Uhr abends", ["18:30", "19:30"]),
    ("ca-ES", "cancel·la les alarmes entre dos quarts de set i les vuit del vespre", ["18:30", "19:30"]),
    ("cs-CZ", "zruš budíky mezi půl sedmou a osmou večer", ["18:30", "19:30"]),
    ("nb-NO", "avbryt alarmene mellom 18:30 og 19:15", ["18:30"]),
    ("nl-NL", "annuleer de wekkers tussen 18:30 en 19:15", ["18:30"]),
    ("es-ES", "cancela las alarmas entre las 18:30 y las 19:15", ["18:30"]),
    ("pt-PT", "cancela os alarmes entre as 18:30 e as 19:15", ["18:30"]),
    ("it-IT", "annulla le sveglie tra le 18:30 e le 19:15", ["18:30"]),
    ("gl-ES", "cancela as alarmas entre as 18:30 e as 19:15", ["18:30"]),
    ("ru-RU", "отмени будильники между 18:30 и 19:15", ["18:30"]),
])
def test_a_range_cancels_each_alarm_in_it(lang, utterance, cancelled):
    assert _left(utterance, lang, 10) == (
        [time for time in STORED if time not in cancelled], "confirm_cancel_timeframe")


@pytest.mark.parametrize("utterance", [
    "what alarms do i have between 6:30 and 7:15 pm",
    "cancel the reminders between 6:30 and 7:15 pm",
])
def test_a_range_of_a_list_and_of_reminders(utterance):
    today = dt.datetime(2026, 3, 4, 10, tzinfo=get_default_tz())
    with time_machine.travel(today, tick=False):
        assert parse_timeframe_from_message(Message("", {"utterance": utterance, "lang": "en-US"})) == \
            (today.replace(hour=18, minute=30), today.replace(hour=19, minute=15))


@pytest.mark.parametrize("lang, utterance", [
    ("en-US", "cancel the reminder about the alarm"),
    ("da-DK", "slet påmindelsen om alarmen"),
    ("nb-NO", "slett påminnelsen om alarmen"),
])
def test_a_reminder_about_an_alarm_is_a_reminder(lang, utterance):
    assert _left(utterance, lang, 10, ["07:00"], reminders=["19:00 tablets"]) == \
        (["07:00"], "confirm_cancel_alert")


def test_from_now_until_a_time_is_no_single_time():
    assert _left("cancel the alarms from now until 9 am", "en-US", 3) == \
        (STORED, "error_nothing_to_cancel")


@pytest.mark.parametrize("lang, utterance", [
    ("en-US", "cancel my alarms for today and tomorrow"),
    ("es-ES", "cancela las alarmas de hoy y mañana"),
    ("de-DE", "lösche die Wecker für heute und morgen"),
])
def test_two_days_cancel_each_alarm_in_them(lang, utterance):
    assert _left(utterance, lang, 10) == ([], "confirm_cancel_timeframe")


@pytest.mark.parametrize("lang, utterance", [
    ("en-US", "cancel my alarms for tomorrow"),
    ("de-DE", "lösche die Wecker für morgen"),
])
def test_a_day_cancels_each_alarm_in_it(lang, utterance):
    assert _left(utterance, lang, 9) == (
        [time for time in STORED if time not in ("06:00", "06:30", "09:00")], "confirm_cancel_timeframe")


@pytest.mark.parametrize("lang, utterance", [
    ("en-US", "cancel the alarm now"),
    ("en-US", "cancel the alarm in two hours"),
    ("en-US", "cancel the alarm in half an hour"),
    ("en-US", "cancel the alarm in 45 minutes"),
    ("fr-FR", "annule l'alarme dans six heures"),
    ("es-ES", "cancela la alarma ahora"),
    ("de-DE", "lösche den Wecker jetzt"),
    ("en-US", "cancel the alarm"),
])
def test_words_that_name_no_clock_time_cancel_the_only_alarm(lang, utterance):
    assert _left(utterance, lang, 10, ["09:00"]) == ([], "confirm_cancel_alert")
