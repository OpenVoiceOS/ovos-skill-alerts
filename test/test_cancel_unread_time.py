"""A request with a clock time that the skill does not read never cancels another alert.

The real skill, its storage and its scheduler run together. The clock stands at
Wednesday 4 March 2026, 10:00. An alarm today at 16:00 lies outside each time
that a request names here.
"""
import datetime as dt
from unittest.mock import Mock, patch

import pytest
import time_machine
from ovos_bus_client.message import Message
from chronologia import extract_timespans
from ovos_config.locale import get_default_tz
from test_move_to_a_past_time import Run

from ovos_skill_alerts.util import AlertType
from ovos_skill_alerts.util.alert import Alert
from ovos_skill_alerts.util.parse_utils import get_default_alert_name

NOW = dt.datetime(2026, 3, 4, 10, tzinfo=get_default_tz())
KEPT, CANCELLED = (True, "error_nothing_to_cancel"), (False, "confirm_cancel_alert")


@pytest.fixture(scope="module")
def run(tmp_path_factory):
    with time_machine.travel(NOW, tick=False) as clock:
        run = Run(tmp_path_factory.mktemp("skill"), clock)
        yield run
        run.skill.shutdown()
        run.skill.default_shutdown()


def _cancel(run, lang, utterance, at, kind=AlertType.ALARM, name="gym"):
    """Whether the only alert, at the next ``at``, stays, and what the skill says."""
    hour, minute = map(int, at.split(":"))
    when = NOW.replace(hour=hour, minute=minute)
    ident = run.manager.add_alert(Alert.create(
        expiration=when if when > NOW else when + dt.timedelta(days=1),
        alert_name=name, alert_type=kind))
    speak = Mock()
    with patch.object(run.skill, "speak_dialog", speak):
        run.skill.handle_cancel_alert(Message(
            "cancel_alert.intent", {"utterance": utterance, "lang": lang}, {"lang": lang}))
    speak.assert_called_once()
    stays = ident in run.manager.pending_alerts
    if stays:
        run.manager.rm_alert(ident)
    return stays, speak.call_args[0][0]


@pytest.mark.parametrize("lang, utterance", [
    # a bound
    ("en-US", "cancel the alarms before 9 am"),
    ("en-US", "cancel everything after 7 pm"),
    ("en-US", "cancel the alarms until 9 am"),
    ("en-US", "cancel the alarms before 7"),
    ("de-DE", "lösche die Wecker vor 9 Uhr morgens"),
    ("de-DE", "lösche die Wecker nach 19 Uhr"),
    ("de-DE", "lösche die Wecker bis 9 Uhr"),
    ("fr-FR", "annule les alarmes avant neuf heures"),
    ("fr-FR", "annule les alarmes après dix-neuf heures"),
    ("es-ES", "cancela las alarmas antes de las 9 de la mañana"),
    ("es-ES", "cancela las alarmas después de las 19:00"),
    ("it-IT", "annulla le sveglie prima delle 9"),
    ("it-IT", "annulla le sveglie dopo le 19:00"),
    ("pt-PT", "cancela os alarmes antes das 9 da manhã"),
    ("pt-PT", "cancela os alarmes depois das 19:00"),
    ("nl-NL", "annuleer de wekkers voor negen uur 's ochtends"),
    ("nl-NL", "annuleer de wekkers na zeven uur 's avonds"),
    ("da-DK", "slet alarmerne før klokken 9"),
    ("da-DK", "slet alarmerne efter klokken 19"),
    ("sv-SE", "avbryt larmen före klockan 9"),
    ("sv-SE", "avbryt alarm efter klockan 19:00"),
    # read in part, or not at all
    ("en-US", "cancel the alarm at 945 am"),
    ("en-US", "cancel the alarm at 7:75"),
    ("de-DE", "lösche den Wecker um drei viertel zehn"),
    ("fr-FR", "annule l'alarme de midi quarante"),
    ("nl-NL", "annuleer het alarm van negen uur vijfenveertig"),
    ("da-DK", "slet alarmen klokken ni femogfyrre"),
    ("sv-SE", "avbryt larmet klockan nio fyrtiofem"),
    ("sv-SE", "avbryt larmet klockan tjugo minuter över åtta på morgonen"),
    ("cs-CZ", "zruš budík na čtyři nula pět v noci"),
    ("pl-PL", "anuluj alarm na dziesiąta dwadzieścia pięć wieczorem"),
    # a range with no word for "between"
    ("cs-CZ", "zruš budíky od půl sedmé do osmi večer"),
])
def test_a_time_that_is_not_read_cancels_nothing(run, lang, utterance):
    assert _cancel(run, lang, utterance, "16:00") == KEPT


@pytest.mark.parametrize("lang, utterance", [
    ("en-US", "cancel the alarm at 7 am and the one at 9 am"),
    ("de-DE", "lösche den Wecker um 7 Uhr und den um 9 Uhr"),
    ("fr-FR", "annule l'alarme de 7 heures et celle de 9 heures"),
    ("es-ES", "cancela la alarma de las 7 y la de las 9"),
    ("it-IT", "annulla la sveglia delle 7 e quella delle 9"),
    ("pt-PT", "cancela o alarme das 7 e o das 9"),
    ("nl-NL", "annuleer de wekker van 7 uur en die van 9 uur"),
    ("da-DK", "slet alarmen klokken 7 og den klokken 9"),
    ("sv-SE", "avbryt larmet klockan 7 och det klockan 9"),
])
def test_two_times_cancel_no_alarm_at_a_third_one(run, lang, utterance):
    assert _cancel(run, lang, utterance, "16:00")[0]


@pytest.mark.parametrize("lang, utterance, bound", [
    ("en-US", "cancel the alarms before 9 am", "09:00"),
    ("en-US", "cancel everything after 7 pm", "19:00"),
    ("en-US", "cancel all alarms except the one at 7 am", "07:00"),
    ("de-DE", "lösche die Wecker vor 9 Uhr morgens", "09:00"),
    ("fr-FR", "annule les alarmes avant neuf heures", "19:00"),
    ("fr-FR", "annule les alarmes jusqu'à neuf heures", "09:00"),
    ("es-ES", "cancela las alarmas después de las 19:00", "19:00"),
])
def test_a_bound_cancels_none_of_several_alarms(run, lang, utterance, bound):
    other = run.manager.add_alert(Alert.create(
        expiration=NOW + dt.timedelta(hours=6), alert_name="swim", alert_type=AlertType.ALARM))
    result = _cancel(run, lang, utterance, bound)
    other_stays = other in run.manager.pending_alerts
    if other_stays:
        run.manager.rm_alert(other)
    assert (result, other_stays) == (KEPT, True)


@pytest.mark.parametrize("utterance, name", [
    ("cancel the before school alarm at 7 am", "before school"),
    ("cancel the alarm for route 66", "route 66"),
    ("cancel the alarm for apartment 9", "apartment"),
    ("cancel the 7 am or 9 am alarm", "7 am or 9 am"),
])
def test_the_name_of_the_alarm_is_no_other_time(run, utterance, name):
    assert _cancel(run, "en-US", utterance, "07:00", name=name) == CANCELLED


@pytest.mark.parametrize("lang, utterance", [
    ("en-US", "cancel the alarm at 7 am"),
    ("de-DE", "lösche den Wecker um 7 Uhr morgens"),
    ("fr-FR", "annule l'alarme de sept heures du matin"),
    ("es-ES", "cancela la alarma de las siete de la mañana"),
    ("it-IT", "annulla la sveglia delle sette di mattina"),
    ("pt-PT", "cancela o alarme das sete da manhã"),
    ("nl-NL", "annuleer de wekker van zeven uur 's ochtends"),
    ("da-DK", "slet alarmen klokken syv om morgenen"),
    ("sv-SE", "avbryt larmet klockan sju på morgonen"),
    # a part of the day that the clock does not need
    ("en-US", "cancel the good night alarm at 7 am"),
])
def test_only_the_alarm_at_the_named_time_is_cancelled(run, lang, utterance):
    assert _cancel(run, lang, utterance, "07:00") == CANCELLED
    assert _cancel(run, lang, utterance, "16:00") == KEPT


def _stay(run, lang, utterance, *times, kind=AlertType.ALARM, name="gym", length=None):
    """The times (day, hour, minute) of the alerts that stay. No question gets
    an answer. With no ``name``, each alert has its default name."""
    starts = {time: dt.datetime(2026, 3, *time, tzinfo=NOW.tzinfo) for time in times}
    stored = {run.manager.add_alert(Alert.create(
        expiration=start, until=length and start + length, alert_type=kind,
        alert_name=name or get_default_alert_name(start, kind, now_time=NOW, lang=lang),
        lang=lang)): time for time, start in starts.items()}
    with patch.multiple(run.skill, speak_dialog=Mock(), speak=Mock(),
                        get_response=Mock(return_value=None)):
        run.skill.handle_cancel_alert(Message(
            "cancel_alert.intent", {"utterance": utterance, "lang": lang}, {"lang": lang}))
    left = [ident for ident in stored if ident in run.manager.pending_alerts]
    for ident in left:
        run.manager.rm_alert(ident)
    return [stored[ident] for ident in left]


SURELY_AN_HOUR = [
    ("ca-ES", "cancel·la l'alarma de les 7"),
    ("da-DK", "slet alarmen klokken 7"),
    ("en-US", "cancel the alarm for 7"),
    ("es-CO", "cancela la alarma de las 7"),
    ("es-ES", "cancela la alarma de las 7"),
    ("fa-IR", "زنگ ساعت ۷ را لغو کن"),
    ("fi-FI", "peruuta herätys kello 7"),
    ("hu-HU", "töröld az ébresztőt 7 órakor"),
    ("nb-NO", "avbryt alarmen klokken 7"),
    ("ru-RU", "отмени будильник на 7"),
    ("sv-FI", "avbryt larmet klockan 7"),
    ("sv-SE", "avbryt larmet klockan 7"),
]
# an hour or a day, "for" or "before"
TWO_SENSES = [
    ("cs-CZ", "zruš budík na 7"),
    ("cs-CZ", "zruš budík na 7."),
    ("de-DE", "lösche den Wecker von 7"),
    ("de-DE", "lösche den Wecker am siebten"),
    ("en-US", "cancel the alarm for the seventh"),
    ("es-ES", "cancela la alarma del 7"),
    ("fr-FR", "annule l'alarme de 7"),
    ("fr-FR", "annule l'alarme de 7."),
    ("fr-FR", "annule l'alarme du 7"),
    ("gl-ES", "cancela a alarma das 7"),
    ("it-IT", "annulla la sveglia delle 7"),
    ("it-IT", "annulla la sveglia delle 7."),
    ("it-IT", "annulla la sveglia delle sette."),
    ("it-IT", "annulla la sveglia del 7"),
    ("it-IT", "annulla la sveglia per il 7"),
    ("kab", "sefsex aneblag n 7"),
    ("nb-NO", "avbryt alarmene til klokken 7"),
    ("nl-NL", "annuleer de wekker van 7"),
    ("nl-NL", "annuleer de wekker van 7."),
    ("nl-NL", "annuleer de wekker voor 7 uur"),
    ("nl-NL", "annuleer de wekkers voor zeven uur"),
    ("nl-NL", "annuleer alle wekkers voor 7 uur"),
    ("pl-PL", "anuluj alarm na 7"),
    ("pl-PL", "anuluj alarm na 7."),
    ("pt-BR", "cancela o alarme das 7"),
    ("pt-PT", "cancela o alarme das sete"),
    ("pt-PT", "cancela o alarme das 7."),
    ("sv-SE", "avbryt larmet den 7"),
    ("sv-SE", "avbryt larmet till sju"),
    ("sv-SE", "avbryt larmen till klockan 7"),
]
MORNING, AFTERNOON, EVENING = (5, 7), (4, 16), (4, 19)


@pytest.mark.parametrize("lang, utterance", SURELY_AN_HOUR + TWO_SENSES + [
    pytest.param("eu-ES", "ezabatu 7etako alarma", marks=pytest.mark.xfail(
        strict=True, reason="a number inside a word is no hour (#595)")),
])
def test_an_hour_in_either_half_of_the_day_cancels_the_only_alarm(run, lang, utterance):
    assert _stay(run, lang, utterance, MORNING) == []
    assert _stay(run, lang, utterance, EVENING) == []
    assert _stay(run, lang, utterance, AFTERNOON) == [AFTERNOON]


@pytest.mark.parametrize("lang, utterance", SURELY_AN_HOUR)
def test_an_hour_picks_one_of_several_alarms(run, lang, utterance):
    assert _stay(run, lang, utterance, MORNING, AFTERNOON) == [AFTERNOON]
    assert _stay(run, lang, utterance, MORNING, EVENING) == [MORNING, EVENING]


@pytest.mark.parametrize("lang, utterance", TWO_SENSES)
@pytest.mark.parametrize("times", [
    [(5, 7), (7, 9)],
    [(4, 16), (7, 9)],
    [(5, 7), (9, 9)],
    [(5, 6), (5, 7)],
    [(4, 16), (5, 7), (7, 9)],
    [(5, 6), (5, 7), (5, 8)],
])
def test_two_senses_cancel_none_of_several_alarms(run, lang, utterance, times):
    assert _stay(run, lang, utterance, *times) == times


@pytest.mark.parametrize("lang, utterance", [
    ("nl-NL", "annuleer de wekkers voor negen uur"),
    ("nl-NL", "annuleer alle wekkers voor 9 uur"),
    ("sv-SE", "avbryt larmen till klockan 9"),
    ("sv-SE", "avbryt larmen fram till klockan 9"),
    ("sv-FI", "avbryt larmen fram till klockan 9"),
    ("nb-NO", "avbryt alarmene til klokken 9"),
    ("nb-NO", "avbryt alarmene frem til klokken 9"),
])
def test_until_nine_keeps_the_alarm_at_nine(run, lang, utterance):
    assert _stay(run, lang, utterance, (5, 8), (5, 9)) == [(5, 8), (5, 9)]
    assert _stay(run, lang, utterance, (5, 7), (5, 8), (5, 9)) == [(5, 7), (5, 8), (5, 9)]
    if " fram " in utterance or " frem " in utterance:
        assert _stay(run, lang, utterance, (5, 9)) == [(5, 9)]


@pytest.mark.parametrize("lang, utterance", [
    ("de-DE", "lösche den Wecker am siebten"),
    ("fr-FR", "annule l'alarme du 7"),
    ("it-IT", "annulla la sveglia delle 7."),
])
def test_a_number_alone_picks_none_of_several_alarms(run, lang, utterance):
    for times in ([(7, 7), (4, 16)], [(7, 7), (4, 16), (9, 9)]):
        assert _stay(run, lang, utterance, *times) == times
        assert _stay(run, lang, utterance, *times, name=None) == times


@pytest.mark.parametrize("times", [
    [(5, 7)], [(4, 16)], [(5, 7), (7, 9)], [(4, 16), (7, 9)], [(5, 6), (5, 7), (5, 8)]])
def test_polish_seventh_hour(run, times):
    """Some versions of chronologia read "na siódmą" as seven o'clock. It is then a
    clock time, and else a number that picks none of several alarms."""
    is_clock = bool(extract_timespans("na siódmą", "pl"))
    assert _stay(run, "pl-PL", "anuluj alarm na siódmą", *times) == [
        time for time in times if time != (5, 7) or len(times) > 1 and not is_clock]


@pytest.mark.parametrize("lang, utterance", [
    ("en-US", "cancel the 7 am one"),
    ("en-US", "cancel the one at 7 am"),
    ("en-US", "cancel my first alarm at 7 am"),
    ("en-US", "cancel the 7 am alarm for my 2 kids"),
    ("en-US", "cancel the 7 am alarm in bedroom 2"),
    ("de-DE", "lösche den ersten Wecker um 7 Uhr"),
])
def test_a_number_that_is_no_part_of_the_time(run, lang, utterance):
    assert _stay(run, lang, utterance, (5, 7), (5, 9)) == [(5, 9)]
    assert _stay(run, lang, utterance, (5, 7)) == []
    assert _stay(run, lang, utterance, (5, 9)) == [(5, 9)]


@pytest.mark.parametrize("lang, utterance", [
    ("nl-NL", "annuleer de wekker van zeven uur één"),
    ("sv-SE", "avbryt larmet klockan sju ett"),
    ("da-DK", "slet alarmen klokken syv en"),
    ("nb-NO", "avbryt alarmen klokken sju en"),
])
def test_a_one_behind_the_hour_is_a_minute(run, lang, utterance):
    assert _stay(run, lang, utterance, (5, 7), (5, 9)) == [(5, 7), (5, 9)]


@pytest.mark.parametrize("lang, utterance", [
    ("en-US", "cancel the 7 am alarm after all"),
    ("en-US", "cancel the 7 am alarm and thank you"),
    ("en-US", "stop the music and cancel the 7 am alarm"),
    ("en-US", "cancel the 7 am alarm and the milk reminder"),
    ("en-US", "cancel the 7 am alarm before i forget"),
    ("de-DE", "sei so gut und lösche den Wecker um 7 Uhr"),
    ("it-IT", "annulla la sveglia delle sette di mattina e grazie"),
    ("pt-PT", "cancela o alarme das sete da manhã e obrigado"),
])
def test_a_joining_word_apart_from_the_time_changes_nothing(run, lang, utterance):
    assert _stay(run, lang, utterance, (5, 7), (5, 9)) == [(5, 9)]
    assert _stay(run, lang, utterance, (5, 7)) == []
    assert _stay(run, lang, utterance, (5, 9)) == [(5, 9)]


@pytest.mark.parametrize("lang, utterance", [
    ("nl-NL", "verwijder alle wekkers op die van 7 uur na"),
    ("fi-FI", "poista herätykset kello 7 jälkeen"),
])
def test_a_bound_behind_its_time_cancels_none_of_several_alarms(run, lang, utterance):
    times = [(5, 7), (5, 9)]
    assert _stay(run, lang, utterance, *times) == times


@pytest.mark.parametrize("lang, utterance", [
    ("en-US", "cancel the alarms between breakfast and my alarm at 7"),
    ("da-DK", "slet alle alarmer efter cirka klokken 7"),
    ("da-DK", "slet alle alarmer efter min alarm klokken 7"),
    ("da-DK", "slet alle alarmer før alarmen klokken 7"),
    ("da-DK", "slet alle alarmer før min alarm klokken 7"),
    ("de-DE", "lösche alle Wecker vor meinem Wecker um 7"),
    ("en-US", "cancel all alarms after my 7 o'clock alarm"),
    ("en-US", "cancel all the alarms after my alarm at 7"),
    ("en-US", "cancel everything before my 7 o'clock alarm"),
    ("en-US", "cancel the alarm after the gym alarm at 7"),
    ("en-US", "cancel the alarm before my alarm at 7"),
    ("en-US", "cancel the alarm before work at 7"),
    ("en-US", "cancel the alarms after the school alarm at 7"),
    ("en-US", "cancel the alarms before breakfast at 7"),
    ("en-US", "cancel the alarms before my 7 o'clock alarm"),
    ("en-US", "cancel the alarms before my first alarm at 7"),
    ("en-US", "cancel the alarms before roughly 7 o'clock"),
    ("es-ES", "cancela la alarma antes de mi alarma de las 7"),
    ("es-ES", "cancela las alarmas de las 7 y antes"),
    ("es-ES", "cancela las alarmas de las 7 y después"),
    ("es-ES", "cancela las alarmas después de aproximadamente las 7"),
    ("es-ES", "cancela las alarmas entre el desayuno y las 7"),
    ("es-ES", "cancela las alarmas hasta aproximadamente las 7"),
    ("es-ES", "cancela todas las alarmas antes de mi alarma de las 7"),
    ("es-ES", "cancela todas las alarmas después de mi alarma de las 7"),
    ("fr-FR", "annule l'alarme après l'alarme de 7 heures"),
    ("fr-FR", "annule l'alarme avant mon alarme de 7 heures"),
    ("fr-FR", "annule les alarmes après environ 7 heures"),
    ("fr-FR", "annule les alarmes après mon alarme de 7 heures"),
    ("fr-FR", "annule les alarmes avant l'alarme de 7 heures"),
    ("fr-FR", "annule les alarmes de 7 heures et après"),
    ("fr-FR", "annule les alarmes de 7 heures et avant"),
    ("fr-FR", "annule les alarmes entre le petit déjeuner et 7 heures"),
    ("fr-FR", "annule les alarmes jusqu'à environ 7 heures"),
    ("fr-FR", "annule toutes les alarmes après mon réveil de 7 heures"),
    ("fr-FR", "annule toutes les alarmes avant mon alarme de 7 heures"),
    ("fr-FR", "annule toutes les alarmes avant à peu près 7 heures"),
    ("nl-NL", "annuleer alle alarmen na mijn alarm van zeven uur"),
    ("nl-NL", "annuleer alle wekkers na mijn wekker van 7 uur"),
    ("nl-NL", "annuleer alle wekkers na ongeveer 7 uur"),
    ("nl-NL", "annuleer alle wekkers voor mijn wekker van 7 uur"),
    ("nl-NL", "annuleer de wekker voor mijn wekker van 7 uur"),
    ("nl-NL", "annuleer de wekkers tot ongeveer 7 uur"),
    ("nl-NL", "annuleer de wekkers tussen ontbijt en 7 uur"),
    ("nl-NL", "annuleer de wekkers van 7 uur en daarna"),
    ("nl-NL", "annuleer de wekkers van 7 uur en erna"),
    ("pt-PT", "cancela os alarmes até mais ou menos às 7"),
    ("sv-SE", "avbryt alla larm efter mitt larm klockan 7"),
    ("sv-SE", "avbryt alla larm efter ungefär klockan 7"),
    ("sv-SE", "avbryt alla larm före mitt larm klockan 7"),
    ("sv-SE", "avbryt larmen fram till ungefär klockan 7"),
    ("sv-SE", "avbryt larmen klockan 7 och efter"),
    ("sv-SE", "avbryt larmen klockan 7 och senare"),
    ("sv-SE", "avbryt larmen mellan frukost och klockan 7"),
    ("sv-SE", "avbryt larmet före mitt larm klockan 7"),
])
@pytest.mark.parametrize("times", [[(5, 7), (5, 9)], [(5, 6, 30), (5, 7), (5, 8)]])
def test_an_alarm_at_the_limit_stays(run, lang, utterance, times):
    """Words such as "my" or "about" can stand between the limit and its time."""
    assert _stay(run, lang, utterance, *times) == times


@pytest.mark.parametrize("lang, utterance, times", [
    ("it-IT", "annulla la sveglia delle 7, il treno è alle 8:15", [(5, 7), (5, 8, 15)]),
    ("it-IT", "annulla la sveglia delle 7, ho lezione alle 8 e mezza", [(5, 7), (5, 8, 30)]),
    ("pt-PT", "cancela o alarme das 7, o comboio é às 8:15", [(5, 7), (5, 8, 15)]),
    ("nl-NL", "annuleer de wekker van 7, mijn trein gaat om 8:15", [(5, 7), (5, 8, 15)]),
    ("sv-SE", "avbryt larmet vid 7, tåget går klockan 8:15", [(5, 7), (5, 8, 15)]),
    ("pl-PL", "anuluj budzik na 7, pociąg mam o 8:15", [(5, 7), (5, 8, 15)]),
    ("es-ES", "cancela la alarma de las 7, me levanto a las 8:15", [(4, 10, 30), (5, 8, 15)]),
])
def test_a_time_behind_an_unread_hour_picks_no_alarm(run, lang, utterance, times):
    assert _stay(run, lang, utterance, *times) == times


@pytest.mark.parametrize("lang, utterance", [
    ("en-US", "before i go out, cancel the 7 o'clock alarm"),
    ("en-US", "cancel my 7 o'clock alarm before i leave"),
    ("de-DE", "nach der Arbeit lösche den Wecker um 7"),
    ("nl-NL", "na het werk annuleer de wekker van 7 uur"),
    ("es-ES", "antes de salir, cancela la alarma de las 7"),
    ("fr-FR", "avant de partir, annule l'alarme de 7 heures"),
    ("es-ES", "cancela la alarma de las 7 y gracias"),
    ("fr-FR", "annule l'alarme de 7 heures et merci"),
    ("nl-NL", "annuleer de wekker van 7 uur en bedankt"),
    ("sv-SE", "avbryt larmet klockan 7 och tack"),
    ("en-US", "cancel the one at 7"),
    ("en-US", "cancel the 7 o'clock alarm in bedroom 2"),
])
def test_one_more_clause_or_number_leaves_the_only_alarm_at_the_time(run, lang, utterance):
    assert _stay(run, lang, utterance, (5, 7)) == []
    assert _stay(run, lang, utterance, (5, 9)) == [(5, 9)]


@pytest.mark.parametrize("lang, utterance", [
    ("en-US", "before i forget, i want to cancel the 7 o'clock alarm"),
    ("en-US", "after lunch please get rid of my 7 o'clock alarm"),
    ("en-US", "turn my 7 o'clock alarm off before dinner"),
    ("en-US", "cancel the 7 o'clock alarm i set after dinner"),
    ("en-US", "go and cancel my alarm at 7"),
    ("en-US", "cancel the 7 am alarm, i'm off for 2 days"),
    ("de-DE", "nach der Arbeit lösche den Wecker um 7"),
    ("fr-FR", "annule l'alarme de 7 heures et merci"),
    ("es-ES", "antes de dormir quiero cancelar la alarma de las 7"),
    ("nl-NL", "zet de wekker van 7 uur uit na het eten"),
])
@pytest.mark.xfail(strict=True, reason="one more clause or number hides the alarm (#668)")
def test_one_more_clause_or_number_with_several_alarms(run, lang, utterance):
    assert _stay(run, lang, utterance, (5, 7), (5, 9)) == [(5, 9)]


@pytest.mark.parametrize("lang, utterance", [
    ("en-US", "turn off the lights before my 7 o'clock alarm"),
    ("en-US", "cancel the alarm between breakfast and 7 am"),
    ("en-US", "my 7 o'clock alarm is enough, i don't need the ones after it"),
    ("de-DE", "mein Wecker um 7 reicht, die 2 anderen bitte löschen"),
    ("fr-FR", "mon alarme de 7 heures suffit, les 2 autres tu peux les supprimer"),
    ("nl-NL", "ik sta op om 7 uur, annuleer alle wekkers voor die tijd"),
])
@pytest.mark.xfail(strict=True, reason="the time of a limit cancels the only alarm (#668)")
def test_the_only_alarm_at_the_time_of_a_limit_stays(run, lang, utterance):
    assert _stay(run, lang, utterance, (5, 7)) == [(5, 7)]


@pytest.mark.parametrize("lang, utterance", [
    ("en-US", "there are 2 alarms, cancel the one at 7 am"),
    ("en-US", "before i forget, turn off my 7 am alarm"),
    ("en-US", "after all i don't need the 7 am alarm"),
    ("de-DE", "vor dem Essen bitte den Wecker um 7 Uhr löschen"),
    ("de-DE", "kannst du nach dem Essen den Wecker um 7 Uhr ausschalten"),
])
@pytest.mark.parametrize("times", [[(5, 7)], [(5, 7), (5, 9)], [(5, 6, 30), (5, 7), (5, 8)]])
def test_a_bound_of_something_else_changes_nothing(run, lang, utterance, times):
    assert _stay(run, lang, utterance, *times) == [time for time in times if time != (5, 7)]


@pytest.mark.parametrize("lang, utterance", [
    ("eu-ES", "ezeztatu 7:00 alarma aurretik daudenak"),
    ("fi-FI", "poista kello 7 herätyksen jälkeen soivat herätykset"),
    ("hu-HU", "töröld a 7 órai ébresztő után szóló ébresztőket"),
])
def test_a_bound_behind_the_noun(run, lang, utterance):
    times = [(5, 7), (5, 9)]
    assert _stay(run, lang, utterance, *times) == times


@pytest.mark.parametrize("lang, utterance", [
    ("da-DK", "jeg har en alarm klokken 7, slet alle alarmer efter den"),
    ("da-DK", "jeg står op klokken 7, slet alle alarmer før det"),
    ("da-DK", "min alarm klokken 7 er fin, slet de andre 2"),
    ("en-US", "i get up at 7 o'clock, cancel every alarm before that"),
    ("en-US", "i have an alarm at 7 o'clock, cancel all the alarms after it"),
    ("en-US", "my 7 o'clock alarm is fine, cancel the other 2"),
    ("es-ES", "me levanto a las 7, cancela las alarmas antes de eso"),
    ("es-ES", "mi alarma de las 7 está bien, cancela las otras 2"),
    ("es-ES", "tengo una alarma a las 7, cancela todas las alarmas después de esa"),
    ("fi-FI", "herätys kello 7 on hyvä, poista muut 2"),
    ("fr-FR", "garde mon alarme de 7 heures, annule les 2 autres"),
    ("it-IT", "la sveglia delle 7:00 va bene, annulla le altre 2"),
    ("it-IT", "mi alzo alle 7:00, annulla le sveglie prima di quella"),
    ("nl-NL", "ik heb een wekker om 7 uur, annuleer alle wekkers na die"),
    ("nl-NL", "mijn wekker van 7 uur is goed, annuleer de andere 2"),
    ("pt-PT", "levanto-me às 7:00, cancela os alarmes antes disso"),
    ("pt-PT", "o alarme das 7:00 está bem, cancela os outros 2"),
    ("pt-PT", "tenho um alarme às 7:00, cancela todos os alarmes depois desse"),
    ("sv-SE", "jag går upp klockan 7, avbryt alla larm före det"),
    ("sv-SE", "jag har ett larm klockan 7, avbryt alla larm efter det"),
    ("sv-SE", "mitt larm klockan 7 är bra, avbryt de andra 2"),
    ("de-DE", "ich stehe um 7 auf, lösche alle Wecker nach dieser Zeit"),
    ("en-US", "at 7 o'clock i leave, cancel any alarm after that"),
    ("en-US", "i get up at 7 o'clock so cancel the alarms after that"),
    ("en-US", "i'm up at 7 o'clock, cancel all alarms before then"),
    ("en-US", "my 7 o'clock alarm is enough, cancel the ones after"),
    ("en-US", "my 7 o'clock alarm stays, delete the 2 others"),
    ("es-ES", "con la alarma de las 7 basta, borra las alarmas antes de esa"),
    ("es-ES", "me levanto a las 7, borra todas las alarmas después de esa hora"),
    ("fr-FR", "mon alarme de 7 heures suffit, supprime les alarmes après"),
    ("it-IT", "mi sveglio alle 7:00, cancella tutte le sveglie dopo"),
    ("pt-PT", "acordo às 7:00, apaga todos os alarmes depois disso"),
])
@pytest.mark.parametrize("times", [[(5, 7)], [(5, 7), (5, 9)], [(5, 6, 30), (5, 7), (5, 8)]])
def test_a_time_in_front_of_the_request_names_the_alarm_that_stays(run, lang, utterance, times):
    assert _stay(run, lang, utterance, *times) == times


@pytest.mark.parametrize("lang, utterance", [
    ("en-US", "my 7 o'clock alarm is fine, the other 2 you can cancel"),
    ("en-US", "i get up at 7 o'clock so every alarm after that can be cancelled"),
    ("en-US", "keep my 7 o'clock alarm until i cancel it"),
    ("en-US", "don't cancel my 7 o'clock alarm until i tell you"),
    ("en-US", "after i turn off my 7 o'clock alarm, cancel the other alarms"),
    ("de-DE", "lass den Wecker um 7 an, bis ich ihn lösche"),
    ("es-ES", "la alarma de las 7 está bien, las otras 2 las puedes borrar"),
    ("es-ES", "me levanto a las 7, las alarmas después de esa hora las puedes borrar"),
    ("it-IT", "la sveglia delle 7:00 va bene, le altre 2 le puoi cancellare"),
    ("it-IT", "mi alzo alle 7:00, le sveglie dopo quella le puoi cancellare"),
    ("nl-NL", "de wekker van 7 uur blijft, alle wekkers na die tijd verwijderen"),
    ("nl-NL", "mijn wekker van 7 uur is genoeg, de 2 andere mag je verwijderen"),
    ("nl-NL", "ik sta op om 7 uur, je mag alle wekkers voor die tijd verwijderen"),
    ("nl-NL", "laat de wekker van 7 uur staan tot ik hem annuleer"),
    ("pt-PT", "o alarme das 7:00 está bem, os outros 2 podes apagar"),
    ("pt-PT", "levanto-me às 7:00, os alarmes depois disso podes apagar"),
    ("sv-SE", "larmet klockan 7 är bra, de andra 2 kan du ta bort"),
    ("sv-SE", "jag går upp klockan 7, alla larm efter det kan du ta bort"),
    ("da-DK", "alarmen klokken 7 er fin, de 2 andre kan du slette"),
    ("da-DK", "jeg står op klokken 7, alle alarmer efter det kan du slette"),
    ("fi-FI", "kello 7 herätys on hyvä, muut 2 voit poistaa"),
    ("nl-NL", "ik sta op om 7 uur, annuleer alle wekkers voor die tijd"),
])
@pytest.mark.parametrize("times", [[(5, 7), (5, 9)], [(5, 6, 30), (5, 7), (5, 8)]])
def test_a_word_for_a_limit_picks_none_of_several_alarms(run, lang, utterance, times):
    assert _stay(run, lang, utterance, *times) == times


@pytest.mark.parametrize("lang, utterance", [
    ("da-DK", "efter frokost slå alarmen klokken 7 fra"),
    ("de-DE", "nach dem Mittagessen schalte bitte den Wecker um 7 Uhr aus"),
    ("en-US", "after lunch please get rid of my 7 o'clock alarm"),
    ("en-US", "until further notice turn off the 7 o'clock alarm"),
    ("es-ES", "hasta nuevo aviso apaga la alarma de las 7"),
    ("fr-FR", "après le repas éteins l'alarme de 7 heures"),
    ("fr-FR", "jusqu'à nouvel ordre désactive l'alarme de 7 heures"),
    ("it-IT", "fino a nuovo ordine spegni la sveglia delle sette di mattina"),
    ("nl-NL", "na de lunch zet de wekker van 7 uur uit"),
    ("pt-PT", "até nova ordem desliga o alarme das sete da manhã"),
    ("pt-PT", "depois do almoço tira o alarme das sete da manhã"),
    ("sv-SE", "efter maten stäng av larmet klockan 7"),
    ("de-DE", "nach reiflicher Überlegung brauche ich den Wecker um 7 Uhr nicht"),
    ("de-DE", "vor dem Schlafen stelle den Wecker um 7 Uhr ab"),
    ("en-US", "after all i don't need the 7 am alarm"),
    ("en-US", "after all i no longer need the 7 am alarm"),
    ("en-US", "after all turn off the 7 am alarm"),
    ("en-US", "before i forget please scrap my 7 am alarm"),
    ("en-US", "before i forget turn off my 7 am alarm"),
    ("en-US", "before i go to bed kill the 7 am alarm"),
    ("en-US", "until further notice drop the 7 am alarm"),
    ("es-ES", "antes de dormir apaga la alarma de las 7 de la mañana"),
    ("es-ES", "después de todo desactiva la alarma de las 7"),
    ("fr-FR", "après tout désactive l'alarme de 7 heures du matin"),
    ("fr-FR", "avant de dormir éteins l'alarme de 7 heures"),
    ("it-IT", "dopo tutto disattiva la sveglia delle 7"),
    ("it-IT", "prima di dormire spegni la sveglia delle sette di mattina"),
    ("pt-PT", "antes de dormir desliga o alarme das sete da manhã"),
    ("pt-PT", "depois de tudo tira o alarme das 7 da manhã"),
])
def test_a_bound_of_something_else_cancels_the_only_alarm(run, lang, utterance):
    assert _stay(run, lang, utterance, (5, 7)) == []


@pytest.mark.parametrize("lang, utterance", [
    ("en-US", "cancel everything before i turn off my 7 am alarm"),
    ("de-DE", "lösche alle Wecker vor dem Schlafen und stelle den Wecker um 7 Uhr ab"),
    ("fr-FR", "annule tout avant que j'éteins mon alarme de 7 heures"),
    ("es-ES", "cancela todo antes de que apaga mi alarma de las 7"),
    ("it-IT", "annulla tutto prima che spegni la sveglia delle sette di mattina"),
    ("nl-NL", "annuleer alles voor ik mijn wekker van 7 uur stop"),
    ("pt-PT", "cancela tudo antes de eu apagar o alarme das sete da manhã"),
    ("sv-SE", "avbryt allt före jag ta bort larmet klockan 7"),
    ("da-DK", "slet alt før jeg sluk alarmen klokken 7"),
    ("fi-FI", "poista kaikki ennen kuin sammuta herätys kello 7"),
])
def test_a_bound_behind_the_first_verb_counts(run, lang, utterance):
    times = [(5, 7), (5, 9)]
    assert _stay(run, lang, utterance, *times) == times


@pytest.mark.parametrize("times", [[(5, 7)], [(5, 7), (5, 9)]])
def test_after_all_behind_the_time_is_no_bound(run, times):
    assert _stay(run, "en-US", "cancel the alarm at 7 am after all", *times) == times[1:]


@pytest.mark.parametrize("lang, utterance", [
    ("en-US", "cancel the alarm at 7 am, my train is at 8:15"),
    ("de-DE", "lösche den Wecker um 7 Uhr, mein Zug fährt um 8:15"),
    ("nl-NL", "annuleer de wekker van 7 uur, mijn trein gaat om 8:15"),
])
@pytest.mark.parametrize("only, is_kept", [((5, 7), False), ((5, 8, 15), True), ((5, 9), True)])
def test_a_second_time_never_picks_the_only_alarm(run, lang, utterance, only, is_kept):
    assert _stay(run, lang, utterance, only) == ([only] if is_kept else [])


def test_two_times_with_an_alarm_at_each_cancel_none(run):
    times = [(5, 7), (5, 9)]
    assert _stay(run, "en-US", "cancel the alarm at 7 am or at 9 am", *times) == times


@pytest.mark.parametrize("lang, utterance", [
    ("en-US", "cancel my alarm for the 5th at 7 am"),
    ("de-DE", "lösche den Wecker am 5. um 7 Uhr"),
    ("fr-FR", "annule l'alarme du 5 à 7 heures"),
    ("es-ES", "cancela la alarma del día 5 a las 7"),
    ("it-IT", "annulla la sveglia del 5 alle 7"),
])
def test_a_day_number_with_a_clock_time(run, lang, utterance):
    assert _stay(run, lang, utterance, (5, 7)) == []


@pytest.mark.parametrize("lang, utterance", [
    ("en-US", "cancel the alarm at one or two"),
    ("en-US", "cancel the 1 or 2 pm alarm"),
    ("en-US", "cancel the alarm at 1 or maybe 2"),
    ("de-DE", "lösche den Wecker um 1 oder 2 Uhr"),
    ("es-ES", "cancela la alarma de la una o las dos"),
    ("nl-NL", "annuleer de wekker van 1 of 2 uur"),
    ("nl-NL", "annuleer de wekker van 1 of misschien 2 uur"),
    ("da-DK", "slet alarmen klokken 1 eller 2"),
    ("sv-SE", "avbryt larmet klockan ett eller två"),
    ("pl-PL", "anuluj budzik o pierwszej lub drugiej"),
])
def test_two_hours_cancel_none_of_two_alarms(run, lang, utterance):
    times = [(4, 13), (4, 14)]
    assert _stay(run, lang, utterance, *times) == times


@pytest.mark.parametrize("lang, utterance", [
    ("nl-NL", "annuleer de wekker van 7 uur 30"),
    ("nl-NL", "annuleer de wekker van zeven uur dertig"),
    ("da-DK", "slet alarmen klokken syv tredive"),
    ("sv-SE", "avbryt larmet klockan sju trettio"),
    ("pl-PL", "anuluj budzik o siódmej trzydzieści"),
])
def test_the_hour_and_the_minutes_in_two_numbers(run, lang, utterance):
    assert _stay(run, lang, utterance, (5, 7, 30)) == []
    for time in ((5, 7), (5, 7, 45), (4, 19, 15), (5, 8, 30)):
        assert _stay(run, lang, utterance, time) == [time]


@pytest.mark.parametrize("lang, utterance", [
    ("en-US", "cancel all my alarms, leave the 7 am one"),
    ("en-US", "cancel my alarms, keep the 7 am one"),
    ("de-DE", "lösche alle meine Wecker, behalte den um 7 Uhr"),
    ("es-ES", "cancela todas mis alarmas, deja la de las 7:00"),
    ("fr-FR", "annule toutes mes alarmes, laisse celle de 7 heures"),
    ("it-IT", "annulla tutte le mie sveglie, lascia quella delle 7:00"),
])
@pytest.mark.xfail(strict=True, reason="'leave' and 'keep' are no words for 'except' (#649)")
def test_the_alarm_to_keep_stays(run, lang, utterance):
    assert (5, 7) in _stay(run, lang, utterance, (5, 7), (5, 9))


@pytest.mark.parametrize("lang, utterance", [
    ("en-US", "cancel the 7 am alarm, that's all"),
    ("da-DK", "slet alarmen alle dage klokken 7"),
    ("de-DE", "lösche den Wecker um 7 Uhr, das ist alles"),
    ("es-ES", "cancela la alarma de todos los días a las 7:00"),
    ("fr-FR", "annule tout de suite l'alarme de 7 heures"),
    ("sv-SE", "avbryt larmet alla dagar klockan 7"),
])
def test_a_word_for_all_changes_no_clock_time(run, lang, utterance):
    assert _stay(run, lang, utterance, (5, 7), (5, 9)) == [(5, 9)]


def test_all_alarms_at_an_hour_asks_which_half_of_the_day(run):
    times = {run.manager.add_alert(Alert.create(
        expiration=dt.datetime(2026, 3, *time, tzinfo=NOW.tzinfo), alert_name="gym",
        alert_type=AlertType.ALARM)): time for time in ((5, 7), (4, 19), (5, 9))}
    with patch.multiple(run.skill, speak_dialog=Mock(), speak=Mock(),
                        get_response=Mock(return_value="both")):
        run.skill.handle_cancel_alert(Message(
            "cancel_alert.intent", {"utterance": "cancel all alarms at 7", "lang": "en-US"},
            {"lang": "en-US"}))
    left = [ident for ident in times if ident in run.manager.pending_alerts]
    for ident in left:
        run.manager.rm_alert(ident)
    assert [times[ident] for ident in left] == [(5, 9)]


@pytest.mark.parametrize("lang, utterance, time", [
    ("en-US", "cancel the alarm at a quarter past 7 in the morning", (5, 7, 15)),
    ("en-US", "cancel my alarm for a quarter to seven tomorrow morning", (5, 6, 45)),
    ("en-US", "cancel my alarm for a quarter past six tonight", (4, 18, 15)),
    ("fr-FR", "annule l'alarme de sept heures et quart", (5, 7, 15)),
    ("fr-FR", "annule l'alarme de 7 heures moins le quart", (5, 6, 45)),
    ("es-ES", "cancela la alarma de las siete y cuarto", (5, 7, 15)),
    ("es-ES", "cancela la alarma de las siete menos cuarto", (5, 6, 45)),
    ("es-CO", "cancela la alarma de las siete y cuarto", (5, 7, 15)),
    ("it-IT", "annulla la sveglia delle sette e un quarto", (5, 7, 15)),
    ("it-IT", "annulla la sveglia delle sette meno un quarto", (5, 6, 45)),
    ("pt-PT", "cancela o alarme das sete e um quarto", (5, 7, 15)),
    ("pt-PT", "cancela o alarme das sete menos um quarto", (5, 6, 45)),
    ("pt-PT", "cancela o alarme de um quarto para as sete", (5, 6, 45)),
    ("pt-BR", "cancele o alarme de um quarto para as sete", (5, 6, 45)),
    ("gl-ES", "cancela a alarma das sete e cuarto", (5, 7, 15)),
    ("gl-ES", "cancela a alarma das sete menos cuarto", (5, 6, 45)),
    ("ca-ES", "cancel·la l'alarma d'un quart de vuit", (5, 7, 15)),
    ("ca-ES", "cancel·la l'alarma de les set i quart", (5, 7, 15)),
    ("ca-ES", "cancel·la l'alarma de tres quarts de vuit", (5, 7, 45)),
    ("de-DE", "lösche den Wecker um Viertel nach sieben", (5, 7, 15)),
    ("de-DE", "lösche den Wecker um Viertel vor sieben", (5, 6, 45)),
    ("nl-NL", "annuleer de wekker van kwart over zeven", (5, 7, 15)),
    ("nl-NL", "annuleer de wekker van kwart voor zeven", (5, 6, 45)),
    ("pl-PL", "anuluj budzik na kwadrans po siódmej", (5, 7, 15)),
    ("pl-PL", "anuluj budzik za kwadrans siódma", (5, 6, 45)),
    ("da-DK", "slet alarmen klokken kvart over syv", (5, 7, 15)),
    ("da-DK", "slet alarmen klokken kvart i syv", (5, 6, 45)),
    ("sv-SE", "avbryt larmet klockan kvart över sju", (5, 7, 15)),
    ("sv-SE", "avbryt larmet klockan kvart i sju", (5, 6, 45)),
    ("sv-FI", "avbryt larmet klockan kvart över sju", (5, 7, 15)),
    ("nb-NO", "avbryt alarmen klokken kvart over sju", (5, 7, 15)),
    ("nb-NO", "avbryt alarmen klokken kvart på sju", (5, 6, 45)),
    ("cs-CZ", "zruš budík na čtvrt na osm", (5, 7, 15)),
    ("cs-CZ", "zruš budík na tři čtvrtě na osm", (5, 7, 45)),
    ("ru-RU", "отмени будильник на четверть восьмого", (5, 7, 15)),
    ("ru-RU", "отмени будильник без четверти семь", (5, 6, 45)),
    ("fi-FI", "peruuta herätys varttia yli seitsemän", (5, 7, 15)),
    ("fi-FI", "peruuta herätys varttia vaille seitsemän", (5, 6, 45)),
    ("hu-HU", "töröld az ébresztőt negyed nyolckor", (5, 7, 15)),
    ("hu-HU", "töröld az ébresztőt háromnegyed nyolckor", (5, 7, 45)),
    ("fa-IR", "زنگ ساعت هفت و ربع را لغو کن", (5, 7, 15)),
    ("kab", "sefsex aneblag n 7 d rrbeɛ", (5, 7, 15)),
])
def test_a_quarter_in_a_clock_time_is_no_second_number(run, lang, utterance, time):
    assert _stay(run, lang, utterance, time, (5, 9)) == [(5, 9)]
    assert _stay(run, lang, utterance, time) == []
    assert _stay(run, lang, utterance, (5, 7), (5, 9)) == [(5, 7), (5, 9)]


A_QUARTER_AS_A_NUMBER = [
    ("es-CO", "cancela la alarma de un cuarto para las siete", (5, 6, 45)),
    ("nl-NL", "annuleer de wekker van een kwart over zeven", (5, 7, 15)),
    ("en-US", "cancel the alarm at a quarter past 7", (5, 7, 15)),
    ("en-US", "cancel the alarm at a quarter to 7", (5, 6, 45)),
    ("en-US", "cancel the alarm a quarter before 7", (5, 6, 45)),
    ("es-ES", "cancela la alarma de un cuarto para las 7", (5, 6, 45)),
    ("nl-NL", "annuleer de wekker van een kwart over 7", (5, 7, 15)),
    ("sv-SE", "avbryt larmet en kvart över sju", (5, 7, 15)),
    ("sv-SE", "avbryt larmet en kvart över 7", (5, 7, 15)),
    ("sv-SE", "avbryt larmet en kvart i 7", (5, 6, 45)),
]


@pytest.mark.parametrize("lang, utterance, time", A_QUARTER_AS_A_NUMBER)
def test_a_quarter_as_a_number_cancels_the_only_alarm(run, lang, utterance, time):
    assert _stay(run, lang, utterance, time) == []


@pytest.mark.parametrize("lang, utterance, time", A_QUARTER_AS_A_NUMBER)
@pytest.mark.xfail(strict=True, reason="a quarter counts as one more number (#668)")
def test_a_quarter_as_a_number_with_several_alarms(run, lang, utterance, time):
    assert _stay(run, lang, utterance, time, (5, 9)) == [(5, 9)]


@pytest.mark.parametrize("lang, utterance, time", [
    ("en-US", "my alarm at a quarter to 7 is fine, cancel all the others", (5, 6, 45)),
    ("en-US", "i get up at a quarter to 7, cancel every later alarm", (5, 6, 45)),
    ("en-US", "don't cancel the alarm at a quarter to 7", (5, 6, 45)),
    ("en-US", "cancel everything earlier than a quarter to 7", (5, 6, 45)),
    ("en-US", "cancel all my alarms, leave a quarter to 7 alone", (5, 6, 45)),
    ("en-US", "cancel all alarms, a quarter to 7 stays", (5, 6, 45)),
    ("en-US", "a quarter past 7 is when i wake up, cancel whatever else there is", (5, 7, 15)),
    ("en-US", "cancel all alarms from a quarter past 7 on", (5, 7, 15)),
    ("es-ES", "la alarma de un cuarto para las 7 se queda, cancela las demás", (5, 6, 45)),
    ("es-ES", "cancela todas las alarmas a no ser la de un cuarto para las 7", (5, 6, 45)),
    ("es-ES", "me levanto a un cuarto para las 7, cancela cualquier otra", (5, 6, 45)),
    ("es-ES", "no canceles la alarma de un cuarto para las 7", (5, 6, 45)),
    ("nl-NL", "mijn wekker van een kwart over 7 blijft, annuleer alle andere", (5, 7, 15)),
    ("nl-NL", "annuleer alle wekkers tenzij het die van een kwart over 7 is", (5, 7, 15)),
    ("nl-NL", "laat een kwart over 7 staan, annuleer de rest", (5, 7, 15)),
    ("nl-NL", "annuleer niet de wekker van een kwart over 7", (5, 7, 15)),
    ("nl-NL", "annuleer de wekker volgend op die van een kwart over 7", (5, 7, 15)),
    ("sv-SE", "avbryt alla larm såvida det inte är en kvart i 7", (5, 6, 45)),
    ("sv-SE", "behåll en kvart över sju, avbryt resten", (5, 7, 15)),
    ("sv-SE", "jag går upp en kvart i 7, avbryt alla senare larm", (5, 6, 45)),
    ("sv-SE", "avbryt inte larmet en kvart över 7", (5, 7, 15)),
    ("sv-SE", "avbryt alla larm med undantag för en kvart över 7", (5, 7, 15)),
    ("sv-SE", "avbryt alla larm senare än en kvart över sju", (5, 7, 15)),
])
def test_a_quarter_in_the_time_of_the_alarm_that_stays(run, lang, utterance, time):
    for others in ([(5, 9)], [(5, 6, 30), (5, 8)]):
        assert _stay(run, lang, utterance, time, *others) == [time, *others]


@pytest.mark.xfail(strict=True, reason="the alarm that stays is cancelled (#668)")
def test_half_past_seven_is_fine(run):
    times = [(5, 7, 30), (5, 9)]
    assert (5, 7, 30) in _stay(run, "en-US", "half past 7 is fine, cancel all the others", *times)


@pytest.mark.parametrize("utterance", [
    "cancel my alarms before noon", "cancel my alarms after midnight"])
def test_noon_and_midnight_are_clock_times(run, utterance):
    assert _cancel(run, "en-US", utterance, "16:00") == KEPT


@pytest.mark.parametrize("utterance, time", [
    ("cancel the alarms between 7 and 8", (4, 16)),
    ("cancel all alarms before 7 tomorrow", (5, 8)),
    ("cancel the alarm after 7 tomorrow", (5, 6)),
])
@pytest.mark.xfail(strict=True, reason="the limits of a range are not read (#644)")
def test_a_range_leaves_an_alarm_outside_it(run, utterance, time):
    assert _stay(run, "en-US", utterance, time) == [time]


def _names_that_stay(run, lang, utterance, *alerts):
    """The names of the alerts (name, kind, time) that stay."""
    names = {run.manager.add_alert(Alert.create(
        expiration=dt.datetime(2026, 3, *time, tzinfo=NOW.tzinfo), alert_name=name,
        alert_type=kind)): name for name, kind, time in alerts}
    with patch.multiple(run.skill, speak_dialog=Mock(), speak=Mock(),
                        get_response=Mock(return_value=None)):
        run.skill.handle_cancel_alert(Message(
            "cancel_alert.intent", {"utterance": utterance, "lang": lang}, {"lang": lang}))
    left = [ident for ident in names if ident in run.manager.pending_alerts]
    for ident in left:
        run.manager.rm_alert(ident)
    return [names[ident] for ident in left]


@pytest.mark.parametrize("lang, utterance, name", [
    ("en-US", "cancel the alarm for the 2 kids", "kids"),
    ("en-US", "cancel the alarm for 2 kids", "kids"),
    ("de-DE", "lösche den Wecker für die 2 Kinder", "kinder"),
    ("es-ES", "cancela la alarma de los 2 niños", "niños"),
])
def test_a_number_of_things_is_no_hour(run, lang, utterance, name):
    alerts = [(name, AlertType.ALARM, (5, 7)), ("gym", AlertType.ALARM, (4, 16))]
    assert _names_that_stay(run, lang, utterance, *alerts) == ["gym"]
    assert _names_that_stay(run, lang, utterance, *alerts[:1]) == []


@pytest.mark.parametrize("lang, utterance, name", [
    ("en-US", "cancel the alarm at 7 am that is not before work", "before work"),
    ("en-US", "cancel the 7 am alarm but leave before work", "before work"),
    ("de-DE", "lösche den Wecker um 7 Uhr, vor der Arbeit bleibt", "vor der Arbeit"),
    ("fr-FR", "annule l'alarme de 7 heures, papa et maman reste", "papa et maman"),
    ("es-ES", "cancela la alarma de las 7, papá y mamá se queda", "papá y mamá"),
    ("nl-NL", "annuleer de wekker van 7 uur, voor het werk blijft", "voor het werk"),
])
def test_the_name_of_an_alarm_that_stays(run, lang, utterance, name):
    alerts = [(name, AlertType.ALARM, (5, 7)), ("gym", AlertType.ALARM, (6, 7)),
              ("swim", AlertType.ALARM, (5, 9))]
    assert _names_that_stay(run, lang, utterance, *alerts) == [name, "gym", "swim"]


@pytest.mark.xfail(strict=True, reason="an 'and' in a name hides the alarm (#668)")
def test_and_in_the_name_of_one_of_several_alarms(run):
    assert _names_that_stay(run, "en-US", "cancel the salt and pepper alarm at 7",
                            ("salt and pepper", AlertType.ALARM, (5, 7)),
                            ("swim", AlertType.ALARM, (5, 9))) == ["swim"]


@pytest.mark.parametrize("lang, utterance", [
    ("en-US", "cancel the alarm for the 5th"),
    ("nl-NL", "annuleer de wekker van de 5e"),
])
def test_a_day_of_the_month_is_no_hour(run, lang, utterance):
    assert _stay(run, lang, utterance, (5, 7)) == []
    assert _stay(run, lang, utterance, (6, 7)) == [(6, 7)]
    assert _stay(run, lang, utterance, (6, 5)) == [(6, 5)]


@pytest.mark.xfail(strict=True, reason="a day alone picks none of several alarms (#621)")
def test_a_day_of_the_month_picks_one_of_several_alarms(run):
    assert _stay(run, "en-US", "cancel the alarm for the 5th", (5, 7), (6, 7)) == [(6, 7)]


@pytest.mark.parametrize("lang, utterance", [
    ("de-DE", "lösche den Wecker am 5."),
    ("da-DK", "slet alarmen den 5."),
])
def test_a_day_with_a_full_stop_names_only_a_single_alarm(run, lang, utterance):
    assert _stay(run, lang, utterance, (5, 7)) == []
    assert _stay(run, lang, utterance, (6, 7)) == [(6, 7)]
    assert _stay(run, lang, utterance, (5, 7), (6, 5)) == [(5, 7), (6, 5)]


@pytest.mark.parametrize("lang, utterance", [
    ("ca-ES", "cancel·la totes les alarmes excepte la de les 7"),
    ("ca-ES", "cancel·la totes les alarmes menys la de les 7"),
    ("cs-CZ", "zruš všechny budíky kromě toho na 7"),
    ("da-DK", "slet alle alarmer undtagen den klokken 7"),
    ("de-DE", "lösche alle Wecker außer dem um 7 Uhr"),
    ("de-DE", "lösche alle Wecker außer dem am 7."),
    ("en-US", "cancel all alarms except the 7th"),
    ("en-US", "cancel all alarms except the one at 7 o'clock"),
    ("en-US", "cancel all alarms but the 7th"),
    ("en-US", "cancel all alarms but 7 am"),
    ("en-US", "cancel all my alarms but not the one at 7 am"),
    ("en-US", "cancel all alarms except gym"),
    ("en-US", "cancel all alarms on saturday except the one at 9 am"),
    ("es-CO", "cancela todas las alarmas excepto la de las 7"),
    ("es-ES", "cancela todas las alarmas menos la del 7"),
    ("es-ES", "cancela todas las alarmas excepto la del 7"),
    ("es-ES", "cancela todas las alarmas salvo la de las 7"),
    ("eu-ES", "ezabatu alarma guztiak 7etakoa izan ezik"),
    ("fa-IR", "همه زنگ‌ها به جز زنگ ساعت ۷ را لغو کن"),
    ("fi-FI", "peruuta kaikki herätykset paitsi kello 7"),
    ("fr-FR", "annule toutes les alarmes sauf celle de 7 heures"),
    ("fr-FR", "annule toutes les alarmes sauf celle du 7"),
    ("gl-ES", "cancela todas as alarmas agás a das 7"),
    ("hu-HU", "töröld az összes ébresztőt kivéve a 7 órakor szólót"),
    ("it-IT", "annulla tutte le sveglie tranne quella delle 7"),
    ("it-IT", "annulla tutte le sveglie eccetto quella del 7"),
    ("kab", "sefsex akk ineblagen anagar win n 7"),
    ("nb-NO", "avbryt alle alarmer unntatt den klokken 7"),
    ("nl-NL", "annuleer alle wekkers behalve die van 7 uur"),
    ("nl-NL", "annuleer alle wekkers behalve die van de 7e"),
    ("pl-PL", "anuluj wszystkie alarmy oprócz tego na 7"),
    ("pt-BR", "cancela todos os alarmes exceto o das 7"),
    ("pt-PT", "cancela todos os alarmes exceto o do dia 7"),
    ("pt-PT", "cancela todos os alarmes menos o das 7"),
    ("ru-RU", "отмени все будильники кроме будильника на 7"),
    ("sv-FI", "avbryt alla larm utom det klockan 7"),
    ("sv-SE", "avbryt alla larm förutom det klockan 7"),
])
@pytest.mark.parametrize("times", [
    [(5, 7)], [(7, 9)], [(5, 7), (7, 9)], [(4, 16), (5, 7)], [(4, 16), (5, 7), (7, 9)]])
def test_an_exception_cancels_nothing(run, lang, utterance, times):
    assert _stay(run, lang, utterance, *times) == times


@pytest.mark.parametrize("lang, utterance", [
    ("en-US", "cancel all alarms with the exception of the 7th"),
    ("en-US", "cancel all alarms besides the 7th"),
    ("en-US", "cancel all alarms minus the 7th"),
    ("en-US", "cancel all alarms, keep the 7th"),
    ("en-US", "cancel all my alarms, just not the 7th"),
    ("de-DE", "lösche alle Wecker ausser dem um 7 Uhr"),
    ("de-DE", "lösche alle Wecker ausser am 7."),
    ("de-DE", "lösche alle Wecker, nur nicht den um 7 Uhr"),
    ("pt-PT", "cancela todos os alarmes à exceção do das 7"),
    ("pt-PT", "cancela todos os alarmes mas deixa o das 7"),
    ("it-IT", "annulla tutte le sveglie ad eccezione di quella delle 7"),
    ("it-IT", "annulla tutte le sveglie, ma tieni quella delle 7"),
    ("pl-PL", "anuluj wszystkie alarmy za wyjątkiem tego na 7"),
    ("gl-ES", "cancela todas as alarmas fóra da das 7"),
    ("da-DK", "slet alle alarmer på nær den 7."),
    ("ru-RU", "отмени все будильники, но оставь на 7"),
    ("fr-FR", "annule toutes les alarmes à l’exception de celle de 7 heures"),
])
@pytest.mark.parametrize("name", ["gym", None])
def test_an_exception_in_other_words_picks_none_of_several_alarms(run, lang, utterance, name):
    for times in ([(5, 7), (7, 9)], [(4, 16), (5, 7), (7, 9)], [(7, 7), (4, 16)]):
        assert _stay(run, lang, utterance, *times, name=name) == times


@pytest.mark.parametrize("lang, utterance", [
    ("en-US", "cancel the alarm for 7 but keep my reminder"),
    ("es-ES", "cancela la alarma de las 7 pero deja el recordatorio"),
    ("fr-FR", "annule l'alarme de 7 heures mais garde le rappel"),
    ("nl-NL", "annuleer de wekker om 7 uur maar bewaar de herinnering"),
])
def test_a_plain_but_is_no_exception(run, lang, utterance):
    assert _stay(run, lang, utterance, (5, 7), (4, 16)) == [(4, 16)]


@pytest.mark.parametrize("lang, utterance", [
    ("ca-ES", "cancel·la l'alarma de les vuit menys quart"),
    ("es-ES", "cancela la alarma de las ocho menos cuarto"),
    ("pt-PT", "cancela o alarme das oito menos um quarto"),
])
def test_a_quarter_to_is_no_exception(run, lang, utterance):
    assert _cancel(run, lang, utterance, "07:45") == CANCELLED


def test_an_exception_in_a_name(run):
    assert _cancel(run, "en-US", "cancel the all but gym alarm at 7 am", "07:00",
                   name="all but gym") == CANCELLED


@pytest.mark.parametrize("lang, utterance", [
    ("en-US", "cancel the alarm at 7 pm this evening"),
    ("de-DE", "lösche den Wecker heute Abend um 19 Uhr"),
    ("fr-FR", "annule l'alarme de ce soir à 19 heures"),
])
def test_an_evening_with_its_clock(run, lang, utterance):
    assert _cancel(run, lang, utterance, "19:00") == CANCELLED
    assert _cancel(run, lang, utterance, "16:00") == KEPT


@pytest.mark.parametrize("lang, plain, now, two_hours, minutes, evening, two_alarms", [
    ("en-US", "cancel the alarm", "cancel the alarm now", "cancel the alarm in two hours",
     "cancel the alarm in 45 minutes", "cancel the evening alarm", "cancel my two alarms"),
    ("de-DE", "lösche den Wecker", "lösche den Wecker jetzt", "lösche den Wecker in zwei Stunden",
     "lösche den Wecker in 45 Minuten", "lösche den Wecker am Abend", "lösche meine zwei Wecker"),
    ("fr-FR", "annule l'alarme", "annule l'alarme maintenant", "annule l'alarme dans deux heures",
     "annule l'alarme dans 45 minutes", "annule l'alarme de ce soir", "annule mes deux alarmes"),
    ("es-ES", "cancela la alarma", "cancela la alarma ahora", "cancela la alarma en dos horas",
     "cancela la alarma dentro de 45 minutos", "cancela la alarma de esta noche",
     "cancela mis dos alarmas"),
    ("it-IT", "annulla la sveglia", "annulla la sveglia adesso", "annulla la sveglia tra due ore",
     "annulla la sveglia tra 45 minuti", "annulla la sveglia di stasera",
     "annulla le mie due sveglie"),
    ("pt-PT", "cancela o alarme", "cancela o alarme agora", "cancela o alarme daqui a duas horas",
     "cancela o alarme daqui a 45 minutos", "cancela o alarme desta noite",
     "cancela os meus dois alarmes"),
    ("nl-NL", "annuleer de wekker", "annuleer de wekker nu", "annuleer de wekker over twee uur",
     "annuleer de wekker over 45 minuten", "annuleer de wekker van vanavond",
     "annuleer mijn twee wekkers"),
    ("da-DK", "slet alarmen", "slet alarmen nu", "slet alarmen om en time",
     "slet alarmen om 45 minutter", "slet alarmen i aften", "slet mine to alarmer"),
    ("sv-SE", "avbryt larmet", "avbryt larmet nu", "avbryt larmet om två timmar",
     "avbryt larmet om 45 minuter", "avbryt larmet i kväll", "avbryt mina två larm"),
])
def test_words_with_no_clock_time_cancel_the_only_alarm(
        run, lang, plain, now, two_hours, minutes, evening, two_alarms):
    for utterance in (plain, now, two_hours, minutes, evening, two_alarms):
        assert _cancel(run, lang, utterance, "16:00") == CANCELLED, utterance


@pytest.mark.parametrize("kind", [AlertType.REMINDER, AlertType.EVENT, pytest.param(
    AlertType.TIMER, marks=pytest.mark.xfail(strict=True, reason="a clock time never leaves a timer (#598)"))])
def test_everything_after_a_time_leaves_an_alert_of_another_kind(run, kind):
    assert _cancel(run, "en-US", "cancel everything after 7 pm", "16:00", kind) == KEPT


@pytest.mark.parametrize("lang, utterance, minutes", [
    ("fr-FR", "annule le minuteur d'une demi-heure", 30),
    ("fr-FR", "annule le minuteur d'un quart d'heure", 15),
    ("fr-FR", "annule le minuteur de trois quarts d'heure", 45),
    ("fr-FR", "annule le timer d'un quart d'heure", 15),
    ("fr-FR", "annule la minuterie d'un quart d'heure", 15),
    ("nl-NL", "annuleer de timer van een half uur", 30),
    ("en-US", "cancel the half hour timer", 30),
])
@pytest.mark.parametrize("name", ["gym", None])
def test_a_length_names_a_timer(run, lang, utterance, minutes, name):
    timer, other = NOW + dt.timedelta(minutes=minutes), (4, 12)
    time = (4, timer.hour, timer.minute)
    assert _stay(run, lang, utterance, time, kind=AlertType.TIMER, name=name) == []
    assert _stay(run, lang, utterance, time, other, kind=AlertType.TIMER, name=name) == [other]


@pytest.mark.parametrize("kind", [AlertType.TIMER, AlertType.REMINDER, AlertType.EVENT])
def test_everything_cancels_an_alert_of_another_kind(run, kind):
    assert _cancel(run, "en-US", "cancel everything", "16:00", kind) == CANCELLED


@pytest.mark.parametrize("utterance, kind", [
    ("cancel the reminder at 7 pm", AlertType.REMINDER),
    ("cancel the event before 9 am", AlertType.EVENT),
    pytest.param("cancel the timer at 7 pm", AlertType.TIMER, marks=pytest.mark.xfail(
        strict=True, reason="a clock time never leaves a timer (#598)")),
])
def test_a_time_leaves_the_only_alert_of_another_kind(run, utterance, kind):
    assert _cancel(run, "en-US", utterance, "16:00", kind)[0]


@pytest.mark.xfail(strict=True, reason="two times are read as a period (#599)")
def test_two_times_leave_an_alarm_between_them(run):
    assert _cancel(run, "en-US", "cancel the alarm at 7 am and the one at 9 am", "08:20")[0]


@pytest.mark.xfail(strict=True, reason="da 'timer' in a length asks for a timer (#600)")
def test_danish_hours_are_no_timer(run):
    assert _cancel(run, "da-DK", "slet alarmen om to timer", "16:00") == CANCELLED


SIX_PM, SEVEN_PM = (4, 18), (4, 19)
TEN_MINUTES, TWO_HOURS = (4, 10, 10), (4, 12)


@pytest.mark.parametrize("kind, lang, at_seven, after_seven", [
    (AlertType.REMINDER, "en-US", "cancel the reminder at 7 pm",
     "cancel the reminder after 7 pm"),
    (AlertType.REMINDER, "de-DE", "lösche die Erinnerung um 19 Uhr",
     "lösche die Erinnerung nach 19 Uhr"),
    (AlertType.REMINDER, "fr-FR", "annule le rappel de 19 heures",
     "annule le rappel après 19 heures"),
    (AlertType.REMINDER, "es-ES", "cancela el recordatorio de las 19:00",
     "cancela el recordatorio después de las 19:00"),
    (AlertType.REMINDER, "it-IT", "annulla il promemoria delle 19:00",
     "annulla il promemoria dopo le 19:00"),
    (AlertType.REMINDER, "pt-PT", "cancela o lembrete das 19:00",
     "cancela o lembrete depois das 19:00"),
    (AlertType.REMINDER, "nl-NL", "annuleer de herinnering van 19 uur",
     "annuleer de herinnering na 19 uur"),
    (AlertType.REMINDER, "da-DK", "slet påmindelsen klokken 19",
     "slet påmindelsen efter klokken 19"),
    (AlertType.REMINDER, "sv-SE", "avbryt påminnelsen klockan 19",
     "avbryt påminnelsen efter klockan 19"),
    (AlertType.EVENT, "en-US", "cancel the event at 7 pm",
     "cancel the event after 7 pm"),
    (AlertType.EVENT, "de-DE", "lösche den Termin um 19 Uhr",
     "lösche den Termin nach 19 Uhr"),
    (AlertType.EVENT, "fr-FR", "annule l'événement de 19 heures",
     "annule l'événement après 19 heures"),
    (AlertType.EVENT, "es-ES", "cancela el evento de las 19:00",
     "cancela el evento después de las 19:00"),
    (AlertType.EVENT, "it-IT", "annulla l'evento delle 19:00",
     "annulla l'evento dopo le 19:00"),
    (AlertType.EVENT, "pt-PT", "cancela o evento das 19:00",
     "cancela o evento depois das 19:00"),
    (AlertType.EVENT, "nl-NL", "annuleer de afspraak van 19 uur",
     "annuleer de afspraak na 19 uur"),
    (AlertType.EVENT, "da-DK", "slet begivenheden klokken 19",
     "slet begivenheden efter klokken 19"),
    (AlertType.EVENT, "sv-SE", "avbryt händelsen klockan 19",
     "avbryt händelsen efter klockan 19"),
])
def test_a_time_leaves_an_alert_of_each_kind(run, kind, lang, at_seven, after_seven):
    assert _stay(run, lang, at_seven, SEVEN_PM, kind=kind) == []
    assert _stay(run, lang, at_seven, SIX_PM, kind=kind) == [SIX_PM]
    assert SIX_PM in _stay(run, lang, at_seven, SIX_PM, SEVEN_PM, kind=kind)
    assert _stay(run, lang, after_seven, SIX_PM, kind=kind) == [SIX_PM]
    assert _stay(run, lang, after_seven, SIX_PM, SEVEN_PM, kind=kind) == [SIX_PM, SEVEN_PM]


@pytest.mark.parametrize("lang, plain, minutes, hours", [
    ("en-US", "cancel the timer", "cancel the 10 minute timer",
     "cancel the two hour timer"),
    ("de-DE", "lösche den Timer", "lösche den Timer für 10 Minuten",
     "lösche den Timer mit zwei Stunden"),
    ("fr-FR", "annule la minuterie", "annule la minuterie de 10 minutes",
     "annule la minuterie de deux heures"),
    ("es-ES", "cancela el temporizador", "cancela el temporizador de 10 minutos",
     "cancela el temporizador de dos horas"),
    ("it-IT", "annulla il timer", "annulla il timer di 10 minuti",
     "annulla il timer di due ore"),
    ("pt-PT", "cancela o temporizador", "cancela o temporizador de 10 minutos",
     "cancela o temporizador de duas horas"),
    ("nl-NL", "annuleer de timer", "annuleer de timer van 10 minuten",
     "annuleer de timer van twee uur"),
    ("da-DK", "slet timeren", "slet timeren på 10 minutter",
     "slet timeren på to timer"),
    ("sv-SE", "avbryt timern", "avbryt timern på 10 minuter",
     "avbryt timern på två timmar"),
])
def test_a_length_cancels_the_only_timer(run, lang, plain, minutes, hours):
    for utterance in (plain, minutes):
        assert _stay(run, lang, utterance, TEN_MINUTES, kind=AlertType.TIMER) == [], utterance
    for utterance in (plain, hours):
        assert _stay(run, lang, utterance, TWO_HOURS, kind=AlertType.TIMER) == [], utterance


@pytest.mark.parametrize("lang, utterance, minutes", [
    ("nl-NL", "annuleer de timer van een half uur", 30),
    ("nl-NL", "annuleer de timer voor een half uur", 30),
    ("nl-NL", "annuleer de timer van half uur", 30),
    ("nl-NL", "annuleer de timer van anderhalf uur", 90),
    ("nl-NL", "annuleer de timer van tweeënhalf uur", 150),
    ("nl-NL", "annuleer de timer van een uur", 60), ("nl-NL", "annuleer de timer voor een uur", 60),
    ("nl-NL", "annuleer de timer van twee uur", 120),
    ("nl-NL", "annuleer de timer voor twee uur", 120),
    ("nl-NL", "annuleer de timer voor 2 uur", 120),
    ("fr-FR", "annule la minuterie d'une demi-heure", 30),
    ("fr-FR", "annule la minuterie d'un quart d'heure", 15),
    ("fr-FR", "annule la minuterie d'une heure et demie", 90),
    ("fr-FR", "annule la minuterie de 2 heures", 120),
    ("en-US", "cancel the half hour timer", 30),
    ("en-US", "cancel the two and a half hour timer", 150),
    ("de-DE", "lösche den Timer für eine halbe Stunde", 30),
    ("es-ES", "cancela el temporizador de media hora", 30),
])
def test_a_length_that_looks_like_a_time_cancels_the_only_timer(run, lang, utterance, minutes):
    end = (4, 10 + minutes // 60, minutes % 60)
    assert _stay(run, lang, utterance, end, kind=AlertType.TIMER, name=None) == []


@pytest.mark.parametrize("kind, utterance", [
    (AlertType.REMINDER, "i have a reminder at 7 pm, cancel all the reminders after it"),
    (AlertType.REMINDER, "my 7 pm reminder is fine, cancel the other 2"),
    (AlertType.EVENT, "i have an event at 7 pm, cancel all the events after it"),
])
def test_an_alert_named_in_front_of_the_request_stays(run, kind, utterance):
    assert _stay(run, "en-US", utterance, SEVEN_PM, kind=kind) == [SEVEN_PM]
    assert _stay(run, "en-US", utterance, SIX_PM, SEVEN_PM, kind=kind) == [SIX_PM, SEVEN_PM]


@pytest.mark.parametrize("name, left", [("my 5 pm meeting", []), ("gym", [(4, 16)])])
def test_a_time_in_the_name_of_a_reminder(run, name, left):
    assert _stay(run, "en-US", "cancel the reminder for my 5 pm meeting", (4, 16),
                 kind=AlertType.REMINDER, name=name) == left


@pytest.mark.parametrize("utterance, left", [
    ("cancel the event at 4 pm", []),
    ("cancel the event from 4 pm to 6 pm", []),
    ("cancel the event at 5 pm", [(4, 16)]),
])
def test_an_event_is_named_by_its_start(run, utterance, left):
    assert _stay(run, "en-US", utterance, (4, 16), kind=AlertType.EVENT, name="party",
                 length=dt.timedelta(hours=2)) == left


@pytest.mark.parametrize("lang, utterance, name, kind", [
    ("en-US", "cancel the timer for 2 pizzas", "pizzas", AlertType.TIMER),
    ("en-US", "cancel the reminder for 2 kids", "kids", AlertType.REMINDER),
    ("de-DE", "lösche die Erinnerung für 2 Pizzen", "pizzen", AlertType.REMINDER),
    ("fr-FR", "annule le minuteur pour les 3 œufs", "œufs", AlertType.TIMER),
    ("pt-PT", "cancela o lembrete das 3 crianças", "crianças", AlertType.REMINDER),
    ("nl-NL", "annuleer de herinnering voor de 2 kinderen", "kinderen", AlertType.REMINDER),
    ("es-ES", "cancela el temporizador de los 3 huevos", "huevos", AlertType.TIMER),
    ("it-IT", "cancella il timer delle 3 uova", "uova", AlertType.TIMER),
    ("pl-PL", "usuń minutnik na 3 jajka", "jajka", AlertType.TIMER),
    ("ru-RU", "отмени таймер на 3 яйца", "яйца", AlertType.TIMER),
])
def test_a_number_of_things_cancels_the_only_alert(run, lang, utterance, name, kind):
    assert _names_that_stay(run, lang, utterance, (name, kind, (4, 16))) == []


@pytest.mark.parametrize("kind, utterance", [
    (AlertType.REMINDER, "cancel the reminder at 7 am"),
    (AlertType.EVENT, "cancel the event at 7 am"),
])
def test_two_alerts_at_one_clock_time_give_a_question(run, kind, utterance):
    alerts = [run.manager.add_alert(Alert.create(
        expiration=dt.datetime(2026, 3, day, 7, tzinfo=NOW.tzinfo), alert_name=name,
        alert_type=kind)) for day, name in ((9, "gym"), (5, "swim"))]
    ask = Mock(return_value=None)
    with patch.multiple(run.skill, speak_dialog=Mock(), speak=Mock(), get_response=ask):
        run.skill.handle_cancel_alert(Message(
            "cancel_alert.intent", {"utterance": utterance, "lang": "en-US"}, {"lang": "en-US"}))
    assert ask.called and all(ident in run.manager.pending_alerts for ident in alerts)
    for ident in alerts:
        run.manager.rm_alert(ident)


@pytest.mark.parametrize("lang, utterance", [
    ("en-US", "cancel the alarm at a quarter past 7"), ("sv-SE", "avbryt larmet en kvart över 7")])
def test_a_quarter_in_either_half_of_the_day_picks_no_alarm(run, lang, utterance):
    times = [(5, 7, 15), (4, 19, 15)]
    assert _stay(run, lang, utterance, *times) == times


@pytest.mark.parametrize("lang, utterance", [
    ("en-US", "cancel the alarm and set another for 8 am"),
    ("en-US", "delete the alarm and set one for 8 am"),
    ("en-US", "cancel my alarm and set a new one for 8"),
    ("en-US", "cancel the alarm and wake me up at 8"),
    ("en-US", "cancel the alarm and wake me at 8 instead"),
    ("en-US", "cancel my alarm and remind me to call mum at 6 pm"),
    ("en-US", "delete the alarm and remind me at 6 pm to call mum"),
    ("de-DE", "lösche den Wecker und stell einen auf 8 Uhr"),
    ("fr-FR", "supprime l'alarme et mets-en une à 8 heures"),
    ("es-ES", "borra la alarma y pon una a las 8"),
    ("it-IT", "elimina la sveglia e mettine una alle 8"),
    ("nl-NL", "verwijder de wekker en zet er een om 8 uur"),
    ("pt-PT", "remove o alarme e põe um para as 8"),
    ("sv-SE", "ta bort larmet och ställ ett på 8"),
    ("da-DK", "fjern alarmen og sæt en til klokken 8"),
    ("fi-FI", "poista herätys ja aseta uusi kello 8"),
])
def test_a_request_for_a_new_alert_too_leaves_the_old_alarm(run, lang, utterance):
    """The cancel intent sets no alert, so the user would have no alarm at all (#668)."""
    assert _stay(run, lang, utterance, (5, 7)) == [(5, 7)]


@pytest.mark.parametrize("utterance", [
    "remove the alarm, i'll set one for 9 am later",
    "cancel the alarm because my meeting is at 11 and i can sleep",
    "cancel the alarm i set after dinner at 8",
])
@pytest.mark.xfail(strict=True, reason="the time of another clause keeps the only alarm (#668)")
def test_the_time_of_another_clause_cancels_the_only_alarm(run, utterance):
    assert _stay(run, "en-US", utterance, (5, 7)) == []


@pytest.mark.parametrize("lang, utterance", [
    ("en-US", "cancel the timer, we eat at 7 pm"),
    ("en-US", "cancel the timer, the food is ready before 7 pm"),
    ("en-US", "cancel the pasta timer, dinner is at 8 pm"),
    ("en-US", "cancel the timer i set at 9:55"),
    ("en-US", "cancel the 5:00 timer"),
    ("en-US", "cancel the timer and remind me at 6 pm to cook"),
    ("de-DE", "lösche den Timer, wir essen um 19 Uhr"),
    ("es-ES", "cancela el temporizador, cenamos a las 21:00"),
    ("es-ES", "cancela el temporizador de las 10"),
    ("it-IT", "annulla il timer, si mangia alle 20:00"),
    ("pt-PT", "cancela o temporizador, jantamos às 20:00"),
])
def test_a_clock_time_is_not_the_end_of_a_timer(run, lang, utterance):
    assert _stay(run, lang, utterance, TEN_MINUTES, kind=AlertType.TIMER, name="pasta") == []


HOURS_OF_AN_EVENT = [
    ("en-US", "cancel the event at 4"),
    ("en-US", "cancel the event from 4 to 6"),
    ("en-US", "cancel the event from 4:00 to 6:00"),
    ("de-DE", "lösche den Termin von 4 bis 6"),
    ("de-DE", "lösche den Termin von 4 bis 6 Uhr"),
    ("fr-FR", "annule l'événement de 4 à 6"),
    ("es-ES", "cancela el evento de las 4 a las 6"),
    ("pt-PT", "cancela o evento das 4 às 6"),
    ("nl-NL", "annuleer de afspraak van 4 tot 6"),
]
DALLE_ALLE = ("it-IT", "annulla l'evento dalle 4 alle 6")


@pytest.mark.parametrize("lang, utterance", HOURS_OF_AN_EVENT + [DALLE_ALLE])
def test_the_hours_of_an_event_are_in_either_half_of_the_day(run, lang, utterance):
    for start in ((4, 16), (5, 4)):
        assert _stay(run, lang, utterance, start, kind=AlertType.EVENT,
                     length=dt.timedelta(hours=2)) == []


@pytest.mark.parametrize("lang, utterance", HOURS_OF_AN_EVENT + [pytest.param(
    *DALLE_ALLE, marks=pytest.mark.xfail(strict=True, reason="a range of hours is not read (#644)"))])
def test_the_hours_of_an_event_leave_one_at_another_time(run, lang, utterance):
    assert _stay(run, lang, utterance, SEVEN_PM, kind=AlertType.EVENT) == [SEVEN_PM]


@pytest.mark.parametrize("lang, utterance", [
    ("nl-NL", "annuleer de afspraak van een half uur"),
    ("nl-NL", "annuleer de afspraak van anderhalf uur"),
    ("fr-FR", "annule l'événement d'une demi-heure"),
])
def test_the_length_of_an_event_is_no_clock_time(run, lang, utterance):
    assert _stay(run, lang, utterance, (4, 16), kind=AlertType.EVENT) == []


@pytest.mark.parametrize("kind, lang, utterance", [
    (AlertType.REMINDER, "en-US", "remove the reminder, it's already 10 o'clock"),
    (AlertType.REMINDER, "en-US", "i took them at 9 am, remove the reminder"),
    (AlertType.REMINDER, "en-US", "remove the reminder i set this morning at 9"),
    (AlertType.REMINDER, "en-US", "remove the reminder and remind me at 5 pm instead"),
    (AlertType.REMINDER, "en-US", "delete the reminder about the 7:30 pm flight"),
    (AlertType.REMINDER, "en-US", "delete the reminder about my train at 18:12"),
    (AlertType.REMINDER, "de-DE", "lösche die Erinnerung an den Zug um 18 Uhr"),
    (AlertType.REMINDER, "fr-FR", "annule le rappel pour le train de 18 heures"),
    (AlertType.EVENT, "en-US", "cancel the event and set one for 8 pm"),
])
def test_the_time_of_something_else_leaves_a_reminder_and_an_event(run, kind, lang, utterance):
    """The skill cannot tell this time from the one of the alert (#668)."""
    assert _stay(run, lang, utterance, (4, 16), kind=kind) == [(4, 16)]
