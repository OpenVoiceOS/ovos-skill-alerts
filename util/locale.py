import datetime as dt
import re
from functools import lru_cache
from os.path import join, dirname, splitext
from typing import FrozenSet, List, Optional, Tuple, Union

from ovos_bus_client.message import Message
from ovos_bus_client.util import get_message_lang
from ovos_config.locale import get_default_lang
from chronologia import spoken
from chronologia.spoken import UnsupportedForm
from chronologia.written import written_time
from numtag import SpokenForm, spell
from ovos_skill_alerts.util import AlertType, Weekdays, WEEKDAYS, WEEKENDS, EVERYDAY
from ovos_skill_alerts.util.alert import Alert
from ovos_skill_alerts.util.config import use_24h_format, get_date_format
from ovos_spec_tools.resources import LocaleResources
from ovos_workshop.skills.ovos import join_word_list


# Grammatical gender of the noun that each number dialog counts, per language.
# A language not listed takes the writer default.
NOUN_GENDER = {
    # temporizador, minuteur, timer, temporitzador: masculine
    "timer_status": {"pt": "masculine", "es": "masculine", "fr": "masculine",
                     "it": "masculine", "ca": "masculine", "gl": "masculine"},
    # itens, tareas, tâches, cose, Einträge, elements, elementos, elementer, gjøremål
    "list_todo_num_deleted": {"pt": "masculine", "es": "feminine", "fr": "feminine",
                              "it": "feminine", "de": "masculine", "ca": "masculine",
                              "gl": "masculine", "da": "neuter", "nb": "neuter"},
    # entradas, entrées, voci, Einträge, entrades, rexistros, punkter
    "list_todo_subitems_added": {"pt": "feminine", "es": "feminine", "fr": "feminine",
                                 "it": "feminine", "de": "masculine", "ca": "feminine",
                                 "gl": "masculine", "nb": "neuter"},
    # lista, liste, Listen, llistes
    "list_todo_lists": {"pt": "feminine", "es": "feminine", "fr": "feminine",
                        "it": "feminine", "de": "feminine", "ca": "feminine",
                        "gl": "feminine"},
}


def spoken_number(n: int, lang: str, dialog: Optional[str] = None,
                  ordinal: bool = False) -> str:
    """`n` in words, in the gender of the noun that `dialog` counts."""
    gender = NOUN_GENDER.get(dialog, {}).get(lang.split("-")[0].lower())
    return spell(str(n), lang, gender=gender,
                 form=SpokenForm.ORDINAL if ordinal else SpokenForm.CARDINAL)[0].text


# The dialogs of these languages write the preposition of an hour and leave
# its article to the slot: "a {begin}" with "las nueve".
HOUR_ARTICLE = {"ca", "es", "gl"}
# The dialogs of these languages put the time after a preposition that the
# phrase cannot take: ru "в половина седьмого". The digits stay, in the case of
# the preposition: ru "в шесть двадцать одну".
DIGITS_AFTER_PREPOSITION = {"ru": "accusative"}
# The hours and the minutes, None for all, whose phrase chronologia reads as
# another time or not at all: cs "půl dvanácté dopoledne" (TigreGotico/chronologia#2417),
# da "fem over halv fem" (#2409), de "zwanzig nach zwölf mittags", eu "goizeko sei
# eta erdiak" (#2009), fa "ساعت دوازده و نیم نیمه‌شب" (#1991), hu "este háromnegyed
# hét" (#1983), it "e tre quarti" (#2419), kab "ttnac ɣir xemsa n tṣebḥit", nb
# "halv ett på ettermiddagen" (#2408), nl "halfzeven 's avonds" (#1580), ru
# "без четверти двенадцать утра" (#2417), sv "fem i halv fem" (#1580)
PHRASE_NOT_READ = {
    "cs": [({11}, {15, 30, 45}), (None, {5, 10, 20, 25, 35, 40, 50, 55})],
    "da": [(None, {25, 35})],
    "de": [({12}, None)],
    "eu": [({6, 7, 8, 18, 19, 20}, {30}), ({0, 12}, {15}), ({8, 14}, {35, 40, 45, 50, 55})],
    "fa": [({0}, {15, 30})],
    "hu": [({18}, {45})],
    "it": [({0, 12}, {45})],
    "kab": [({11, 23}, None)],
    "nb": [({12}, None), (None, {20, 25, 35, 40})],
    "nl": [(None, {20, 25, 30, 35, 40}), ({11, 23}, {45, 50, 55})],
    "pl": [(None, set(range(5, 60, 5)))],
    "ru": [({11, 23}, set(range(5, 60, 5)))],
    "sv": [(None, {25, 35})],
}
# fi "kaksi minuuttia yli kuusi" is read, and sv "två minuter över sex" gives no
# other time, as "sex noll två" does
ODD_MINUTES_IN_PHRASE = {"fi", "sv"}
# The minutes, None for all, that take the 24-hour clock where the phrase is not
# read, because the 12-hour digits are read as another time: cs "šest dvacet
# večer" is 20:00 (#2388), fr "quatre heures une du matin" is 4:00, pl "szósta
# trzydzieści wieczorem" starts at 19:30 (#2401)
FULL_CLOCK = {"cs": None, "fr": {1}, "pl": None}
# "para {begin}" cannot take the American "un cuarto para las siete", so all
# Spanish locales say "las siete menos cuarto".
CLOCK_TAG = {"es": "es-ES"}
# The dialogs of these languages take "tomorrow" in place of a date.
DAY_WORD = {"es", "gl", "pt"}

# The words of chronologia that it does not read, the words that it reads, and the
# hours: eu "gaueko hamarrak" (TigreGotico/chronologia#2009), fa "ساعت دو بامداد"
# (#1991), hu "hajnali öt óra" (#1983), it "quattro di notte" (#2410), ru
# "двадцать ноль-ноль" (#2388)
WORDS_NOT_READ = {
    "eu": [("goizaldeko", "goizeko", range(3, 6)), ("gaueko", "iluntzeko", range(21, 23)),
           ("gaueko hamaikak", "iluntzeko hamaikak", range(23, 24))],
    "fa": [("بامداد", "صبح", range(1, 4))],
    "hu": [("hajnali", "éjjel", range(1, 3)), ("hajnali", "reggel", range(3, 6))],
    "it": [("di notte", "di mattina", range(4, 6))],
    "ru": [("ноль-ноль", "ровно", range(10, 24))],
}


def _is_phrase_read(when: dt.datetime, base: str) -> bool:
    """Whether to say "half past six" and not "six thirty"."""
    # "fourteen minutes to six" is read as six o'clock (TigreGotico/chronologia#2418)
    if when.minute % 5 and base not in ODD_MINUTES_IN_PHRASE:
        return False
    return not any((hours is None or when.hour in hours)
                   and (minutes is None or when.minute in minutes)
                   for hours, minutes in PHRASE_NOT_READ.get(base, ()))


def spoken_clock(when: dt.datetime, lang: str, at: bool = False,
                 part_of_day: bool = False) -> str:
    """The clock time of ``when`` in words, on the clock of the configuration.

    :param at: with its preposition, for a dialog that has none
    :param part_of_day: on the 12-hour clock with the part of the day
    """
    base = lang.split("-")[0].lower()
    text = _written_clock(when, base, lang, at, part_of_day)
    for written, read, hours in WORDS_NOT_READ.get(base, ()):
        if when.hour in hours:
            text = text.replace(written, read)
    return text


def _written_clock(when: dt.datetime, base: str, lang: str, at: bool,
                   part_of_day: bool) -> str:
    """The clock time in the style that chronologia reads."""
    lang = CLOCK_TAG.get(base, lang)
    phrase_read = _is_phrase_read(when, base)
    full_clock = not phrase_read and base in FULL_CLOCK \
        and (FULL_CLOCK[base] is None or when.minute in FULL_CLOCK[base])
    if not part_of_day and (use_24h_format() or full_clock):
        clock = {"clock": "24h"}
        styles = ["digits"]
    else:
        clock = {"clock": "12h", "period": True}
        styles = ["phrase", "digits"] if phrase_read else ["digits"]
        # with no "ساعت" before it, "شش و نیم صبح" is read as the whole morning
        at = at or base == "fa"
        if base == "en" and styles == ["digits"]:
            # "the five forty-six in the afternoon alarm" is not read, "p.m." is
            text = spoken.spoken_time(lang, when.hour, when.minute, at=at, clock="12h")
            return f"{text} {'a.m.' if when.hour < 12 else 'p.m.'}"
    if at:
        for style in styles:
            try:
                return spoken.spoken_time(lang, when.hour, when.minute, at=True,
                                          style=style, **clock)
            except UnsupportedForm:
                # no source shows this time after a preposition in this style
                # (TigreGotico/chronologia#2063): fi "puoli seitsemän"
                continue
    # "на без четверти семь" is read, "шесть сорок пять вечера" is not
    elif base in DIGITS_AFTER_PREPOSITION and when.minute and (base, when.minute) != ("ru", 45):
        return spoken.spoken_time(lang, when.hour, when.minute, style="digits",
                                  case=DIGITS_AFTER_PREPOSITION[base], **clock)
    return spoken.spoken_time(lang, when.hour, when.minute, style=styles[0],
                              standalone=base in HOUR_ARTICLE, **clock)


def spoken_day(when: dt.date, lang: str, today: Optional[dt.date] = None) -> str:
    """The full date of ``when`` in words, or its day word next to ``today``."""
    return spoken.spoken_date(lang, day=when.day, month=when.month, year=when.year,
                              weekday=when.weekday(), standalone=True, now=today)


def spoken_day_and_clock(when: dt.datetime, lang: str,
                         today: Optional[dt.date] = None) -> str:
    """The date and the clock time of ``when`` in words."""
    if lang.split("-")[0].lower() not in DAY_WORD:
        today = None
    return f"{spoken_day(when, lang, today)}, {spoken_clock(when, lang, at=True)}"


def datetime_display(begin: dt.datetime,
                     end: Optional[dt.datetime] = None,
                     lang: str = None) -> str:
    lang = lang or get_default_lang()
    use_24h = use_24h_format()
    date_format = get_date_format()

    display = date_display(begin, date_format) + " " + \
              time_display(begin, use_24h, lang=lang)
    if end and end.date() != begin.date():
        display += " - " + date_display(end, date_format) + " " + \
                   time_display(end, use_24h, lang=lang)
    elif end:
        display += " - " + time_display(end, use_24h, lang=lang)

    return display


def time_display(dt_obj: dt.datetime,
                 use_24h: bool = True,
                 lang: str = None) -> str:
    lang = lang or get_default_lang()
    return written_time(lang, dt_obj.hour, dt_obj.minute,
                        clock="24h" if use_24h else "12h")


def date_display(dt_obj: dt.datetime,
                 date_format: str = "MDY") -> str:
    if date_format == "MDY":
        display = dt_obj.strftime('%-m/%-d/%Y')
    elif date_format == "DMY":
        display = dt_obj.strftime("%-d/%-m/%Y")
    elif date_format == "YMD":
        display = dt_obj.strftime("%Y/%-m/%-d")
    else:
        raise ValueError(f"Invalid date format: {date_format}")
    return display


@lru_cache(maxsize=1)
def _locale_resources() -> LocaleResources:
    """The skill's locale/ tree, read by the OVOS-INTENT-2 reference loader."""
    return LocaleResources(join(dirname(dirname(__file__)), "locale"))


def locale_voc_match(utterance: str, base_name: str, lang: str = None) -> bool:
    """Whether ``utterance`` holds a phrase of ``<base_name>.voc``, by the
    OVOS-INTENT-2 occurrence rule: whole words, ignoring case, accents and
    punctuation."""
    if not utterance:
        return False
    return _locale_resources().voc_match(utterance, base_name,
                                         lang or get_default_lang())

def translate(word, lang=None):
    """The first phrase of ``<word>.dialog`` for ``lang``.

    Raises FileNotFoundError when the locale has no such dialog.
    """
    lang = lang or get_default_lang()
    return _locale_resources().load_dialog(word, lang)[0]


def spoken_alert_type(alert_type: AlertType, lang: str = None) -> str:
    """
    Get a translated string for the specified alert_type
    :param alert_type: AlertType to be spoken
    :returns: translated string representation of alert_type
    """
    lang = lang or get_default_lang()
    if alert_type == AlertType.ALARM:
        return translate("alarm", lang)
    elif alert_type == AlertType.TIMER:
        return translate("timer", lang)
    elif alert_type == AlertType.REMINDER:
        return translate("reminder", lang)
    elif alert_type == AlertType.EVENT:
        return translate("event", lang)
    elif alert_type == AlertType.TODO:
        return translate("todo")
    return translate("alert", lang)


def get_words_list(res_name, lang: str = None) -> List[str]:
    """
    Returns the localized phrases of a skill resource, or [] if it is missing.
    :param res_name: ``<name>.voc`` (expanded) or ``<name>.dialog`` (verbatim)
    :param lang: the language of the resource
    """
    lang = lang or get_default_lang()
    name, extension = splitext(res_name)
    if extension == ".voc":
        return _locale_resources().voc_list(name, lang)
    if extension == ".dialog":
        try:
            return _locale_resources().load_dialog(name, lang)
        except FileNotFoundError:
            return []
    raise ValueError(f"not a .voc or .dialog resource: {res_name!r}")


@lru_cache(maxsize=None)
def request_openings(lang: str) -> FrozenSet[str]:
    """The words of the ``create_*.intent`` templates that stand in front of a time, and the
    templates with no slot: "set an alarm for", "new alarm". The words in front of a task, as
    in "remind me to", are not here."""
    templates = (template.partition("{")
                 for name in ("create_alarm", "create_reminder", "create_event")
                 for template in _locale_resources().load_intent(name, lang))
    return frozenset(words.strip().lower() for words, _, slot in templates
                     if words.strip() and slot in ("", "time}"))


def spoken_duration(alert_time: Union[dt.timedelta, dt.datetime],
                    anchor_time: Optional[dt.datetime] = None,
                    lang=None) -> str:
    """
    Returns a localized, human-readable string for the duration until a specified time.
    
    If `alert_time` is a `datetime`, calculates the duration from `anchor_time` (or now).
    Adjusts the resolution of the output (days, hours, minutes, or seconds) based on the length of the duration.
    
    Args:
        alert_time: The target time as a `datetime` or a duration as a `timedelta`.
        anchor_time: The reference time to count from if `alert_time` is a `datetime`.
        lang: Optional language code for localization.
    
    Returns:
        A localized string describing the duration until `alert_time`.
    """
    lang = lang or get_default_lang()
    if isinstance(alert_time, dt.datetime):
        anchor_time = anchor_time or \
                      dt.datetime.now(alert_time.tzinfo).replace(microsecond=0)
        remaining_time: dt.timedelta = \
            alert_time.astimezone(dt.timezone.utc) - anchor_time.astimezone(dt.timezone.utc)
    else:
        remaining_time = alert_time

    # changing resolution
    # days
    if remaining_time > dt.timedelta(weeks=1):
        _seconds = (remaining_time.total_seconds() // (60 * 60 * 24)) * (60 * 60 * 24)
    # hours
    elif remaining_time > dt.timedelta(days=1):
        _seconds = (remaining_time.total_seconds() // (60 * 60)) * (60 * 60)
    # minutes
    elif remaining_time > dt.timedelta(hours=1):
        _seconds = remaining_time.total_seconds() // 60 * 60
    # seconds
    else:
        _seconds = remaining_time.total_seconds()

    return spoken.spoken_duration(lang, int(_seconds))


def get_abbreviation(wd: Weekdays, lang=None) -> str:
    if wd == Weekdays.MON:
        return translate("abbreviation_monday", lang=lang)
    elif wd == Weekdays.TUE:
        return translate("abbreviation_tuesday", lang=lang)
    elif wd == Weekdays.WED:
        return translate("abbreviation_wednesday", lang=lang)
    elif wd == Weekdays.THU:
        return translate("abbreviation_thursday", lang=lang)
    elif wd == Weekdays.FRI:
        return translate("abbreviation_friday", lang=lang)
    elif wd == Weekdays.SAT:
        return translate("abbreviation_saturday", lang=lang)
    elif wd == Weekdays.SUN:
        return translate("abbreviation_sunday", lang=lang)


_INTENT_ALERT_TYPES = {
    "create_alarm": AlertType.ALARM,
    "create_timer": AlertType.TIMER,
    "create_reminder": AlertType.REMINDER,
    "create_event": AlertType.EVENT,
}

# vocabularies in priority order; the first one in the utterance names the type
_VOC_ALERT_TYPES = (
    ("alarm", AlertType.ALARM),
    ("wake", AlertType.ALARM),
    ("timer", AlertType.TIMER),
    ("event", AlertType.EVENT),
    ("reminder", AlertType.REMINDER),
    ("remind", AlertType.REMINDER),
)


def get_alert_type_from_intent(message: Message) \
        -> Tuple[AlertType, str]:
    """
    Determines the alert type of an intent message.

    A create intent names its type. For any other intent, the first alert
    type vocabulary found in the utterance decides, and AlertType.ALL is the
    answer when none is found. The message is not changed.

    Args:
        message: The intent message.

    Returns:
        A tuple of (AlertType, spoken_type), where spoken_type is the localized string for the detected alert type.
    """
    lang = get_message_lang(message)
    # the topic is "<skill_id>:<intent>", with a ".intent" suffix before ovos-workshop strips it
    intent_name = message.msg_type.rpartition(":")[2].removesuffix(".intent")
    alert_type = _INTENT_ALERT_TYPES.get(intent_name)
    if alert_type is None:
        utterance = message.data.get("utterance", "")
        alert_type = next((type_ for voc, type_ in _VOC_ALERT_TYPES
                           if voc_match(utterance, voc, lang)),
                          AlertType.ALL)
    return alert_type, spoken_alert_type(alert_type, lang)


def get_alert_type(message: Message) -> AlertType:
    """
    Get the alert type enum from the intent passed 
    :param message: Message associated with request
    :returns: alert type enum
    """
    return get_alert_type_from_intent(message)[0]


def spoken_weekday(weekday: Weekdays, lang: str) -> str:
    """
    Get a translated string for the specified weekday
    :param weekday: Weekday to be spoken
    :returns: translated string representation of weekday
    """
    if weekday == Weekdays.MON:
        return translate("monday", lang)
    if weekday == Weekdays.TUE:
        return translate("tuesday", lang)
    if weekday == Weekdays.WED:
        return translate("wednesday", lang)
    if weekday == Weekdays.THU:
        return translate("thursday", lang)
    if weekday == Weekdays.FRI:
        return translate("friday", lang)
    if weekday == Weekdays.SAT:
        return translate("saturday", lang)
    if weekday == Weekdays.SUN:
        return translate("sunday", lang)


def get_alert_dialog_data(alert: Alert,
                          lang: str,
                          anchor_date: dt.datetime = None,
                          at: bool = False) -> dict:
    """
    Parse a dict of data to be passed to the dialog renderer for the alert.
    :param alert: Alert to build dialog for
    :param lang: User language to be spoken
    :param at: give "begin" its preposition, for a dialog that has none
    :returns: dict dialog_data to pass to `speak_dialog`
    """
    lang = lang or alert.lang

    expired_time = alert.data["next_expiration_time"]
    expired_time = dt.datetime.fromisoformat(expired_time)
    spoken_type = spoken_alert_type(alert.alert_type, lang)
    default_name = spoken_type in alert.alert_name

    if anchor_date is None:
        anchor_date = dt.datetime.now(expired_time.tzinfo)
    # Check if expiration was some time today
    if anchor_date.date() != expired_time.date() and \
            not alert.has_repeat:
        if alert.is_all_day:
            spoken_time = f"{spoken_day(expired_time, lang)}, "
            spoken_time += translate("whole_day", lang)
        else:
            spoken_time = spoken_day_and_clock(expired_time, lang, anchor_date.date())
    else:
        if alert.is_all_day:
            spoken_time = translate("whole_day", lang)
        else:
            spoken_time = spoken_clock(expired_time, lang, at)

    # the name is set to an empty string if this is a default
    # the subsequent intent handler should decide how this is voiced
    data = {"begin": spoken_time,
            "whole_day": alert.is_all_day,
            "remaining": spoken_duration(expired_time,
                                         lang=lang),
            "name": "" if default_name else alert.alert_name,
            "kind": spoken_type}
    # add event end
    if alert.until and not alert.is_all_day:
        if anchor_date.date() != alert.until.date():
            spoken_time = spoken_day_and_clock(alert.until, lang, anchor_date.date())
        else:
            spoken_time = spoken_clock(alert.until, lang)
        data["end"] = spoken_time

    if alert.repeat_days:
        if alert.repeat_days == WEEKDAYS:
            data["repeat"] = translate("weekday", lang)
        elif alert.repeat_days == WEEKENDS:
            data["repeat"] = translate("weekend", lang)
        elif alert.repeat_days == EVERYDAY:
            data["repeat"] = translate("day", lang)
        else:
            data["repeat"] = join_word_list([spoken_weekday(day, lang)
                                             for day in alert.repeat_days],
                                            connector="and", sep=",", lang=lang)
    elif alert.repeat_frequency:
        data["repeat"] = spoken.spoken_duration(
            lang, int(alert.repeat_frequency.total_seconds()))

    if alert.prenotification:
        data["prenotification"] = spoken_clock(alert.prenotification, lang)

    return data


# TODO - get rid of this and use the skill methods, dont reimplement... pass skill object around if needed
def voc_match(utterance: str,
              resource: str,
              lang: str = None,
              exact: bool = False) -> bool:
    """
    Compares a string against a given words list
    If exact the utterance must be identical, otherwise a part of the sentence
    """
    if not resource or not utterance:
        return False
    else:
        if not resource.endswith(".voc"):
            resource = f"{resource}.voc"
        words = get_words_list(resource, lang)
        if exact:
            return any(w.strip().lower() == utterance.lower() for w in words)
        else:
            return any([re.match(r".*\b" + re.escape(w.lower()) + r"\b.*", utterance.lower()) for w in words])
