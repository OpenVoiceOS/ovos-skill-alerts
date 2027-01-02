"""A time that the skill says is never read as another time or as a range.

The known misreadings are in ``misread_times.tsv``, each with the issue of the
reader. A new one fails, and so does a row with no misreading left."""
import csv
import datetime as dt
from pathlib import Path
from unittest.mock import patch

import pytest
from chronologia import extract_timespans

from ovos_skill_alerts.util.locale import spoken_clock

from test_cancel_one_clock_time import _left

# the time in the cancel request of the user
CANCEL = {
    "ca-ES": "cancel·la l'alarma de {}", "cs-CZ": "zruš budík na {}",
    "da-DK": "slet alarmen klokken {}", "de-DE": "lösche den Wecker um {}",
    "en-US": "cancel the {} alarm", "es-CO": "cancela la alarma de {}",
    "es-ES": "cancela la alarma de {}", "eu-ES": "ezeztatu {} alarma",
    "fa-IR": "هشدار {} را لغو کن", "fi-FI": "peruuta hälytys kello {}",
    "fr-FR": "annule l'alarme de {}", "gl-ES": "cancela a alarma d{}",
    "hu-HU": "töröld a {} riasztást", "it-IT": "annulla la sveglia delle {}",
    "kab": "sfeḍ alarma n {}", "nb-NO": "avbryt alarmen klokken {}",
    "nl-NL": "annuleer het alarm van {}", "pl-PL": "anuluj alarm na {}",
    "pt-BR": "cancela o alarme das {}", "pt-PT": "cancela o alarme das {}",
    "ru-RU": "отмени будильник на {}", "sv-FI": "avbryt larmet klockan {}",
    "sv-SE": "avbryt larmet klockan {}",
}
# of the even and of the odd hours; each hour has its quarters
MINUTES = ((0, 15, 30, 31, 45, 46), (0, 1, 14, 15, 30, 45))


def known_misreadings():
    known = {}
    with open(Path(__file__).with_name("misread_times.tsv"), encoding="utf-8") as table:
        for row in csv.DictReader(table, delimiter="\t"):
            known[row["locale"], row["clock"]] = set(row["times"].split())
    return known


KNOWN = known_misreadings()


def cancel_request(lang, when):
    """The cancel request with the words that the skill says for the time."""
    return CANCEL[lang].format(spoken_clock(when, lang)).replace("delle una", "dell'una")


def is_misread(sentence, lang, when, clock):
    """Whether the reader makes another time or a range of the sentence."""
    anchor = when.replace(hour=(3, 10, 22)[when.hour % 3], minute=7) - dt.timedelta(days=1)
    for mention in extract_timespans(sentence, lang.split("-")[0], anchor):
        start, end = mention.span.start_datetime, mention.span.end_datetime
        if end - start > dt.timedelta(minutes=1):
            return True
        if (start.hour, start.minute) == (when.hour, when.minute):
            continue
        # "las seis treinta" says no half of the day on the 24-hour clock
        # (OpenVoiceOS/ovos-skill-alerts#557)
        if clock == "12h" or (start.hour % 12, start.minute) != (when.hour % 12, when.minute):
            return True
    return False


@pytest.mark.parametrize("clock", ["12h", "24h"])
@pytest.mark.parametrize("lang", sorted(CANCEL))
def test_the_reader_gives_the_time_that_was_said(lang, clock):
    misread = set()
    with patch("ovos_skill_alerts.util.locale.use_24h_format", return_value=clock == "24h"):
        for hour in range(24):
            for minute in MINUTES[hour % 2]:
                when = dt.datetime(2026, 3, 5, hour, minute)
                if is_misread(cancel_request(lang, when), lang, when, clock):
                    misread.add(f"{hour}:{minute:02}")
    known = KNOWN.get((lang, clock), set())
    assert not misread - known
    assert not known or misread, "the reader is repaired: remove the row"


@pytest.mark.parametrize("lang, times", [
    ("cs-CZ", ["11:15", "11:30", "11:45"]),
    ("en-US", ["05:46", "06:14", "06:45"]),
    ("eu-ES", ["03:00", "03:15", "10:15", "11:00"]),
    ("fa-IR", ["12:15", "12:30"]),
    ("hu-HU", ["01:00", "01:15", "01:30", "01:45", "06:30"]),
    ("kab", ["11:45", "11:50", "01:14"]),
    ("nl-NL", ["11:45", "11:50", "11:55", "06:21"]),
    ("ru-RU", ["06:45", "11:45", "09:00"]),
])
@pytest.mark.parametrize("evening", [False, True])
def test_the_alarm_twelve_hours_apart_stays(lang, times, evening):
    """The user says the time in the words of the skill."""
    for time in times:
        half = dt.datetime.strptime(time, "%H:%M")
        other = half + dt.timedelta(hours=12)
        said, stays = (other, half) if evening else (half, other)
        with patch("ovos_skill_alerts.util.locale.use_24h_format", return_value=False):
            sentence = cancel_request(lang, said)
        stored = [f"{when:%H:%M}" for when in (said, stays)]
        left, _ = _left(sentence, lang, now=10, stored=stored, full_clock=False)
        assert stored[1] in left, sentence


@pytest.mark.parametrize("lang, clock, times", [
    ("hu-HU", "12h", ["01:00", "02:00", "02:30", "03:00", "03:15", "04:00", "05:00", "05:45"]),
    ("ru-RU", "24h", ["11:00", "12:00"]),
])
def test_the_alarm_that_the_skill_names_is_cancelled(lang, clock, times):
    for time in times:
        when = dt.datetime.strptime(time, "%H:%M")
        with patch("ovos_skill_alerts.util.locale.use_24h_format", return_value=clock == "24h"):
            sentence = cancel_request(lang, when)
        left, _ = _left(sentence, lang, now=10, stored=[time, "20:10"], full_clock=clock == "24h")
        assert left == ["20:10"], sentence
