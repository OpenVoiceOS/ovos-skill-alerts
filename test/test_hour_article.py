"""spoken_clock writes the article of the hour in ca, es and gl, so no dialog line
writes it again, and no gl line puts a preposition that contracts before it."""
import datetime as dt
import re
from pathlib import Path

import pytest

from ovos_skill_alerts.util.locale import spoken_clock, spoken_day

LOCALE = Path(__file__).parents[1] / "locale"
SLOT = re.compile(r"\{(begin|end|prenotification)\}")
WRONG = {
    "ca-ES": r"\b(la|les) (la|les)\b",
    "es-CO": r"\b(la|las) (la|las)\b",
    "es-ES": r"\b(la|las) (la|las)\b",
    # a + as is "ás" and de + as is "das"
    "gl-ES": r"\b(á|ás|as|a|de) (as|a) (nove|unha)\b",
}


@pytest.mark.parametrize("hour", [1, 9])
@pytest.mark.parametrize("lang", sorted(WRONG))
def test_a_spoken_hour_has_one_article(lang, hour):
    spoken = spoken_clock(dt.datetime(2026, 1, 1, hour), lang)
    lines = {f"{path.name}: {line}": SLOT.sub(spoken, line)
             for path in (LOCALE / lang / "dialog").glob("*.dialog")
             for line in path.read_text(encoding="utf-8").splitlines() if SLOT.search(line)}
    assert lines
    assert [line for line, text in lines.items() if re.search(WRONG[lang], text)] == []


# The dialogs that a repeating alert or an overlap fills with a clock time only.
CLOCK_ONLY = {"alert_overlapping_ask", "alert_overlapping_duration_ask",
              "alert_rescheduled_prenotification", "confirm_alert_recurring",
              "confirm_alert_recurring_playback", "confirm_alert_recurring_script"}


@pytest.mark.parametrize("lang, wrong_hour, wrong_day", [
    ("ca-ES", r"(\ben|reproduirà|executarà|començarà) (la|les)\b", r"(?<!per )\ba demà\b"),
    ("es-CO", r"\ben (la|las)\b", r"\b(a|en) mañana\b"),
    ("es-ES", r"\ben (la|las)\b", r"\b(a|en) mañana\b"),
])
def test_the_preposition_fits_the_hour_and_the_day(lang, wrong_hour, wrong_day):
    nine = dt.datetime(2026, 1, 2, 9)
    hour = spoken_clock(nine, lang)
    day = f"{spoken_day(nine, lang, dt.date(2026, 1, 1))}, {spoken_clock(nine, lang, at=True)}"
    wrong = []
    for path in sorted((LOCALE / lang / "dialog").glob("*.dialog")):
        # "expired tomorrow" and "from the first hour to the second" take no such preposition
        if path.stem in ("list_alert_missed", "list_alert_w_duration"):
            continue
        for line in filter(SLOT.search, path.read_text(encoding="utf-8").splitlines()):
            if re.search(wrong_hour, SLOT.sub(hour, line)):
                wrong.append((path.stem, "hour"))
            if path.stem not in CLOCK_ONLY and re.search(wrong_day, SLOT.sub(day, line)):
                wrong.append((path.stem, "day"))
    assert wrong == []
