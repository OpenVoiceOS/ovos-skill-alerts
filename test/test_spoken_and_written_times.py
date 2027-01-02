"""The times, dates and lengths that the skill says and shows, and the names of
alerts that hold another spelling of their time."""
import datetime as dt
from pathlib import Path
from unittest.mock import patch

import pytest

from ovos_skill_alerts.util import AlertType
from ovos_skill_alerts.util.alert import Alert
from ovos_skill_alerts.util.locale import (
    get_alert_dialog_data, spoken_clock, spoken_day_and_clock, time_display)
from ovos_skill_alerts.util.parse_utils import get_default_alert_name, has_default_name

LOCALES = sorted(path.name for path in (Path(__file__).parents[1] / "locale").iterdir()
                 if path.is_dir())
UTC = dt.timezone.utc
CLOCK = "ovos_skill_alerts.util.locale.use_24h_format"


def test_every_locale_says_and_shows_every_hour():
    assert len(LOCALES) == 23
    for lang in LOCALES:
        for full in (True, False):
            with patch(CLOCK, return_value=full):
                for hour in range(24):
                    for minute in (0, 5, 30):
                        when = dt.datetime(2026, 3, 4, hour, minute)
                        assert spoken_clock(when, lang)
                        assert spoken_clock(when, lang, at=True)
                        assert spoken_day_and_clock(when, lang, dt.date(2026, 3, 3))
                        assert time_display(when, full, lang)


@pytest.mark.parametrize("lang, full, at, text", [
    ("en-US", False, False, "half past six in the evening"),
    ("en-US", False, True, "at half past six in the evening"),
    ("es-ES", False, False, "las seis y media de la tarde"),
    ("es-CO", False, False, "las seis y media de la tarde"),
    ("pt-PT", False, True, "às seis e meia da tarde"),
    ("de-DE", False, True, "um halb sieben abends"),
    ("nl-NL", False, True, "om zes uur dertig 's avonds"),
    ("da-DK", False, True, "klokken halv syv om aftenen"),
    ("ru-RU", False, True, "в половине седьмого вечера"),
    # the dialogs say "в {begin}" and "на {begin}"
    ("ru-RU", False, False, "шесть тридцать вечера"),
    # the dialogs say "o {begin}" and "w {begin}"
    ("pl-PL", False, False, "osiemnasta trzydzieści"),
    # no source shows "puoli seitsemän" as the time of an event
    ("fi-FI", False, False, "puoli seitsemän illalla"),
    ("fi-FI", False, True, "kello kuusi kolmekymmentä illalla"),
    ("en-US", True, True, "at eighteen thirty"),
    # the article of the hour stays in the slot: "a {begin}"
    ("es-ES", True, False, "las dieciocho treinta"),
    ("gl-ES", True, False, "as dezaoito trinta"),
    ("pt-PT", True, True, "às dezoito e trinta"),
    ("de-DE", True, True, "um achtzehn Uhr dreißig"),
    ("fr-FR", True, True, "à dix-huit heures trente"),
    ("nl-NL", True, True, "om achttien uur dertig"),
])
def test_half_past_six(lang, full, at, text):
    with patch(CLOCK, return_value=full):
        assert spoken_clock(dt.datetime(2026, 3, 4, 18, 30), lang, at) == text


@pytest.mark.parametrize("lang, hour, minute, text", [
    ("en-US", 17, 46, "five forty-six p.m."),
    ("en-US", 0, 1, "twelve oh one a.m."),
    ("en-US", 17, 45, "quarter to six in the afternoon"),
    ("cs-CZ", 11, 30, "jedenáct třicet"),
    ("hu-HU", 3, 30, "reggel fél négy"),
    ("nl-NL", 18, 15, "kwart over zes 's avonds"),
    ("nl-NL", 11, 45, "elf uur vijfenveertig 's ochtends"),
    ("kab", 11, 45, "leḥdac u xemsa u ṛebɛin n ddqayeq n tṣebḥit"),
    # chronologia does not read "goizaldeko" and "gaueko" beside a clock
    ("eu-ES", 3, 0, "goizeko hirurak"),
    ("eu-ES", 22, 0, "iluntzeko hamarrak"),
    ("eu-ES", 0, 0, "gaueko hamabiak"),
    ("fa-IR", 6, 30, "ساعت شش و نیم صبح"),
    ("fa-IR", 2, 0, "ساعت دو صبح"),
    ("it-IT", 4, 0, "quattro di mattina"),
    ("it-IT", 2, 0, "due di notte"),
    ("nb-NO", 16, 40, "fire førti på ettermiddagen"),
    ("sv-SE", 16, 35, "fyra trettiofem på eftermiddagen"),
    ("sv-SE", 16, 21, "tjugoen minuter över fyra på eftermiddagen"),
    ("ru-RU", 18, 45, "без четверти семь вечера"),
    ("ru-RU", 23, 45, "одиннадцать сорок пять вечера"),
    ("pl-PL", 18, 0, "szósta wieczorem"),
    ("pl-PL", 18, 45, "osiemnasta czterdzieści pięć"),
])
def test_a_time_in_words_that_are_read(lang, hour, minute, text):
    with patch(CLOCK, return_value=False):
        assert spoken_clock(dt.datetime(2026, 3, 4, hour, minute), lang) == text


@pytest.mark.parametrize("hour, text", [(9, "девять ноль-ноль"), (21, "двадцать один ровно")])
def test_a_whole_hour_in_russian_on_the_24_hour_clock(hour, text):
    with patch(CLOCK, return_value=True):
        assert spoken_clock(dt.datetime(2026, 3, 4, hour), "ru-RU") == text


@pytest.mark.parametrize("lang, minute, text", [
    ("pl-PL", 15, "o osiemnastej piętnaście"),
    ("ru-RU", 5, "в шесть ноль пять вечера"),
    ("ru-RU", 21, "в шесть двадцать одну вечера"),
    ("cs-CZ", 21, "v osmnáct dvacet jedna"),
    ("sv-SE", 5, "klockan sex noll fem på kvällen"),
    ("fa-IR", 45, "ساعت شش و چهل و پنج دقیقه عصر"),
])
def test_a_phrase_with_no_at_form_gives_way_to_the_digits(lang, minute, text):
    with patch(CLOCK, return_value=False):
        assert spoken_clock(dt.datetime(2026, 3, 4, 18, minute), lang, at=True) == text


def test_half_past_noon_in_norway():
    with patch(CLOCK, return_value=False):
        assert spoken_clock(dt.datetime(2026, 3, 4, 12, 30), "nb-NO") == \
            "tolv tretti på ettermiddagen"


def test_a_quarter_to_the_hour_in_colombia():
    """The dialogs say "para {begin}", and "para un cuarto para las siete" is wrong."""
    with patch(CLOCK, return_value=False):
        assert spoken_clock(dt.datetime(2026, 3, 4, 18, 45), "es-CO") == \
            "las siete menos cuarto de la tarde"


@pytest.mark.parametrize("full, hour, minute, text", [
    (False, 18, 21, "шесть двадцать одну вечера"),
    (True, 18, 1, "восемнадцать ноль одну"),
    (True, 21, 31, "двадцать один тридцать одну"),
    (False, 9, 0, "девять утра"),
])
def test_russian_minutes_after_a_preposition(full, hour, minute, text):
    """The dialogs say "в {begin}", and "в шесть двадцать одна" is wrong."""
    with patch(CLOCK, return_value=full):
        assert spoken_clock(dt.datetime(2026, 3, 4, hour, minute), "ru-RU") == text


@pytest.mark.parametrize("lang, text", [
    ("en-US", "Wednesday, March fourth twenty twenty-six, at eighteen thirty"),
    ("de-DE", "Mittwoch, vierter März zweitausendsechsundzwanzig, um achtzehn Uhr dreißig"),
    ("fr-FR", "mercredi quatre mars deux mille vingt-six, à dix-huit heures trente"),
    # these languages say the day word
    ("es-ES", "mañana, a las dieciocho treinta"),
    ("pt-PT", "amanhã, às dezoito e trinta"),
])
def test_a_date_with_a_time(lang, text):
    with patch(CLOCK, return_value=True):
        assert spoken_day_and_clock(dt.datetime(2026, 3, 4, 18, 30), lang,
                                    dt.date(2026, 3, 3)) == text


def test_a_missed_alert_takes_the_preposition():
    at_nine = dt.datetime.now(UTC).replace(hour=9, minute=0, second=0, microsecond=0) \
        + dt.timedelta(days=1)
    alarm = Alert.create(expiration=at_nine, alert_name="tea", alert_type=AlertType.ALARM,
                         lang="en-US")
    with patch(CLOCK, return_value=False):
        data = get_alert_dialog_data(alarm, "en-US", at_nine, at=True)
    assert data["begin"] == "at nine o'clock in the morning"


@pytest.mark.parametrize("lang, order, text", [
    ("en-US", "MDY", "March 4 reminder"),
    ("en-US", "DMY", "4 March reminder"),
    # German writes no month name before the day
    ("de-DE", "MDY", "4. März Erinnerung"),
])
def test_the_name_of_an_all_day_reminder(lang, order, text):
    with patch("ovos_skill_alerts.util.parse_utils.get_date_format", return_value=order):
        assert get_default_alert_name(dt.date(2026, 3, 4), AlertType.REMINDER,
                                      lang=lang) == text


def stored(name, alert_type, expiration, lang="en-US"):
    """An alert with a name of its own, as the storage holds it.

    :param expiration: a length counts from the creation of the alert
    """
    created = dt.datetime.now(UTC)
    if isinstance(expiration, dt.timedelta):
        expiration += created
    alert = Alert.create(expiration=expiration, alert_name=name, alert_type=alert_type,
                         lang=lang, timezone=UTC, context={"created": created.timestamp()})
    return Alert.deserialize(alert.serialize)


def day_at(hour, minute=0):
    return (dt.datetime.now(UTC) + dt.timedelta(days=2)).replace(
        hour=hour, minute=minute, second=0, microsecond=0)


# Names as ovos-date-parser wrote them, so storage holds them.
@pytest.mark.parametrize("name, alert_type, expiration, lang", [
    ("6:30 PM alarm", AlertType.ALARM, day_at(18, 30), "en-US"),
    ("18:30 uhr wecker", AlertType.ALARM, day_at(18, 30), "de-DE"),
    ("06:30 uhr abends wecker", AlertType.ALARM, day_at(18, 30), "de-DE"),
    ("04 March reminder", AlertType.REMINDER, dt.date(2030, 3, 4), "en-US"),
    ("forty five seconds timer", AlertType.TIMER, dt.timedelta(seconds=45), "en-US"),
])
def test_a_stored_default_name_is_a_default_name(name, alert_type, expiration, lang):
    assert has_default_name(stored(name, alert_type, expiration, lang))


@pytest.mark.parametrize("name, alert_type, expiration", [
    ("7:00 PM alarm", AlertType.ALARM, day_at(18, 30)),
    ("6:30 PM swim alarm", AlertType.ALARM, day_at(18, 30)),
    ("Christmas reminder", AlertType.REMINDER, dt.date(2030, 12, 25)),
    ("tea timer", AlertType.TIMER, dt.timedelta(seconds=45)),
])
def test_a_name_that_the_user_chose_stays(name, alert_type, expiration):
    assert not has_default_name(stored(name, alert_type, expiration))
