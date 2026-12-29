"""The answer to "which alarm?", heard through the real get_response.

An answer cancels an alarm only when the skill reads all its words. "now" is
Wednesday 4 March 2026, 10:00: the list has the afternoon alarm first."""
import datetime as dt
from unittest.mock import Mock, patch

import pytest
import time_machine
from ovos_bus_client.message import Message
from ovos_bus_client.session import Session
from ovos_config.locale import get_default_tz
from ovos_utils.messagebus import FakeBus
from ovos_utterance_normalizer import UtteranceNormalizerPlugin

from ovos_skill_alerts import AlertSkill
from ovos_skill_alerts.util import AlertType
from ovos_skill_alerts.util.alert import Alert

from test_spoken_time_is_read_back import CANCEL

SKILL_ID = "ovos-skill-alerts.openvoiceos"
MORNING, EVENING = "morning", "evening"
NOTHING, BOTH = [], [EVENING, MORNING]


@pytest.fixture(scope="module")
def skill(tmp_path_factory):
    skill = AlertSkill(bus=FakeBus(), skill_id=SKILL_ID,
                       alerts_path=str(tmp_path_factory.mktemp("alerts")))
    yield skill
    skill.shutdown()


def _as_heard(answer, lang):
    """The answer as ovos-core sends it to the skill: de "am" is "an dem"."""
    return UtteranceNormalizerPlugin().transform([answer], {"lang": lang})[0][0]


def _cancelled(skill, lang, answer, clock="6:30", request=None, days=(4, 5)):
    """The alarms that an answer cancels, of the two at the halves of ``clock``.

    :param days: the days of the late and of the early alarm
    """
    today = dt.datetime(2026, 3, 4, 10, tzinfo=get_default_tz())
    hour, minute = map(int, clock.split(":"))
    session = Session("answer", lang=lang)
    with time_machine.travel(today):
        stored = [Alert.create(expiration=when, alert_name=name, alert_type=AlertType.ALARM)
                  for name, when in (
                      (EVENING, today.replace(day=days[0], hour=hour + 12, minute=minute)),
                      (MORNING, today.replace(day=days[1], hour=hour, minute=minute)))]

        def say(dialog, *_, expect_response=False, **__):
            if expect_response:
                skill.bus.emit(Message(f"{SKILL_ID}.converse.get_response",
                                       {"utterances": [answer or "no"]}, {"session": session.serialize()}))

        cancel, speak_dialog = Mock(), Mock(side_effect=say)
        with patch.multiple(skill, speak=Mock(), speak_dialog=speak_dialog, _cancel_alert=cancel,
                            ask_selection=Mock(return_value=None),
                            _get_alerts_list=lambda *_, **__: stored):
            skill.handle_cancel_alert(Message(
                "cancel_alert.intent",
                {"utterance": request or CANCEL[lang].format(clock), "lang": lang},
                {"lang": lang, "session": session.serialize()}))
    if request is None:
        assert speak_dialog.call_args_list[0].args[0] == "alert_list_choose_between"
    names = {alert.ident: alert.alert_name for alert in stored}
    return [names[call.args[0]] for call in cancel.call_args_list]


@pytest.mark.parametrize("lang, answer", [(lang, answer) for lang, answers in {
    "en-US": [
        "what's the weather tomorrow", "what's the weather like this evening",
        "turn on the lights this evening", "set an alarm for 6:30 pm", "keep the evening one",
        "leave the morning one", "is the evening one still on", "don't cancel the evening one",
        "remind me tomorrow to call mum", "play some music tomorrow", "who won in the evening",
        "what is the second", "keep both", "both are wrong", "not both", "cancel", "stop",
        "never mind", "cancel nothing", "what time is it", "i have two dogs",
        "move the evening one to 7 pm", "every evening is fine"],
    "de-DE": [
        "wie wird das wetter morgen", "regnet es heute abend", "behalte den am abend",
        "stell einen wecker um 18:30 uhr", "lass den am morgen", "behalte beide"],
    "es-ES": [
        "qué tiempo hace mañana", "enciende la luz esta tarde", "deja la de la tarde",
        "pon una alarma a las 18:30", "deja las dos", "no canceles la de la tarde"],
    "pt-PT": [
        "que tempo faz amanhã", "acende a luz esta tarde", "mantém o da tarde",
        "põe um alarme para as 18:30", "mantém os dois", "na segunda"],
    "fr-FR": [
        "quel temps fera-t-il demain", "allume la lumière ce soir", "garde celle du soir",
        "mets une alarme à 18h30", "garde les deux"],
    "it-IT": [
        "che tempo fa domani", "accendi la luce stasera", "tieni quella di sera",
        "tieni tutte e due"],
    "nl-NL": [
        "wat wordt het weer morgen", "houd die van vanavond", "doe vanavond het licht aan",
        "houd beide"],
    "pl-PL": ["jaka będzie jutro pogoda", "zostaw ten wieczorem", "zostaw oba"],
    "ru-RU": ["какая завтра погода", "включи свет вечером", "оставь оба"],
    "ca-ES": ["quin temps farà demà", "deixa la del vespre", "deixa les dues"],
    "sv-SE": ["hur blir vädret imorgon", "behåll den på kvällen", "behåll båda"],
    "da-DK": ["hvordan bliver vejret i morgen", "behold den om aftenen", "behold begge"],
}.items() for answer in answers])
def test_an_answer_with_another_word_cancels_nothing(skill, lang, answer):
    assert _cancelled(skill, lang, answer) == NOTHING
    assert _cancelled(skill, lang, _as_heard(answer, lang)) == NOTHING


@pytest.mark.parametrize("lang, answer, names", [
    ("en-US", "the evening one", [EVENING]),
    ("en-US", "cancel the evening one", [EVENING]),
    ("en-US", "remove the evening one please", [EVENING]),
    ("en-US", "delete the one at 6:30 in the morning", [MORNING]),
    ("en-US", "the alarm for tomorrow", [MORNING]),
    ("en-US", "cancel the second one", [MORNING]),
    ("en-US", "both", BOTH),
    ("en-US", "cancel both", BOTH),
    ("en-US", "both of them please", BOTH),
    ("de-DE", "lösche beide", BOTH),
    ("de-DE", "den um halb sieben abends", [EVENING]),
    ("de-DE", "18:30 uhr", [EVENING]),
    ("de-DE", "der zweite", [MORNING]),
    ("es-ES", "cancela la de la tarde", [EVENING]),
    ("es-ES", "la de las seis y media de la tarde", [EVENING]),
    ("es-ES", "cancela las dos", BOTH),
    ("pt-PT", "cancela o da tarde", [EVENING]),
    ("pt-PT", "o das seis e meia da tarde", [EVENING]),
    ("pt-PT", "cancela os dois", BOTH),
    ("pt-PT", "a segunda", [MORNING]),
    ("fr-FR", "annule celle du soir", [EVENING]),
    ("fr-FR", "celle de six heures et demie du soir", [EVENING]),
    ("fr-FR", "supprime les deux", BOTH),
    ("it-IT", "cancella quella di sera", [EVENING]),
    ("it-IT", "tutte e due", BOTH),
    ("nl-NL", "verwijder die van vanavond", [EVENING]),
    ("nl-NL", "verwijder beide", BOTH),
    ("pl-PL", "usuń oba", BOTH),
    ("ru-RU", "удали оба", BOTH),
    ("ca-ES", "elimina la del vespre", [EVENING]),
    ("sv-SE", "ta bort den på kvällen", [EVENING]),
    ("da-DK", "slet begge", BOTH),
])
def test_an_answer_that_is_read_whole(skill, lang, answer, names):
    assert _cancelled(skill, lang, answer) == names
    assert _cancelled(skill, lang, _as_heard(answer, lang)) == names


#: The days of the late and the early alarm: both tomorrow, the late one
#: first, the early one first.
DAYS = [(5, 5), (5, 6), (6, 5)]
GERMAN_MORNING = ["den am morgen", "lösche den am morgen"]
GERMAN_EVENING = ["der am abend", "lösche den am abend"]


@pytest.mark.parametrize("days", DAYS)
@pytest.mark.parametrize("answer", GERMAN_MORNING)
def test_a_german_morning(skill, answer, days):
    assert _cancelled(skill, "de-DE", answer, days=days) == [MORNING]
    assert _cancelled(skill, "de-DE", _as_heard(answer, "de-DE"), days=days) == [MORNING]


@pytest.mark.parametrize("days", DAYS)
@pytest.mark.parametrize("answer", GERMAN_EVENING)
def test_a_german_evening(skill, answer, days):
    assert _cancelled(skill, "de-DE", answer, days=days) == [EVENING]


@pytest.mark.xfail(strict=True, reason='"an" is no word of an answer: OpenVoiceOS/ovos-skill-alerts#564')
@pytest.mark.parametrize("answer, name, days", [
    *((answer, EVENING, days) for answer in GERMAN_EVENING for days in DAYS),
    ("den am donnerstag", MORNING, (4, 5)),
])
def test_a_german_answer_as_heard(skill, answer, name, days):
    assert _cancelled(skill, "de-DE", _as_heard(answer, "de-DE"), days=days) == [name]


@pytest.mark.parametrize("lang, answer, names", [
    ("es-ES", "a las dos de la tarde", [EVENING]),
    ("es-ES", "la de las dos de la tarde", [EVENING]),
    ("es-CO", "la de las dos de la tarde", [EVENING]),
    ("es-ES", "a las dos de la mañana", [MORNING]),
    ("pt-PT", "as duas da tarde", [EVENING]),
    ("pt-BR", "as duas da manhã", [MORNING]),
    ("fr-FR", "les deux heures de l'après-midi", [EVENING]),
    ("ca-ES", "les dues de la tarda", [EVENING]),
    ("ca-ES", "la de les dues de la tarda", [EVENING]),
    # two o'clock, or both
    ("es-ES", "las dos", NOTHING),
    ("es-ES", "a las dos", NOTHING),
    ("es-ES", "la de las dos", NOTHING),
    ("gl-ES", "as dúas", NOTHING),
    ("pt-PT", "as duas", NOTHING),
    ("ca-ES", "les dues", NOTHING),
    ("fr-FR", "les deux", NOTHING),
    ("eu-ES", "biak", NOTHING),
    ("eu-ES", "goizeko ordu biak", NOTHING),
    ("eu-ES", "goizaldeko ordu biak", [MORNING]),
    ("eu-ES", "arratsaldeko ordu biak", [EVENING]),
    # no hour
    ("en-US", "both", BOTH),
    ("es-ES", "ambas", BOTH),
    ("pt-PT", "ambos", BOTH),
    ("de-DE", "beide", BOTH),
    ("it-IT", "entrambe", BOTH),
])
def test_two_o_clock_is_not_both(skill, lang, answer, names):
    assert _cancelled(skill, lang, answer, clock="2:00") == names
    assert _cancelled(skill, lang, _as_heard(answer, lang), clock="2:00") == names


@pytest.mark.parametrize("lang, answer", [
    ("es-ES", "la de la noche"), ("es-CO", "la de la noche"), ("pt-PT", "o da noite"),
    ("pt-BR", "o da noite"), ("ca-ES", "la de la nit"), ("gl-ES", "a da noite"),
    ("eu-ES", "gauean"),
])
def test_a_night_that_ends_at_midnight(skill, lang, answer):
    """14:00 is no night, and 2:00 is after the end of this one."""
    assert _cancelled(skill, lang, answer, clock="6:30") == [EVENING]
    assert _cancelled(skill, lang, answer, clock="2:00") == NOTHING
    assert _cancelled(skill, lang, answer, clock="4:30") == NOTHING


@pytest.mark.parametrize("lang, answer", [
    ("de-DE", "den in der nacht"), ("ru-RU", "ночью"), ("fr-FR", "celle de la nuit"),
    ("it-IT", "quella di notte"), ("sv-SE", "den på natten"), ("da-DK", "den i nat"),
])
def test_a_night_from_midnight(skill, lang, answer):
    assert _cancelled(skill, lang, answer, clock="2:00") == [MORNING]
    assert _cancelled(skill, lang, answer, clock="8:00") == NOTHING
    assert _cancelled(skill, lang, answer, clock="11:30") == [EVENING]


@pytest.mark.parametrize("clock, answer, names", [
    ("2:00", "the night one", [MORNING]),
    ("2:00", "the morning one", [MORNING]),
    ("2:00", "the afternoon one", [EVENING]),
    ("9:30", "the evening one", [EVENING]),
    ("9:30", "the night one", [EVENING]),
    ("9:30", "the morning one", [MORNING]),
])
def test_a_part_of_the_day_at_other_hours(skill, clock, answer, names):
    assert _cancelled(skill, "en-US", answer, clock=clock) == names


@pytest.mark.parametrize("clock, request_text, names", [
    ("1:30", "cancel the 1:30 alarm tonight", [MORNING]),
    ("2:00", "cancel the 2:00 alarm tonight", [MORNING]),
    ("2:00", "cancel the 2 o'clock alarm tonight", [MORNING]),
    ("2:00", "cancel the 2:00 alarm in the night", [MORNING]),
    ("2:00", "cancel the 2:00 alarm this morning", [MORNING]),
    ("2:00", "cancel the 2:00 alarm this afternoon", [EVENING]),
    ("4:00", "cancel the 4:00 alarm in the night", [MORNING]),
    ("5:30", "cancel the 5:30 alarm tonight", [MORNING]),
    ("0:30", "cancel the 12:30 alarm tonight", [MORNING]),
    ("0:00", "cancel the 12:00 alarm tonight", [MORNING]),
    ("0:00", "cancel the 12 o'clock alarm tonight", [MORNING]),
    ("0:30", "cancel the 12:30 alarm this afternoon", [EVENING]),
    ("9:00", "cancel the 9:00 alarm tonight", [EVENING]),
    ("6:30", "cancel the evening alarm at 6:30", [EVENING]),
    ("6:30", "cancel the morning alarm at 6:30", [MORNING]),
])
def test_the_half_that_a_part_of_the_day_names(skill, clock, request_text, names):
    assert _cancelled(skill, "en-US", None, clock=clock, request=request_text) == names


@pytest.mark.parametrize("lang, request_text, names", [
    ("en-US", "cancel the 6:30 alarm tonight", [EVENING]),
    ("en-US", "cancel the 6:30 alarm this evening", [EVENING]),
    ("en-US", "cancel the 6:30 alarm in the evening", [EVENING]),
    ("en-US", "cancel the 6:30 alarm this morning", [MORNING]),
    ("en-US", "cancel the 6:30 alarm in the morning", [MORNING]),
    ("de-DE", "lösche den 6:30 wecker heute abend", [EVENING]),
    ("es-ES", "cancela la alarma de las 6:30 esta tarde", [EVENING]),
    ("pt-PT", "cancela o alarme das 6:30 esta tarde", [EVENING]),
    ("fr-FR", "annule l'alarme de 6:30 ce soir", [EVENING]),
    ("nl-NL", "annuleer het alarm van 6:30 vanavond", [EVENING]),
    ("it-IT", "cancella la sveglia delle 6:30 stasera", [EVENING]),
    ("sv-SE", "avbryt larmet 6:30 ikväll", [EVENING]),
    ("da-DK", "slet alarmen 6:30 i aften", [EVENING]),
    ("pl-PL", "anuluj alarm o 6:30 dziś wieczorem", [EVENING]),
    ("ru-RU", "отмени будильник на 6:30 сегодня вечером", [EVENING]),
    ("ca-ES", "cancel·la l'alarma de les 6:30 aquest vespre", [EVENING]),
])
def test_a_part_of_the_day_beside_an_open_time(skill, lang, request_text, names):
    assert _cancelled(skill, lang, None, request=request_text) == names
