"""A clock time with no half of the day: "cancel the 6:30 alarm".

One alarm at either half is cancelled. With more the skill asks, and only a
clear answer cancels an alarm. "now" is Wednesday 4 March 2026."""
import datetime as dt
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest
import time_machine
from ovos_bus_client.message import Message
from ovos_config.locale import get_default_tz

from ovos_skill_alerts import AlertSkill
from ovos_skill_alerts.util import AlertType
from ovos_skill_alerts.util.alert import Alert
from ovos_skill_alerts.util.locale import spoken_clock

from test_cancel_one_clock_time import _left
from test_spoken_time_is_read_back import CANCEL

REQUEST = "cancel the 6:30 alarm"
BOTH = ["06:30", "18:30"]
CANCELLED = "confirm_cancel_alert"
NOTHING = "error_nothing_to_cancel"


@pytest.mark.parametrize("full_clock", [True, False])
@pytest.mark.parametrize("now", [3, 10, 22])
@pytest.mark.parametrize("lang", sorted(CANCEL))
def test_the_only_alarm_is_cancelled_and_two_are_a_question(lang, now, full_clock):
    request = CANCEL[lang].format("6:30")
    for only in BOTH:
        assert _left(request, lang, now, [only, "09:00"], full_clock) == (["09:00"], CANCELLED)
    assert _left(request, lang, now, BOTH + ["09:00"], full_clock) == (BOTH + ["09:00"], NOTHING)
    assert _left(request, lang, now, ["09:00", "10:00"], full_clock) == (["09:00", "10:00"], NOTHING)


@pytest.mark.parametrize("lang, request_text", [
    ("en-US", "cancel the alarm at half past six"),
    ("es-ES", "cancela la alarma de las seis y media"),
    ("de-DE", "lösche den Wecker um halb sieben"),
    ("pt-PT", "cancela o alarme das seis e trinta"),
])
def test_a_time_in_words(lang, request_text):
    assert _left(request_text, lang, 10, ["06:30", "09:00"]) == (["09:00"], CANCELLED)
    assert _left(request_text, lang, 10, BOTH) == (BOTH, NOTHING)


@pytest.mark.parametrize("lang, request_text", [
    ("de-DE", "lösche den Wecker um sechs Uhr dreißig"),
    ("fr-FR", "annule l'alarme de six heures trente"),
])
def test_an_hour_of_the_24_hour_clock_is_the_morning(lang, request_text):
    assert _left(request_text, lang, 10, BOTH) == (["18:30"], CANCELLED)
    assert _left(request_text, lang, 10, ["18:30", "09:00"]) == (["18:30", "09:00"], NOTHING)


@pytest.mark.parametrize("lang, noon, request_text", [
    ("en-US", "12:00", "cancel the noon alarm this morning"),
    ("en-US", "12:00", "cancel the noon alarm tonight"),
    ("en-US", "12:00", "cancel the 12 pm alarm tonight"),
    ("en-US", "12:30", "cancel the 12:30 pm alarm this morning"),
    ("en-US", "12:30", "cancel the 12:30 pm alarm tonight"),
    ("en-US", "12:30", "cancel the 12:30 p.m. alarm tonight"),
    ("es-ES", "12:00", "cancela la alarma del mediodía esta noche"),
    ("pt-PT", "12:00", "cancela o alarme do meio-dia esta noite"),
    ("fr-FR", "12:00", "annule l'alarme de midi ce soir"),
    ("it-IT", "12:00", "cancella la sveglia di mezzogiorno stasera"),
    ("de-DE", "12:00", "lösche den wecker um 12 uhr mittags heute abend"),
    ("da-DK", "12:00", "slet alarmen klokken 12 middag i aften"),
    ("nl-NL", "12:00", "annuleer het alarm van 12 uur 's middags vanavond"),
    ("ca-ES", "12:00", "cancel·la l'alarma del migdia aquest vespre"),
    ("gl-ES", "12:00", "cancela a alarma do mediodía esta noite"),
    ("pl-PL", "12:00", "anuluj alarm w południe dziś wieczorem"),
    ("ru-RU", "12:00", "отмени будильник на полдень сегодня вечером"),
    ("cs-CZ", "12:00", "zruš budík v poledne dnes večer"),
])
def test_a_noon_beside_a_part_of_the_day_is_no_midnight(lang, noon, request_text):
    midnight = noon.replace("12", "00")
    for now in (10, 22):
        assert _left(request_text, lang, now, [noon, midnight]) == ([midnight], CANCELLED)
        assert _left(request_text, lang, now, [noon, "09:00"]) == (["09:00"], CANCELLED)


@pytest.mark.parametrize("lang, request_text", [
    pytest.param("sv-SE", "avbryt larmet klockan 12 på dagen ikväll", marks=pytest.mark.xfail(
        strict=True, reason="it is read as midnight: TigreGotico/chronologia#2518")),
    ("nb-NO", "avbryt alarmen klokken 12 på dagen i kveld"),
])
def test_a_twelve_with_two_parts_of_the_day_is_a_question(lang, request_text):
    for now in (10, 22):
        assert _left(request_text, lang, now, ["12:00", "00:00"]) == (["12:00", "00:00"], NOTHING)


# at 10:00 the list is: 1. today 18:30, 2. tomorrow 6:30
MORNING, EVENING, ALL = ["18:30"], ["06:30"], []


@pytest.mark.parametrize("full_clock", [True, False])
@pytest.mark.parametrize("lang, answer, left", [
    ("en-US", "the evening one", EVENING),
    ("en-US", "the one at 6:30 pm", EVENING),
    ("en-US", "half past six in the evening please", EVENING),
    ("en-US", "18:30", EVENING),
    ("en-US", "the first", EVENING),
    ("en-US", "one", EVENING),
    ("en-US", "the morning one", MORNING),
    ("en-US", "the second one", MORNING),
    ("en-US", "number two", MORNING),
    ("en-US", "2", MORNING),
    ("en-US", "two please", MORNING),
    ("en-US", "the one tomorrow", MORNING),
    ("en-US", "both", ALL),
    ("es-ES", "la de la tarde", EVENING),
    ("es-ES", "la segunda", MORNING),
    ("es-ES", "la de las seis y media de la mañana", MORNING),
    ("es-ES", "las dos", ALL),
    ("de-DE", "der am Abend", EVENING),
    ("de-DE", "den zweiten", MORNING),
    ("de-DE", "beide", ALL),
    ("pt-PT", "o da manhã", MORNING),
    ("pt-PT", "o primeiro", EVENING),
    ("pt-PT", "os dois", ALL),
    ("fr-FR", "celle du soir", EVENING),
    ("it-IT", "quella di mattina", MORNING),
    ("nl-NL", "de tweede", MORNING),
    ("sv-SE", "den på kvällen", EVENING),
    ("da-DK", "den anden", MORNING),
    ("ru-RU", "первый", EVENING),
    ("pl-PL", "drugi", MORNING),
    ("ru-RU", "шесть тридцать вечера", EVENING),
    ("eu-ES", "goizeko seiak eta hogeita hamar", MORNING),
    ("fa-IR", "ساعت شش و نیم صبح", MORNING),
])
def test_a_clear_answer(lang, answer, left, full_clock):
    request = CANCEL[lang].format("6:30")
    assert _left(request, lang, 10, BOTH, full_clock, answer=answer) == (left, CANCELLED)


@pytest.mark.parametrize("lang, answer", [("en-US", answer) for answer in (
    None, "", "6:30", "the 6:30 one", "half past six", "seven", "7 pm", "at two", "3",
    "no", "none", "neither", "never mind", "not the evening one", "not the first one",
    "the one", "the last one", "the other one", "one of them", "the first or the second",
    "morning or evening", "wait a second", "yes", "hmm", "what did you say")] + [
    ("es-ES", "ninguna"), ("es-ES", "las seis y media"), ("de-DE", "keinen"),
    ("de-DE", "nicht den am Abend"), ("pt-PT", "nenhum"), ("fr-FR", "aucune"),
    ("sv-SE", "ingen"), ("ru-RU", "нет"), ("pl-PL", "żaden"),
])
def test_any_other_answer_cancels_nothing(lang, answer):
    assert _left(CANCEL[lang].format("6:30"), lang, 10, BOTH, answer=answer) == (BOTH, NOTHING)


def test_the_question_and_the_confirmation_say_the_times():
    today = dt.datetime(2026, 3, 4, 10, tzinfo=get_default_tz())
    with time_machine.travel(today, tick=False):
        gym = Alert.create(expiration=today.replace(hour=18, minute=30), alert_name="gym",
                           alert_type=AlertType.ALARM)
        early = Alert.create(expiration=today.replace(day=5, hour=6, minute=30),
                             alert_type=AlertType.ALARM)
        skill = SimpleNamespace(
            lang="en-US", speak=Mock(), speak_dialog=Mock(), _cancel_alert=Mock(),
            get_response=Mock(return_value="two"), _get_alerts_list=lambda *_, **__: [gym, early])
        for name in ("_ask_which_by_time", "_spoken_option"):
            setattr(skill, name, getattr(AlertSkill, name).__get__(skill))
        AlertSkill.handle_cancel_alert(
            skill, Message("cancel_alert.intent", {"utterance": REQUEST, "lang": "en-US"}))
    assert [call.args[0] for call in skill.speak.call_args_list] == [
        "one, gym, half past six in the evening", "two, half past six in the morning"]
    skill.get_response.assert_called_once_with("alert_list_choose_between", {"length": 2})
    skill._cancel_alert.assert_called_once_with(early.ident)
    skill.speak_dialog.assert_called_once_with(
        CANCELLED, {"kind": "alarm", "name": "half past six in the morning"}, wait=True)


def test_a_name_in_the_request_answers_the_question():
    stored = ["06:30", "18:30 gym"]
    assert _left("cancel the gym alarm at 6:30", "en-US", 10, stored) == (["06:30"], CANCELLED)


def test_alarms_that_repeat():
    day = dt.timedelta(days=1)
    assert _left(REQUEST, "en-US", 10, BOTH, repeat=day, answer="the evening one") == \
        (["06:30"], CANCELLED)


def test_three_alarms_at_the_open_time():
    stored = ["06:30 gym", "06:30 work", "18:30 pills"]
    assert _left(REQUEST, "en-US", 10, stored, answer="the evening one") == \
        (["gym", "work"], CANCELLED)
    for unclear in ("the morning one", "both"):
        assert _left(REQUEST, "en-US", 10, stored, answer=unclear) == \
            (["gym", "work", "pills"], NOTHING)


@pytest.mark.parametrize("lang", sorted(CANCEL))
def test_the_offered_times_differ_in_each_language(lang):
    for hour in range(12):
        for clock in (True, False):
            with patch("ovos_skill_alerts.util.locale.use_24h_format", return_value=clock):
                morning, evening = (spoken_clock(dt.datetime(2026, 3, 4, hour + half, 30), lang,
                                                 part_of_day=True) for half in (0, 12))
            assert morning != evening


@pytest.mark.parametrize("name", [
    "dialog/alert_list_choose_between.dialog", "dialog/error_nothing_to_cancel.dialog",
    "vocab/answer_both.voc", "vocab/answer_none.voc", "vocab/answer_option.voc",
    "vocab/answer_time_words.voc", "vocab/answer_cancel.voc"])
def test_each_locale_has_the_question_and_the_answers(name):
    locales = Path(__file__).parent.parent / "locale"
    assert not [folder.name for folder in locales.iterdir() if not (folder / name).exists()]


@pytest.mark.xfail(strict=True, reason="a day makes the time a morning: OpenVoiceOS/ovos-skill-alerts#561")
@pytest.mark.parametrize("request_text, expected", [
    ("cancel tomorrow's 6:30 alarm", (BOTH, NOTHING)),
    ("cancel the friday 6:30 alarm", (BOTH, NOTHING)),
])
def test_a_day_next_to_an_open_time(request_text, expected):
    assert _left(request_text, "en-US", 22, BOTH) == expected
