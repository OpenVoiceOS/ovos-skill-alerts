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
from ovos_skill_alerts.util.alert_manager import alert_time_in_range

STORED = ["06:00", "06:30", "09:00", "10:05", "12:10", "16:00", "18:30", "19:30", "20:15", "22:05"]


def _left(utterance, lang, now, stored=STORED, full_clock=True):
    """The times that stay after the request, and the dialog that the skill speaks.

    :param stored: the alarm times, each at its next occurrence
    """
    today = dt.datetime(2026, 3, 4, tzinfo=get_default_tz())
    with time_machine.travel(today.replace(hour=now), tick=False), \
            patch("ovos_skill_alerts.util.parse_utils.use_24h_format", return_value=full_clock):
        alerts = {}
        for time in stored:
            hour, minute = map(int, time.split(":"))
            when = today.replace(hour=hour, minute=minute)
            if (hour, minute) <= (now, 0):
                when += dt.timedelta(days=1)
            alert = Alert.create(expiration=when, alert_name=f"stored {time}", alert_type=AlertType.ALARM)
            alerts[alert.ident] = alert
        skill = SimpleNamespace(
            lang=lang, speak_dialog=Mock(), _cancel_alert=alerts.pop,
            _get_alerts_list=lambda *args, **kwargs: list(alerts.values()),
            alert_manager=SimpleNamespace(get_alerts_in_timeframe=lambda begin, end, _: [
                alert for alert in alerts.values()
                if alert_time_in_range(begin, end, alert.expiration, alert.until)]))
        skill._pick_one_by_name = lambda found, dialog="": found[0] if len(found) == 1 else None
        skill._resolve_requested_alert = AlertSkill._resolve_requested_alert.__get__(skill)
        AlertSkill.handle_cancel_alert(skill, Message(
            "cancel_alert.intent", {"utterance": utterance, "lang": lang}, {"lang": lang}))
    return [alert.alert_name.split()[1] for alert in alerts.values()], skill.speak_dialog.call_args[0][0]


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
@pytest.mark.parametrize("lang, utterance", [
    ("en-US", "cancel the alarm at half past six"),
    ("es-ES", "cancela la alarma de las seis y media"),
    ("pt-PT", "cancela o alarme das seis e meia"),
])
def test_an_open_half_of_the_day(lang, utterance, now):
    # at 10:00 the next half past six is in the evening
    next_one, other = ("18:30", "06:30") if now == 10 else ("06:30", "18:30")
    stored = ["06:30", "09:00", "18:30"]
    assert _left(utterance, lang, now, stored)[0] == ["09:00", "18:30"]
    assert _left(utterance, lang, now, stored, full_clock=False)[0] == \
        [time for time in stored if time != next_one]
    for full_clock in (True, False):
        assert _left(utterance, lang, now, ["09:00", other], full_clock) == \
            (["09:00"], "confirm_cancel_alert")


@pytest.mark.parametrize("now", [3, 10, 20])
@pytest.mark.parametrize("lang, utterance, time, other", [
    ("ca-ES", "cancel·la l'alarma de les dotze", "12:00", "00:00"),
    ("ca-ES", "cancel·la l'alarma de les dotze en punt del migdia", "12:00", "00:00"),
    ("it-IT", "annulla la sveglia delle zero sei e trenta", "06:30", "18:30"),
])
def test_the_24_hour_clock_names_the_time_before_13(lang, utterance, time, other, now):
    assert _left(utterance, lang, now, [time, other]) == ([other], "confirm_cancel_alert")


@pytest.mark.parametrize("lang, utterance", [
    ("sv-SE", "avbryt larmet klockan nio fyrtiofem"),
    ("nl-NL", "annuleer het alarm van negen uur vijfenveertig"),
    ("fr-FR", "annule l'alarme de midi quarante"),
    ("da-DK", "slet alarmen klokken fem over halv fem om eftermiddagen"),
    ("cs-CZ", "zruš budík na čtyři nula pět v noci"),
    ("pl-PL", "anuluj alarm na dziesiąta dwadzieścia pięć wieczorem"),
    ("pl-PL", "anuluj alarm na za pięć dwunasta rano"),
])
@pytest.mark.parametrize("now", [3, 10])
def test_a_time_that_is_read_in_part_cancels_no_other_alarm(lang, utterance, now):
    # 19:30 is the middle of the Polish evening
    stored = ["00:00", "05:00", "09:00", "12:00", "16:30", "19:30", "21:00"]
    assert _left(utterance, lang, now, stored) == (stored, "error_nothing_to_cancel")
    assert _left(utterance, lang, now, ["09:45"]) == ([], "confirm_cancel_alert")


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


@pytest.mark.parametrize("lang, utterance", [
    ("en-US", "cancel the alarms between six and eight in the evening"),
    ("es-ES", "cancela las alarmas entre las seis y las ocho de la tarde"),
    ("fr-FR", "annule les alarmes entre six heures et huit heures du soir"),
    ("ca-ES", "cancel·la les alarmes entre les sis i les vuit de la tarda"),
    ("pt-PT", "cancela os alarmes entre as seis e as oito da tarde"),
    ("it-IT", "annulla le sveglie tra le sei e le otto di sera"),
    ("gl-ES", "cancela as alarmas entre as seis e as oito da tarde"),
    ("pl-PL", "anuluj alarmy między szóstą a ósmą wieczorem"),
    ("de-DE", "lösche die Wecker zwischen sechs und acht Uhr abends"),
])
@pytest.mark.parametrize("now", [3, 10, 20])
def test_a_range_cancels_each_alarm_in_it(lang, utterance, now):
    assert _left(utterance, lang, now) == (
        [time for time in STORED if time not in ("18:30", "19:30")], "confirm_cancel_timeframe")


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
