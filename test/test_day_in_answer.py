"""An answer to "which alarm?" that names a day picks only an alarm of that day.

Each answer goes through the real handler, as said and as ovos-core sends it."""
import datetime as dt
from unittest.mock import Mock, patch

import pytest
import time_machine
from ovos_bus_client.message import Message
from ovos_bus_client.session import Session
from ovos_config.locale import get_default_tz

from ovos_skill_alerts.util import AlertType
from ovos_skill_alerts.util.alert import Alert
from ovos_skill_alerts.util.parse_utils import alerts_in_answer

from test_answer_which_alarm import SKILL_ID, _as_heard, skill  # noqa: F401
from test_spoken_time_is_read_back import CANCEL

# March 2026: 4 is a Wednesday, 8 a Sunday
WED, THU, FRI, SAT, SUN, MON, WED_11 = 4, 5, 6, 7, 8, 9, 11


def _cancelled(skill, lang, answer, alarms, now=(WED, 10)):
    """The (day, hour) of each alarm that the answer cancels, of the
    ``alarms`` at half past these hours."""
    zone = get_default_tz()
    clock = f"{min(hour % 12 or 12 for _, hour in alarms)}:30"
    session = Session("answer", lang=lang)
    with time_machine.travel(dt.datetime(2026, 3, *now, tzinfo=zone)):
        stored = [Alert.create(expiration=dt.datetime(2026, 3, day, hour, 30, tzinfo=zone),
                               alert_name=f"{day} {hour}", alert_type=AlertType.ALARM)
                  for day, hour in alarms]
        names = {alert.ident: tuple(map(int, alert.alert_name.split())) for alert in stored}

        def say(dialog, *_, expect_response=False, **__):
            if expect_response:
                skill.bus.emit(Message(f"{SKILL_ID}.converse.get_response",
                                       {"utterances": [answer]}, {"session": session.serialize()}))

        cancel, speak_dialog = Mock(), Mock(side_effect=say)
        with patch.multiple(skill, speak=Mock(), speak_dialog=speak_dialog, _cancel_alert=cancel,
                            ask_selection=Mock(return_value=None),
                            _get_alerts_list=lambda *_, **__: stored):
            skill.handle_cancel_alert(Message(
                "cancel_alert.intent", {"utterance": CANCEL[lang].format(clock), "lang": lang},
                {"lang": lang, "session": session.serialize()}))
    assert speak_dialog.call_args_list[0].args[0] == "alert_list_choose_between"
    return [names[call.args[0]] for call in cancel.call_args_list]


def _picks(skill, lang, answer, alarms, picked, now=(WED, 10)):
    for text in (answer, _as_heard(answer, lang)):
        assert _cancelled(skill, lang, text, alarms, now) == picked, text


FRIDAY = {
    "en-US": ["the one on friday", "the one on friday at half past six", "friday at 6:30",
              "cancel the friday one please"],
    "de-DE": ["den am freitag", "den am freitag um halb sieben", "am freitag um halb sieben",
              "lösche den am freitag"],
    "es-ES": ["la del viernes", "la del viernes a las seis y media", "el viernes a las 6:30"],
    "pt-PT": ["o de sexta-feira", "o de sexta às seis e meia"],
    "fr-FR": ["celle de vendredi", "vendredi à six heures et demie"],
    "it-IT": ["quella di venerdì", "venerdì alle sei e mezza"],
    "nl-NL": ["die van vrijdag", "die van vrijdag om half zeven"],
    "sv-SE": ["den på fredag", "den på fredag klockan halv sju"],
    "da-DK": ["den på fredag", "den på fredag klokken halv syv"],
    "pl-PL": ["ten w piątek", "w piątek o wpół do siódmej"],
    "ru-RU": ["в пятницу", "в пятницу в половине седьмого"],
    "ca-ES": ["la de divendres", "la de divendres a les sis i mitja"],
}
FRIDAY = [(lang, answer) for lang, answers in FRIDAY.items() for answer in answers]


@pytest.mark.parametrize("now", [(WED, 10), (WED, 22)])
@pytest.mark.parametrize("lang, answer", FRIDAY)
def test_a_weekday(skill, lang, answer, now):
    # the one alarm of friday, at either half
    for hour in (6, 18):
        for other in ([(SAT, 18)], [(THU, 6), (THU, 18)]):
            _picks(skill, lang, answer, [*other, (FRI, hour)], [(FRI, hour)], now)
    # two alarms of friday, and none
    _picks(skill, lang, answer, [(THU, 6), (FRI, 6), (FRI, 18)], [], now)
    _picks(skill, lang, answer, [(THU, 6), (THU, 18)], [], now)
    _picks(skill, lang, answer, [(THU, 6), (SAT, 18)], [], now)


@pytest.mark.parametrize("now", [(WED, 10), (WED, 22)])
@pytest.mark.parametrize("lang, answer", [
    ("en-US", "the one on friday evening"), ("en-US", "friday evening at half past six"),
    ("en-US", "the evening one on friday"), ("en-US", "friday at 6:30 pm"),
    ("de-DE", "den am freitag abend"), ("de-DE", "den am freitag um halb sieben abends"),
    ("es-ES", "la del viernes por la tarde"), ("pt-PT", "o de sexta à tarde"),
    ("fr-FR", "celle de vendredi soir"), ("it-IT", "quella di venerdì sera"),
    ("nl-NL", "die van vrijdagavond"), ("sv-SE", "den på fredag kväll"),
    ("pl-PL", "w piątek wieczorem"), ("ru-RU", "в пятницу вечером"),
])
def test_a_weekday_with_its_half(skill, lang, answer, now):
    _picks(skill, lang, answer, [(THU, 18), (FRI, 18)], [(FRI, 18)], now)
    _picks(skill, lang, answer, [(THU, 6), (FRI, 6), (FRI, 18)], [(FRI, 18)], now)
    _picks(skill, lang, answer, [(THU, 18), (FRI, 6)], [], now)
    _picks(skill, lang, answer, [(THU, 6), (THU, 18), (SAT, 18)], [], now)


@pytest.mark.parametrize("lang, answer, alarms, picked", [
    ("de-DE", "den am freitag um halb sieben", [(THU, 6), (FRI, 18)], [(FRI, 18)]),
    ("de-DE", "den am freitag um 6:30 uhr", [(THU, 6), (FRI, 18)], []),
    ("de-DE", "den am freitag abend", [(WED, 18), (FRI, 6)], []),
    ("de-DE", "den für morgen früh", [(THU, 6), (THU, 18), (FRI, 6)], [(THU, 6)]),
    ("de-DE", "morgen früh um halb sieben", [(THU, 18), (FRI, 6)], []),
    ("en-US", "the one on friday at half past six", [(THU, 6), (FRI, 18)], [(FRI, 18)]),
    ("en-US", "the one on friday at 6:30", [(THU, 6), (FRI, 18)], [(FRI, 18)]),
    ("en-US", "the one on friday at 6:30 am", [(THU, 6), (FRI, 18)], []),
    ("en-US", "the one on friday evening", [(WED, 18), (FRI, 6)], []),
])
def test_the_alarm_of_another_day_stays(skill, lang, answer, alarms, picked):
    _picks(skill, lang, answer, alarms, picked)


@pytest.mark.parametrize("now", [(WED, 10), (WED, 22)])
@pytest.mark.parametrize("lang, answer", [
    ("en-US", "the one tomorrow"), ("en-US", "the one tomorrow at half past six"),
    ("en-US", "tomorrow at 6:30"), ("de-DE", "den morgen um halb sieben"),
    ("es-ES", "mañana a las seis y media"), ("pt-PT", "o de amanhã às seis e meia"),
    ("fr-FR", "celle de demain à six heures et demie"), ("it-IT", "domani alle sei e mezza"),
    ("nl-NL", "die van morgen om half zeven"), ("sv-SE", "den imorgon klockan halv sju"),
    ("da-DK", "den i morgen klokken halv syv"), ("pl-PL", "jutro o wpół do siódmej"),
    ("ru-RU", "завтра в половине седьмого"), ("ca-ES", "la de demà a les sis i mitja"),
])
def test_tomorrow(skill, lang, answer, now):
    for hour in (6, 18):
        _picks(skill, lang, answer, [(THU, hour), (FRI, 6), (FRI, 18)], [(THU, hour)], now)
    _picks(skill, lang, answer, [(THU, 6), (THU, 18)], [], now)
    _picks(skill, lang, answer, [(FRI, 6), (FRI, 18)], [], now)


@pytest.mark.parametrize("lang, answer", [
    ("en-US", "the one today"), ("en-US", "today at half past six"), ("en-US", "tonight"),
    ("en-US", "the one this evening"), ("en-US", "this evening at half past six"),
    ("de-DE", "den heute"), ("de-DE", "heute um halb sieben"), ("de-DE", "den heute abend"),
    ("de-DE", "den heute abend um halb sieben"),
    ("es-ES", "la de esta tarde"), ("pt-PT", "o de hoje"), ("fr-FR", "celle de ce soir"),
    ("it-IT", "quella di stasera"), ("nl-NL", "die van vanavond"), ("sv-SE", "den ikväll"),
    ("da-DK", "den i aften"), ("pl-PL", "dziś wieczorem"), ("ru-RU", "сегодня вечером"),
])
def test_today(skill, lang, answer):
    _picks(skill, lang, answer, [(WED, 18), (THU, 6), (THU, 18)], [(WED, 18)])
    _picks(skill, lang, answer, [(THU, 6), (THU, 18)], [])
    _picks(skill, lang, answer, [(THU, 18), (FRI, 6)], [], (WED, 22))


@pytest.mark.parametrize("lang, answer", [
    ("en-US", "the evening one"), ("de-DE", "den am abend"), ("de-DE", "den abends"),
    ("es-ES", "la de la tarde"), ("fr-FR", "celle du soir"), ("it-IT", "quella di sera"),
    ("sv-SE", "den på kvällen"), ("da-DK", "den om aftenen"), ("ru-RU", "вечером"),
    ("en-US", "6:30 pm"), ("de-DE", "18:30 uhr"),
])
def test_a_half_with_no_day_is_on_any_day(skill, lang, answer):
    for now in ((WED, 10), (WED, 22), (SUN, 10)):
        _picks(skill, lang, answer, [(MON, 6), (WED_11, 18)], [(WED_11, 18)], now)
        _picks(skill, lang, answer, [(MON, 18), (WED_11, 18), (MON, 6)], [], now)


@pytest.mark.parametrize("lang, answer", [
    ("en-US", "the one on the weekend"), ("de-DE", "den am wochenende"),
    ("de-DE", "den am wochenende um halb sieben"),
])
def test_a_weekend_holds_its_sunday(skill, lang, answer):
    _picks(skill, lang, answer, [(FRI, 18), (SUN, 18)], [(SUN, 18)])
    _picks(skill, lang, answer, [(SUN, 18), (MON, 6)], [(SUN, 18)], (SUN, 10))
    _picks(skill, lang, answer, [(SAT, 6), (SUN, 18)], [])


@pytest.mark.parametrize("answer", ["the one on sunday", "sunday at half past six"])
def test_the_weekday_of_today(skill, answer):
    _picks(skill, "en-US", answer, [(SUN, 18), (MON, 6)], [(SUN, 18)], (SUN, 10))
    _picks(skill, "en-US", answer, [(MON, 6), (MON, 18)], [], (SUN, 10))


@pytest.mark.parametrize("lang, answer", [
    ("en-US", "the one next friday"), ("en-US", "this friday"),
    ("en-US", "next friday at half past six"),
    ("de-DE", "den am nächsten freitag"), ("de-DE", "den diesen freitag"),
    ("de-DE", "den nächsten freitag um halb sieben"),
    ("es-ES", "la de este viernes"), ("es-ES", "la del próximo viernes"),
    ("es-ES", "la del próximo viernes a las seis y media"),
    ("pt-PT", "o da próxima sexta"), ("pt-PT", "o da próxima sexta-feira"),
    ("pt-PT", "o desta sexta"), ("fr-FR", "celle de ce vendredi"),
    ("fr-FR", "celle d'après-demain"), ("fr-FR", "celle d'après-demain à six heures et demie"),
    ("it-IT", "quella di questo venerdì"), ("ca-ES", "la d'aquest divendres"),
    ("nl-NL", "die van volgende vrijdag"), ("sv-SE", "den nästa fredag"),
    ("da-DK", "den næste fredag"), ("pl-PL", "w przyszły piątek"),
    ("ru-RU", "в следующую пятницу"), ("ru-RU", "в эту пятницу"),
])
def test_a_day_of_two_words(skill, lang, answer):
    _picks(skill, lang, answer, [(THU, 6), (FRI, 18)], [(FRI, 18)])
    _picks(skill, lang, answer, [(WED, 18), (FRI, 6)], [(FRI, 6)])
    _picks(skill, lang, answer, [(THU, 6), (SAT, 18)], [])


@pytest.mark.parametrize("lang, answer, alarms, picked", [
    ("en-US", "the one this thursday", [(THU, 6), (FRI, 18)], [(THU, 6)]),
    ("en-US", "a week from today", [(THU, 6), (WED_11, 18)], [(WED_11, 18)]),
    ("en-US", "friday next week", [(FRI, 18), (13, 6)], [(13, 6)]),
    ("en-US", "the friday after next", [(FRI, 18), (13, 6)], [(13, 6)]),
    ("fr-FR", "celle d'aujourd'hui", [(WED, 18), (FRI, 6)], [(WED, 18)]),
    ("ca-ES", "la d'avui", [(WED, 18), (FRI, 6)], [(WED, 18)]),
])
def test_another_day(skill, lang, answer, alarms, picked):
    _picks(skill, lang, answer, alarms, picked)


@pytest.mark.parametrize("lang, answer", [
    ("ca-ES", "aquest vespre"), ("ca-ES", "la d'aquest vespre"), ("it-IT", "questa sera"),
    ("de-DE", "den am heutigen abend"), ("de-DE", "diesen abend"), ("nl-NL", "deze avond"),
    ("nb-NO", "denne kvelden"), ("da-DK", "denne aften"), ("sv-SE", "denna kväll"),
    ("sv-FI", "denna kväll"), ("cs-CZ", "dnešní večer"), ("cs-CZ", "tento večer"),
    ("ru-RU", "сегодняшним вечером"), ("ru-RU", "этим вечером"), ("eu-ES", "gau honetan"),
    ("kab", "tameddit-a"), ("kab", "iḍ-a"), ("en-US", "this night"),
])
def test_this_evening_is_no_other_evening(lang, answer):
    with time_machine.travel(dt.datetime(2026, 3, WED, 10, tzinfo=get_default_tz())):
        tonight, thursday, morning = (
            Alert.create(expiration=dt.datetime(2026, 3, day, hour, 30, tzinfo=get_default_tz()),
                         alert_name="", alert_type=AlertType.ALARM)
            for day, hour in ((WED, 21), (THU, 21), (THU, 8)))
        assert alerts_in_answer(answer, [thursday, morning], lang) == []
        assert alerts_in_answer(answer, [tonight, morning], lang) == [tonight]


@pytest.mark.parametrize("lang, answer", [
    ("en-US", "not friday"), ("en-US", "every friday"), ("en-US", "every friday at half past six"),
    ("en-US", "thursday and friday"), ("en-US", "last friday"), ("en-US", "before friday"),
    ("en-US", "the one after friday"), ("de-DE", "nicht den am freitag"),
    ("de-DE", "den am letzten freitag"), ("es-ES", "la del viernes pasado"),
    ("fr-FR", "celle de vendredi dernier"), ("pt-PT", "o da sexta passada"),
    ("it-IT", "non quella di venerdì"), ("nl-NL", "elke vrijdag"),
])
def test_a_shorter_day_is_no_second_try(skill, lang, answer):
    _picks(skill, lang, answer, [(THU, 6), (FRI, 18)], [])


@pytest.mark.parametrize("answer", ["the second one on friday", "friday or saturday",
                                    "not the one on friday", "the one after thursday"])
def test_an_answer_that_says_more_cancels_nothing(skill, answer):
    _picks(skill, "en-US", answer, [(THU, 6), (SAT, 18), (FRI, 18)], [])


@pytest.mark.parametrize("answer, picked", [
    ("tonight", (THU, 1)), ("tonight at half past one", (THU, 1)),
    ("thursday night at half past one", (FRI, 1)), ("friday at half past one", (FRI, 1)),
])
def test_a_night_ends_in_the_morning(skill, answer, picked):
    _picks(skill, "en-US", answer, [(THU, 1), (FRI, 1), (FRI, 13)] if picked[0] == THU
           else [(THU, 1), (FRI, 1)], [picked], (WED, 22))


@pytest.mark.parametrize("answer", [
    "18:30 uhr an", "den am abend an", "den ersten an", "an", "lass den am abend an",
    "den am freitag an", "mach den an"])
def test_a_german_an_at_the_end_leaves_the_alarm_on(skill, answer):
    _picks(skill, "de-DE", answer, [(WED, 18), (FRI, 6)], [])


@pytest.mark.xfail(strict=True, raises=AssertionError,
                   reason="it is read as the morning: OpenVoiceOS/ovos-skill-alerts#567")
def test_spanish_tomorrow_behind_de(skill):
    _picks(skill, "es-ES", "la de mañana", [(THU, 18), (FRI, 6)], [(THU, 18)])
