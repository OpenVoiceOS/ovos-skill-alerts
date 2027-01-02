# NEON AI (TM) SOFTWARE, Software Development Kit & Application Framework
# All trademark and other rights reserved by their respective owners
# Copyright 2008-2022 Neongecko.com Inc.
# Contributors: Daniel McKnight, Guy Daniels, Elon Gasper, Richard Leeds,
# Regina Bloomstine, Casimiro Ferreira, Andrii Pernatii, Kirill Hrymailo
# BSD-3 License
# Redistribution and use in source and binary forms, with or without
# modification, are permitted provided that the following conditions are met:
# 1. Redistributions of source code must retain the above copyright notice,
#    this list of conditions and the following disclaimer.
# 2. Redistributions in binary form must reproduce the above copyright notice,
#    this list of conditions and the following disclaimer in the documentation
#    and/or other materials provided with the distribution.
# 3. Neither the name of the copyright holder nor the names of its
#    contributors may be used to endorse or promote products derived from this
#    software without specific prior written permission.
# THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS"
# AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO,
# THE IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR
# PURPOSE ARE DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT HOLDER OR
# CONTRIBUTORS  BE LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL,
# EXEMPLARY, OR CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT LIMITED TO,
# PROCUREMENT OF SUBSTITUTE GOODS OR SERVICES; LOSS OF USE, DATA,
# OR PROFITS;  OR BUSINESS INTERRUPTION) HOWEVER CAUSED AND ON ANY THEORY OF
# LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY, OR TORT (INCLUDING
# NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE OF THIS
# SOFTWARE,  EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.

import datetime as dt
import re
from itertools import pairwise
from time import time
from typing import Optional, Iterable, List, Union, Tuple, Any, Set
from uuid import uuid4

from dateutil.relativedelta import relativedelta
from dateutil.tz import resolve_imaginary
from ovos_bus_client.message import Message, dig_for_message
from ovos_bus_client.util import get_message_lang
from ovos_config.locale import get_default_lang, get_default_tz
import chronologia
from chronologia import DAY_PARTS, DateSpan, DurationMention, Recurrence, TimeMention, \
    extract_durations, extract_recurrence, extract_timespan, extract_timespans
from chronologia.spoken import UnsupportedForm
from chronologia.written import written_date
from numtag import Kind, NumberMention, Reason, tag_numbers
from ovos_skill_alerts.util import AlertPriority, Weekdays, AlertType, DAVType, EVERYDAY, LOCAL_USER
from ovos_skill_alerts.util.alert import Alert
from ovos_skill_alerts.util.config import use_24h_format, find_resource_file, get_date_format, get_session_tz
from ovos_skill_alerts.util.locale import (
    voc_match,
    spoken_alert_type,
    spoken_clock,
    get_words_list,
    spoken_duration,
    time_display,
    get_alert_type
)
from ovos_utils.log import LOG
from ovos_utterance_normalizer import UtteranceNormalizerPlugin
from rapidfuzz import fuzz


#: A span this narrow names an instant: "at 9 am" is a minute wide.
_INSTANT = dt.timedelta(minutes=1)
# the hours after midnight that belong to the night of the day before
_NIGHT = dt.timedelta(hours=6)


def _wall_clock(anchor: Optional[dt.datetime]) -> dt.datetime:
    """The anchor as chronologia reads it: a naive wall-clock time.

    With no anchor, "now" is the wall clock of the configured time zone.
    """
    anchor = anchor or dt.datetime.now(get_default_tz())
    return anchor.replace(tzinfo=None)


def extract_duration(text: str, lang: str,
                     anchor: Optional[dt.datetime] = None
                     ) -> Tuple[Optional[dt.timedelta], str]:
    """Read a length of time with chronologia.

    A month or a year is counted on the calendar from ``anchor``.
    :returns: the duration and the words around it, or (None, text)
    """
    found = chronologia.extract_duration(text, lang.split("-")[0].lower(),
                                         anchor=_wall_clock(anchor))
    if found is None:
        return None, text
    return found.duration, found.remainder


def _day_parts(code: str) -> set:
    """The (start, end) times of the locale's parts of the day."""
    own = {(part.start, part.end) for part in DAY_PARTS.values() if part.lang == code}
    return own or {(part.start, part.end) for part in DAY_PARTS.values() if part.lang is None}


def _is_late_range(text: str, lang: str, span: DateSpan, wall: dt.datetime) -> bool:
    """Whether ``span`` is a range of clocks that has started at ``wall``, and
    the text names no day for it: "from 9 am to 3 pm" at 13:04."""
    # a time with a zone counts as the same time on the wall clock
    start, end = (time.replace(tzinfo=None) for time in (span.start_datetime, span.end_datetime))
    code = lang.split("-")[0].lower()
    return start < wall and _INSTANT < end - start < dt.timedelta(days=1) \
        and (start.time(), end.time()) not in _day_parts(code) \
        and not _names_day(text, lang, wall) \
        and not _opens_with_day_part(text, code, wall)


def _opens_with_day_part(text: str, code: str, wall: dt.datetime) -> bool:
    """Whether a day or a part of the day stands before the clocks: "this
    afternoon from 1 to 5", and not "from 1 to 5 in the afternoon"."""
    parts = _day_parts(code)
    for word in re.finditer(r"\S+", text):
        found = extract_timespan(text[:word.end()], code, wall)
        start, end = (found.span.start_datetime, found.span.end_datetime) if found else (None, None)
        # noon and midnight are parts one minute wide, and they are clocks here
        if start and end and end - start > _INSTANT and (
                _is_whole_days(found.span) or (start.time(), end.time()) in parts):
            return True
    return False


def _read_timespan(text: str, lang: str, anchor: Optional[dt.datetime] = None,
                   new_entry: bool = False
                   ) -> Optional[Tuple[dt.datetime, Optional[dt.datetime], str]]:
    """Read a point in time with chronologia, and the days it covers.

    chronologia answers the stretch of time a phrase names. An alert needs
    one instant, so the start of the span answers, with one exception: a
    part of the day said with no clock ("tomorrow morning", "tonight")
    answers the middle of its band, cut at midnight, or the anchor once
    that middle has passed. These are rulings 10 and 10a of the chronologia
    disagreement classes.

    A span of whole days ("tomorrow", "this week") also gives its last
    second, so a time frame covers every day the phrase names.
    :param new_entry: the text gives the time of a new or a moved alert, which
        does not start in the past. A range of clocks that has started is then
        that of the next day, unless the text names its day
    :returns: the instant and the last second of a span of whole days (or
        None), both in the anchor's zone, and the words around them; or None
    """
    code = lang.split("-")[0].lower()
    wall = _wall_clock(anchor)
    found = extract_timespan(text, code, wall)
    if found is None:
        return None
    start, end = found.span.start_datetime, found.span.end_datetime
    if start is None or end is None:
        return None
    if new_entry and _is_late_range(text, lang, found.span, wall):
        start, end = start + dt.timedelta(days=1), end + dt.timedelta(days=1)
    zone = anchor.tzinfo if anchor else get_default_tz()
    last = None
    if start.time() == dt.time() and end - start >= dt.timedelta(days=1):
        last = (end - dt.timedelta(seconds=1)).replace(tzinfo=zone)
    elif end - start > _INSTANT and (start.time(), end.time()) in _day_parts(code):
        end = min(end, start.replace(hour=0, minute=0, second=0, microsecond=0)
                  + dt.timedelta(days=1))
        middle = start + (end - start) / 2
        start = wall if middle < wall < end else middle
    return start.replace(tzinfo=zone), last, found.remainder


def _read_new_time(text: str, lang: str, anchor: dt.datetime, new_entry: bool,
                   is_event: bool, has_end: bool = False
                   ) -> Optional[Tuple[Union[dt.datetime, dt.timedelta], Optional[dt.datetime],
                                       str, Optional[dt.timedelta]]]:
    """Read the time of a new alert: a clock time or a day, or a length that the
    words count from now.

    "At 6 pm to run for an hour" is 6 pm, and "in 2 hours to leave at 6 pm" is 2 hours.
    :param is_event: a length with "for" is that of the event, also beside the word "reminder"
    :param has_end: the alert has a place for the end of "at 9 am for one hour".
        Without it the length stays in the words around the time
    :returns: the time, the last second of a span of whole days, the words around
        them, and the length until the end. None for a text with no time, or with a length alone
    """
    code, wall = lang.split("-")[0].lower(), _wall_clock(anchor)
    if not _dated_mentions(text, code, wall):
        return None
    lengths = extract_durations(text, code, anchor=wall)
    # "a reminder about the 5 pm call for 20 minutes" can be due in 20 minutes
    counts_from_now = not is_event and any(voc_match(text, noun, lang)
                                           for noun in ("reminder", "alert"))
    of_the_thing = [found for found in lengths
                    if not counts_from_now and _is_length_of_the_thing(text, found, lang)]
    counted = [found for found in lengths if found not in of_the_thing
               and not _is_part_of_a_time(text, found, code, wall)]
    request = _blank(text, of_the_thing)
    if counted:
        length, rest = extract_duration(request, lang, anchor)
        return length, None, _blank(text, counted) if of_the_thing else rest, None
    found = _read_timespan(request, lang, anchor, new_entry)
    if not found or not of_the_thing:
        return found and (*found, None)
    length = of_the_thing[0]
    if has_end and not found[1] and length.duration < dt.timedelta(days=1):
        # with an end after 24 hours or more, the alert would ring each day until then
        return *found, length.duration
    return *found[:2], f"{found[2]} {text[slice(*length.char_span)]}", None


def _blank(text: str, mentions: Iterable[Union[DurationMention, TimeMention]]) -> str:
    """``text`` with spaces in the place of the mentions."""
    for mention in mentions:
        first, last = mention.char_span
        text = text[:first] + " " * (last - first) + text[last:]
    return text


def _is_length_of_the_thing(text: str, length: DurationMention, lang: str) -> bool:
    """Whether a word such as "for" says it: "at 6 pm to run for about an hour".

    The length counts from now in "for an hour from now". Nothing says what "at 6 pm
    to do a 20 minute workout" means.
    """
    first, last = length.char_span
    about, length_for, from_now = (
        "|".join(re.escape(word) for word in get_words_list(f"{name}.voc", lang)) or "(?!)"
        for name in ("length_about", "length_for", "from_now"))
    return bool(re.search(rf"(?i)\b(?:{length_for})(?:\s+(?:{about}))*\s*$", text[:first])) \
        and not re.match(rf"(?i)\s*(?:{from_now})\b", text[last:])


def _is_part_of_a_time(text: str, length: DurationMention, code: str, wall: dt.datetime) -> bool:
    """Whether the length and a clock are one time: "in 3 days at 9 am", "an hour before 5 pm"."""
    first, last = length.char_span
    times = []
    for other in _dated_mentions(_blank(text, [length]), code, wall):
        start = other.span.start_datetime
        if first < other.char_span[0]:
            # de "18 Uhr zehn Minuten" is not ten past six
            times += [start - length.duration, start + length.duration]
        if length.duration >= dt.timedelta(days=1):
            times.append(dt.datetime.combine((wall + length.duration).date(), start.time()))
    return any(mention.char_span[0] < last and first < mention.char_span[1]
               and mention.span.start_datetime in times
               for mention in _dated_mentions(text, code, wall))


def _read_clock_time(text: str, lang: str, wall: dt.datetime
                     ) -> Optional[Tuple[List[dt.datetime], str]]:
    """Read the one clock time that a text names.

    :returns: the next time, and for an open half of the day ("half past six")
        also the one 12 hours apart, with the words around it. None for a
        length, a range, a day, and a text with another number or time: sv
        "klockan nio fyrtiofem" is read as nine o'clock (TigreGotico/chronologia#2388)
    """
    code = lang.split("-")[0].lower()
    part = _part_of_day(text, code, wall)
    if part:
        # "the 6:30 alarm this evening"
        first, last = part.char_span
        words = text[:first] + " " * (last - first) + text[last:]
        clock = _read_clock_time(words, lang, wall)
        if clock is None:
            return None
        times, rest = clock
        # "12:30" alone is noon, and "12:30 tonight" is not. "12:30 pm" and
        # "noon" say their half
        said = "".join(char for char, left in zip(words, rest) if left == " ")
        if len(times) == 1 and times[0].hour == 12 \
                and not any(char.isalpha() for char in _without(said, "answer_time_words", lang)):
            times = [times[0] - dt.timedelta(hours=12), times[0]]
        return (_in_part_of_day(times, part.span), rest) if len(times) > 1 else None
    readings = []
    for anchor in _anchors(wall):
        clocks, rest = [], text
        for mention in extract_timespans(text, code, anchor):
            start, end = mention.span.start_datetime, mention.span.end_datetime
            first, last = mention.char_span
            rest = rest[:first] + " " * (last - first) + rest[last:]
            if start is None or end is None:
                continue
            if end - start <= _INSTANT:
                clocks.append(start)
        if len(clocks) != 1:
            return None
        readings.append((clocks[0], rest))
    (time, rest), (later, _) = readings
    is_open = (time.minute, abs(time.hour - later.hour)) == (later.minute, 12)
    if not (is_open or time.time() == later.time()) \
            or any(voc_match(rest, joiner, lang) for joiner in ("and", "until", "before_after")) \
            or any(rest[number.char_span[0]] != " " and number.value.strip("0")
                   and Reason.ARTICLE not in number.reasons for number in tag_numbers(text, code)):
        return None
    if not is_open:
        return [time], rest
    # "the evening alarm at 6:30" is one mention, and open
    words = text
    for number in tag_numbers(text, code):
        first, last = number.char_span
        words = words[:first] + " " * (last - first) + words[last:]
    part = _part_of_day(words, code, wall)
    return _in_part_of_day([time, later], part.span) if part else [time, later], rest


def _anchors(wall: dt.datetime) -> Tuple[dt.datetime, dt.datetime]:
    """Two times to read a text from. An hour with an open half of the day gives
    the other half from the second one, and "in two hours" another minute."""
    return wall, wall + dt.timedelta(hours=12, minutes=1)


def _unread_numbers(text: str, rest: str, code: str) -> List[NumberMention]:
    """The numbers of ``text`` that no time holds, also not in part: "a quarter" in "a
    quarter past 7". ``rest`` has a space for each character of a time."""
    return [number for number in tag_numbers(text, code)
            if rest[slice(*number.char_span)] == text[slice(*number.char_span)]
            and number.value.strip("0") and Reason.ARTICLE not in number.reasons]


def _part_of_day(text: str, code: str, wall: dt.datetime) -> Optional[TimeMention]:
    """The first mention in ``text`` that is only a part of the day."""
    for mention in extract_timespans(text, code, wall):
        start, end = mention.span.start_datetime, mention.span.end_datetime
        # en noon is a part of the day too, one minute wide
        if start and end and end - start > _INSTANT \
                and (start.time(), end.time()) in _day_parts(code):
            return mention
    return None


def _in_part_of_day(times: List[dt.datetime], part: DateSpan) -> List[dt.datetime]:
    """The one of two times 12 hours apart that a part of the day names, or
    both when it names none or both."""
    fitting = [time for time in times if _fits_part_of_day(time, part)]
    return fitting if len(fitting) == 1 else times


def _fits_part_of_day(time: dt.datetime, part: DateSpan) -> bool:
    """Whether people call ``time`` by a part of the day.

    - its band holds the time
    - an evening or a night: 18:00 to midnight
    - the three hours before the band: 23:30 for a night from midnight, and
      11:30 is not surely "the afternoon"
    - an afternoon: from its start to midnight
    - a morning: from midnight to noon
    """
    start, day = part.start_datetime, dt.timedelta(days=1)
    after = (dt.datetime.combine(start, time.time()) - start.replace(tzinfo=None)) % day
    if after < part.end_datetime - part.start_datetime:
        return True
    if start.hour >= 18:
        return time.hour >= 18
    if day - after <= dt.timedelta(hours=3):
        return True
    if start.hour >= 12:
        return time.hour >= start.hour
    return start.hour > 0 and time.hour < 12


def extract_datetime(text: str, lang: str,
                     anchor: Optional[dt.datetime] = None,
                     new_entry: bool = False
                     ) -> Optional[Tuple[dt.datetime, str]]:
    """Read a point in time with chronologia, as ``_read_timespan`` does.

    :returns: the instant in the anchor's zone and the words around it, or None
    """
    found = _read_timespan(text, lang, anchor, new_entry)
    if found is None:
        return None
    return found[0], found[2]


def extract_count(text: str, lang: str) -> Optional[int]:
    """Read the first whole number in ``text`` with numtag.

    A word that is also an article ("an alarm", "uma hora") is no count,
    unless no word follows it: the answer "um" to "which one?" is 1. An
    article followed only by courtesy words ("um por favor") is 1 too.
    """
    courtesy = sorted(get_words_list("courtesy.voc", lang), key=len, reverse=True)
    for mention in tag_numbers(text, lang.split("-")[0].lower()):
        if not mention.value.lstrip("-").isdigit():
            continue
        remainder = text[mention.char_span[1]:]
        for phrase in courtesy:
            remainder = re.sub(r"(?i)(?<!\w)" + re.escape(phrase) + r"(?!\w)", " ", remainder)
        followed = any(c.isalnum() for c in remainder)
        if Reason.ARTICLE in mention.reasons and followed:
            continue
        return int(mention.value)
    return None


class Tokens(list):
    def __init__(self, chunks: list, message: Message = None):
        super().__init__(chunks)
        self.original: list = self[:]
        self.original_str: str = " ".join(self.original)
        self.message = message
        self.time_stripped = False
        self.extracted_time: Union[dt.datetime, dt.timedelta] = None
        self.extracted_last: Optional[dt.datetime] = None
        self.counted_from_now = False
        self.extracted_length: Optional[dt.timedelta] = None

    @property
    def lang(self):
        return get_message_lang(self.message)

    def unmatched(self, original=False):
        if original:
            list_ = self.original
        else:
            list_ = self
        return [chunk for chunk in list_ if
                not (self.is_matched(chunk) or
                     chunk in get_words_list("noise_words.voc", self.lang))]

    def is_matched(self, chunk):
        return any([tag["match"] == chunk
                    for tag in self.message.data["__tags__"]])

    def strip_time(self):
        if self.time_stripped:
            return

        time_data = []
        lang = get_message_lang(self.message)
        for i, token in enumerate(self):
            if self.is_matched(token):
                continue
            # one chunk can name several times: "monday and thursday at 9 am"
            remainder = token
            while remainder:
                time_, rest = extract_duration(remainder, lang)
                if time_ is None:
                    found = extract_datetime(remainder, lang)
                    if not found:
                        break
                    time_, rest = found
                if time_:
                    time_data.append(time_)
                if len(rest) >= len(remainder):
                    break
                remainder = rest
            self[i] = remainder

        self.extracted_time = time_data[0] if time_data else None

    def clear(self):
        self[:] = self.original
        self.time_stripped = False

        return self


def tokenize_utterance(message: Message) -> Tokens:
    """
    Get utterance tokens, split on matched vocab
    :param message: Message associated with intent match
    :returns: list of utterance tokens where a tag defines a token
    """
    utterance: str = message.data.get("utterance", "").lower()
    if utterance is None:
        return Tokens([], message)

    tags = message.data.get("__tags__")
    if tags is None:
        message.data["__tags__"] = []
        chunks = [utterance]
    else:
        tags.sort(key=lambda tag: tag["start_token"])
        extracted_words = [tag.get("match") for tag in tags]
        chunks = list()
        for word in extracted_words:
            parsed, utterance = utterance.split(word, 1)
            # strip possible connectors left behind due to split
            parsed = parsed.strip("-")
            chunks.extend((parsed, word))
        chunks.append(utterance)
    # chronologia folds spelled numbers itself, and a normaliser that drops
    # the "e" of pt "seis e meia" or rewrites the clock loses the time.
    return Tokens([chunk.strip() for chunk in chunks if chunk.strip()], message)


def parse_media_time_from_message(message: Message) -> Optional[dt.datetime]:
    """
    Parse a time named inside the media part of a request, such as
    "music at 6 am" in "set the alarm to play music at 6 am".
    It goes through the create path's parser, not ``extract_dt_or_duration``, so
    a request reads as the same time here as when it creates the alarm.
    The alarm words are removed first, so an alarm-clock word that holds a
    time word (fa-IR "ساعت هشدار") is not read as a time. A request whose
    media slot names no time returns None, even when a time elsewhere in
    the utterance picks which alarm to change ("my 7 am alarm").
    :param message: Message associated with intent match
    :returns: Parsed datetime or None if the media part holds no time
    """
    media = message.data.get("mediakind")
    if not media:
        return None
    media_message = Message(message.msg_type,
                            {**message.data, "utterance": media, "__tags__": []},
                            message.context)
    tokens = tokenize_utterance(media_message)
    _strip_voc_phrase(tokens, "alarm", get_message_lang(message))
    return parse_alert_time_from_message(media_message, tokens, new_entry=True)


def round_nearest_minute(alert_time: dt.datetime,
                         cutoff: dt.timedelta = dt.timedelta(minutes=10)) -> \
        dt.datetime:
    """
    Round an alert time to the nearest minute if it is longer than the cutoff
    :param alert_time: requested alert datetime
    :param cutoff: minimum delta to consider rounding the alert time
    :returns: datetime rounded to the nearest minute if delta exceeds cutoff
    """
    if alert_time <= dt.datetime.now(alert_time.tzinfo) + cutoff:
        return alert_time
    else:
        new_alert_time = alert_time.replace(second=0).replace(microsecond=0)
    return new_alert_time


def _day_and_month(day: dt.date, lang: str) -> str:
    """The day with the name of its month, in the order of the configuration
    when the language writes that order: "March 4", "4 March"."""
    date = {"day": day.day, "month": day.month, "width": "long"}
    try:
        return written_date(lang, order=get_date_format(), **date)
    except UnsupportedForm:
        return written_date(lang, **date)


def get_default_alert_name(alert_time: Union[dt.date, dt.datetime, dt.timedelta],
                           alert_type: AlertType,
                           timezone: dt.tzinfo = None,
                           now_time: Optional[dt.datetime] = None,
                           lang: str = None) -> \
        Optional[str]:
    """
    Build a default name for the specified alert
    :param alert_time: datetime of next alert expiration
    :param alert_type: AlertType of alert to name
    :param now_time: datetime to anchor timers for duration
    :param lang: Language to format response in
    :return: name for alert
    """
    if alert_time is None:
        return spoken_alert_type(alert_type, lang)
    if isinstance(alert_time, dt.datetime):
        alert_time = resolve_imaginary(alert_time)      # 02:30 can be skipped

    timezone = timezone or alert_time.tzinfo if \
        isinstance(alert_time, dt.datetime) else get_default_tz()
    now_time = now_time or dt.datetime.now(tz=timezone)
    lang = lang or get_default_lang()
    if alert_type == AlertType.TIMER:
        time_str = spoken_duration(alert_time, now_time, lang)
    # TODO ordinalize (LF)
    elif alert_time.__class__ == dt.date:
        time_str = _day_and_month(alert_time, lang)
    else:
        if isinstance(alert_time, dt.timedelta):
            alert_time += now_time
        time_str = time_display(alert_time, use_24h_format(), lang)
    return f"{time_str} {spoken_alert_type(alert_type, lang)}"


def has_default_name(alert: Alert, lang: str = None) -> bool:
    """
    Check if the alert name is a default name (ie not specifically named)
    :param alert_name: name of alert to check
    :param lang: language to format response in
    :return: True if alert_name is the default name for the alert
    """
    lang = lang or alert.lang
    expiration = alert.expiration.date() if alert.is_all_day else alert.expiration
    default_name = get_default_alert_name(expiration,
                                          alert.alert_type,
                                          alert.timezone,
                                          alert.created,
                                          lang)
    return alert.alert_name == default_name or _names_its_own_time(alert, lang)


def has_chosen_name(alert: Alert, lang: str) -> bool:
    """Whether the user chose the name of the alert. "alarm" is no name."""
    return bool(alert.alert_name) and not has_default_name(alert, lang) \
        and not any(voc_match(alert.alert_name, kind, lang, exact=True)
                    for kind in ("alarm", "wake"))


# "6:30 PM", "18:30 uhr", "06:30 uhr abends"
_STORED_CLOCK = re.compile(r"(\d{1,2}):(\d\d)(?: uhr)?"
                           r"(?: (?:AM|PM|morgens|nachmittags|abends|nachts))?")


def _names_its_own_time(alert: Alert, lang: str) -> bool:
    """Whether the name is the time and the type of the alert in another
    spelling than that of ``get_default_alert_name``. Stored names have such
    spellings: "forty five seconds timer", "18:30 uhr wecker"."""
    kind = spoken_alert_type(alert.alert_type, lang)
    due = alert.expiration
    if due is None or not alert.alert_name.endswith(f" {kind}"):
        return False
    text = alert.alert_name[:-len(kind)].strip()
    if alert.alert_type == AlertType.TIMER:
        length, rest = extract_duration(text, lang, alert.created)
        return length is not None and not rest.strip() and \
            spoken_duration(length, lang=lang) == \
            spoken_duration(due, alert.created, lang)
    if alert.is_all_day:
        # "Christmas reminder" names a day too, but the user chose that name
        found = extract_datetime(text, lang, alert.created) \
            if re.search(r"\d", text) else None
        return found is not None and not found[1].strip() and \
            (found[0].month, found[0].day) == (due.month, due.day)
    clock = _STORED_CLOCK.fullmatch(text)
    return clock is not None and int(clock[2]) == due.minute and \
        int(clock[1]) in (due.hour, due.hour % 12 or 12)


def first_repeat(time: dt.datetime, repeat_days: Union[Set[Weekdays], List[Weekdays], None],
                 text: str = "", lang: str = None, request: str = None) -> dt.datetime:
    """The first time from ``time`` on that is on a repeat day, at the same clock time.

    A day that ``text`` names for ``time`` stays: "tomorrow at 7 and every weekday".
    :param request: the whole request, when ``text`` is only what is left without
        the repeat. A day directly behind another one is a part of it there: de
        "jeden Montag Morgen um 7" is no "morgen um 7"
    """
    if not repeat_days or Weekdays(time.weekday()) in repeat_days:
        return time
    now, request = _wall_clock(dt.datetime.now(time.tzinfo)), request or text
    named = _split_day(text, lang, now)[0] if text else None
    if named and named[0] <= time.replace(tzinfo=None) < named[1]:
        mentions = _dated_mentions(request, lang.split("-")[0].lower(), now)
        ends = {mention.char_span[1] for mention in mentions}
        if any(named[0] <= mention.span.start_datetime.replace(tzinfo=None) < named[1]
               and len(request[:mention.char_span[0]].rstrip()) not in ends
               for mention in mentions):
            return time
    while Weekdays(time.weekday()) not in repeat_days:
        time += dt.timedelta(days=1)
    return time


def _clock_of_named_days(request: str, lang: str, wall: dt.datetime) -> Optional[dt.time]:
    """The clock time of a repeat on named weekdays, or None for every other repeat, for
    one with two clock times and for one with an exception.

    It is read as at the start of the day: "at 8" is 08:00 and "evenings at 8" is 20:00,
    whatever the time of the request.
    """
    found = extract_recurrence(request, lang.split("-")[0].lower(),
                               dt.datetime.combine(wall, dt.time()))
    rule = found and found.recurrence
    if not isinstance(rule, Recurrence) or rule.freq != "WEEKLY" or len(rule.byhour or ()) != 1 \
            or [day for _, day in rule.byday] in ([0, 1, 2, 3, 4], [5, 6]) \
            or voc_match(found.remainder, "exception", lang):
        return None
    return dt.time(rule.byhour[0], *(rule.byminute or ())[:1])


def _has_second_clock(request: str, lang: str, wall: dt.datetime) -> bool:
    """Whether a repeat has more than one clock time: "every tuesday at 8 and at 20".

    "Every tuesday at 8 about the trains at 9 and at 10" has one, and "every day at 8 and on
    friday at 9" is two repeats.
    """
    code = lang.split("-")[0].lower()
    found = extract_recurrence(request, code, wall)
    if found and isinstance(found.recurrence, Recurrence) and len(found.recurrence.byhour) > 1:
        return True
    # no rule holds "at 7:00 and at 7:30". Without the second clock it is one, and takes the
    # last word of the first clock from the remainder
    clocks = [mention.char_span for mention in _dated_mentions(request, code, wall)
              if not _is_whole_days(mention.span)]
    for (_, end), (start, stop) in pairwise(clocks):
        words = request[end:start]
        if voc_match(words, "and", lang) and not _without(
                _without(words, "and", lang), "answer_time_words", lang).strip() \
                and not _names_day(request[start:stop], lang, wall):
            found = extract_recurrence(request[:end] + request[stop:], code, wall)
            return bool(found) and isinstance(found.recurrence, Recurrence) \
                and bool(found.recurrence.byhour) \
                and request[:end].split()[-1] not in found.remainder.split()
    return False


def build_alert_from_intent(message: Message) -> Optional[Alert]:
    """
    Parses alert parameters from an intent message and constructs an Alert object.
    
    Extracts relevant alert information such as context, timezone, anchor time, tokens, alert type, repeat schedule, priority, alert time, end condition, audio file, and alert name from the provided message. Handles special cases for timers and all-day alerts. Returns an Alert instance if all required parameters are present, or None otherwise.
    
    Args:
        message: The message containing the intent and alert details.
    
    Returns:
        An Alert object constructed from the parsed parameters, or None if required parameters are missing.
    """
    lang = get_message_lang(message)
    LOG.debug(f"{lang}, {type(lang)}")

    data = dict()
    data["context"] = parse_alert_context_from_message(message)
    data["message_context"] = message.context

    timezone = get_session_tz(message)
    timestamp = data.get("context").get("created")
    anchor_time = dt.datetime.fromtimestamp(timestamp).astimezone(timezone)

    tokens = tokenize_utterance(message)
    alert_type = get_alert_type(message)

    repeat = parse_repeat_from_message(message, tokens)
    if isinstance(repeat, dt.timedelta):
        repeat_interval = repeat
        repeat_days = None
    else:
        repeat_days = repeat
        repeat_interval = None

    # Parse data in a specific order since tokens are mutated in parse methods
    data["priority"] = parse_alert_priority_from_message(message, tokens)
    text = " ".join(tokens)
    # a repeating alert whose time is over waits for its next day by itself
    alert_time = parse_alert_time_from_message(message, tokens, timezone, anchor_time,
                                               new_entry=not repeat, alert_type=alert_type)
    # an alert rings at one clock time of its days, so the skill asks which one
    asks_for_time = not tokens.counted_from_now and _has_second_clock(
        message.data["utterance"].lower(), lang, _wall_clock(anchor_time))
    if asks_for_time:
        alert_time = None
    clock = None
    if repeat_days and not tokens.counted_from_now:
        clock = _clock_of_named_days(message.data["utterance"].lower(), lang, _wall_clock(anchor_time))
    if clock and not (alert_time and alert_time.time() == clock):
        alert_time = dt.datetime.combine(alert_time or anchor_time, clock, timezone)
        if alert_time < anchor_time:
            alert_time += dt.timedelta(days=1)
    if alert_time and not tokens.counted_from_now:
        alert_time = first_repeat(alert_time, repeat_days, text, lang, message.data["utterance"])
    until = parse_end_condition_from_message(message, tokens, timezone, alert_time or anchor_time)
    data["audio_file"] = parse_audio_file_from_message(message, tokens)

    if tokens.extracted_length and alert_time and not until:
        until = add_elapsed(alert_time, tokens.extracted_length)
    if isinstance(until, (dt.timedelta, relativedelta,)):
        until = (alert_time or anchor_time) + until

    if alert_type == AlertType.TIMER and alert_time is None:
        # stopwatch timer
        alert_time = anchor_time
        data["context"]["stopwatch_mode"] = True
    elif alert_time is None and not asks_for_time:
        if repeat_interval:
            alert_time = add_elapsed(anchor_time, repeat_interval)
        elif until:
            alert_time = until

    if ((message.data.get("all_day") or voc_match(message.data["utterance"], "all_day", lang=lang))
            and alert_time is not None):
        alert_time = alert_time.date()

    data["expiration"] = alert_time
    data["until"] = until
    data["repeat_frequency"] = repeat_interval
    data["repeat_days"] = repeat_days

    data["alert_name"] = parse_alert_name_from_message(message, tokens) \
                         or get_default_alert_name(alert_time,
                                                   get_alert_type(message),
                                                   timezone,
                                                   now_time=anchor_time,
                                                   lang=lang)
    data["alert_type"] = alert_type
    if alert_type == AlertType.TODO:
        data["dav_type"] = DAVType.VTODO
    data["lang"] = lang
    return Alert.create(timezone=timezone, **data)


def _strip_voc_phrase(tokens: Optional[Tokens], resource: str, lang: str = None) -> None:
    """
    Remove the vocab phrase (eg. "weekday") that matched ``resource`` from
    every token string in-place, so it doesn't pollute a later
    extract_datetime() call on the same token.

    This mirrors what adapt already does for tagged keywords (they are
    split out of the token stream before time parsing runs); it's only
    needed for the voc_match() fallback path used by intents that don't tag
    entities (eg. padatious template intents).
    :param tokens: mutable Tokens list to strip the phrase from, or None
    :param resource: vocab resource name (without ".voc") to match against
    :param lang: language of the vocab resource
    """
    if not tokens:
        return
    if not resource.endswith(".voc"):
        resource = f"{resource}.voc"
    words = sorted(get_words_list(resource, lang), key=len, reverse=True)
    for i, token in enumerate(tokens):
        if not isinstance(token, str):
            continue
        new_token = token
        for word in words:
            new_token = re.sub(r"(?i)\b" + re.escape(word) + r"\b", " ", new_token)
        new_token = re.sub(r"\s+", " ", new_token).strip()
        if new_token != token:
            tokens[i] = new_token


def _voc_match_index(tokens: Tokens, resource: str, lang: str = None) -> Optional[int]:
    """
    Fallback for the adapt ``tokens.index(message.data["<resource>"]) + 1``
    pattern used to locate a clause that follows a tagged keyword (eg.
    "until" or "repeat"), for matches that never populate that adapt data
    (eg. padatious template intents). Finds the longest vocab phrase for
    ``resource`` present in the utterance, splits the token that contains it
    into a "before" token and an "after" token (mirroring how
    ``tokenize_utterance`` already splits on adapt-tagged keywords), and
    returns the index of the "after" token -- the same index a caller would
    get from the adapt branch, pointing at the clause to pop and parse.

    :param tokens: mutable Tokens list to search/split, or None
    :param resource: vocab resource name (without ".voc") to match against
    :param lang: language of the vocab resource
    :returns: index of the clause following the matched phrase, or None
    """
    if not tokens:
        return None
    if not resource.endswith(".voc"):
        resource = f"{resource}.voc"
    words = sorted(get_words_list(resource, lang), key=len, reverse=True)
    for i, token in enumerate(tokens):
        if not isinstance(token, str):
            continue
        for word in words:
            match = re.search(r"(?i)\b" + re.escape(word) + r"\b", token)
            if match:
                before = token[:match.start()].strip()
                after = token[match.end():].strip()
                if not after:
                    return None
                tokens[i] = before
                tokens.insert(i + 1, after)
                return i + 1
    return None


def _read_weekday(word: str, lang: str) -> Optional[Weekdays]:
    """The day of the week that a word names. "Tomorrow" is another weekday when
    it is read eight days later, and "april" is the same date."""
    now = dt.datetime.now(get_default_tz())
    readings = [extract_datetime(word, lang, now + dt.timedelta(days=days)) for days in (0, 8)]
    if None in readings:
        return None
    first, later = (time for time, _ in readings)
    if first.time() != dt.time() or first.date() == later.date() \
            or first.weekday() != later.weekday():
        return None
    return Weekdays(first.weekday())


def _other_words(front: str, lang: str, wall: dt.datetime, *resources: str) -> str:
    """The words in front of a repeat without times, "please" and the words of ``resources``."""
    endings = "|".join(get_words_list("time_ending.voc", lang))
    for mention in extract_timespans(front, lang.split("-")[0].lower(), wall):
        first, last = mention.char_span
        # eu "9:00etan" and "9:00 etan"
        last += len(re.match(rf"\w+| (?:{endings})\b|", front[last:])[0])
        front = front[:first] + " " * (last - first) + front[last:]
    for resource in ("courtesy",) + resources:
        front = _without(front, resource, lang)
    return front if any(char.isalnum() for char in front) else ""


def _read_repeat_days(text: str, lang: str, tokens: Optional[Tokens]) -> List[Weekdays]:
    """The days of a weekly rule, such as "on tuesdays" or fr "tous les mardis".

    Its words leave the tokens, and its clock time stays. No days when:

    - the days are single ones: "on saturday and sunday", pt "à terça"
    - the text has another time or rule: "on friday at 6 pm call the sundays club"
    - the alert would lose a part of the rule: an end, a month or an exception, as in
      "on tuesdays until june" and "on tuesdays except holidays"
    - other words stand between a clock time and the day: "at 6 pm call the sundays club"
    - the day is in a clause: "because we close on sundays at 9 am". A language with no
      ``clause.voc`` has no other words in front of the day at all
    """
    code, now = lang.split("-")[0].lower(), _wall_clock(dt.datetime.now(get_default_tz()))
    found = extract_recurrence(text, code, now)
    if not found or not isinstance(found.recurrence, Recurrence):
        return []
    rule = found.recurrence
    if rule.freq != "WEEKLY" or rule.interval != 1 or rule.is_bounded or rule.bymonth \
            or _dated_mentions(found.remainder, code, now) \
            or voc_match(found.remainder, "exception", lang) \
            or extract_recurrence(found.remainder, code, now):
        return []
    # the first words that are not in the remainder
    words, rest = text.split(), found.remainder.split()
    front = []
    while rest and words[0] == rest[0]:
        front.append(words[0])
        words, rest = words[1:], rest[1:]
    said = " ".join(words[:words.index(rest[0])] if rest and rest[0] in words else words)
    whole = extract_recurrence(said, code, now)
    if not whole or whole.recurrence.byday != rule.byday or voc_match(said, "single_day", lang):
        return []
    if len(rule.byday) > 1:
        # "on mondays" of "on mondays and fridays" is a rule, "on monday" is not
        words, end = said.split(), 1
        while not (start := extract_recurrence(" ".join(words[:end]), code, now)):
            end += 1
        if len(start.recurrence.byday) > 1 and any(_read_weekday(word, lang) is not None
                                                   for word in words[:end]):
            return []
    clock = [said[slice(*mention.char_span)] for mention in _dated_mentions(said, code, now)
             if not _is_whole_days(mention.span)]
    for phrase in get_words_list("noun_follows.voc", lang) if clock else []:
        # one word is no clause: "before bed on tuesdays at 9 pm"
        size = len(phrase.split()) + 1
        if front[-size:-1] == phrase.split():
            front = front[:-size]
    others = _other_words(" ".join(front), lang, now,
                          "create", "wake", "request_words", "alarm", "alert", "reminder", "event")
    if others and (not get_words_list("clause.voc", lang) or voc_match(others, "clause", lang)):
        return []
    if len(rule.byday) > 1:
        # without the last day, "sunday at 9 am" is the clock time of saturday too
        clock = [(_split_day(words, lang, now)[1] or [words])[0] for words in clock]
    for i, token in enumerate(tokens or []):
        tokens[i] = token.replace(said, " ".join(clock)).strip()
    return [Weekdays(day) for _, day in rule.byday]


def _is_daily_alert(text: str, lang: str, wall: dt.datetime) -> bool:
    """Whether the request makes a "daily alarm".

    In front of the phrase may stand one word that creates or wakes, a time, courtesy and
    the words of ``daily_request.voc``. Another word there, or a second one that creates,
    can name another alert: "remind me at 9 to turn off the daily alarm". With no word that
    creates in front, the words behind the phrase count too: "the daily alarm must go off at 9".
    They always count in a language with ``purpose_first.voc``.
    A day and a length from now are the time of one ring.
    """
    phrases = "|".join(re.escape(phrase) for phrase in get_words_list("everyday_alert.voc", lang))
    found = phrases and re.search(rf"(?i)\b(?:{phrases})\b", text)
    if not found:
        return False
    words = [" ".join(re.findall(r"[\w'-]+", _other_words(*part))).lower() for part in (
        (text[:found.start()], lang, wall, "daily_request"),
        (text[found.end():], lang, wall, "daily_request", "daily_time"))]
    creates = get_words_list("daily_create.voc", lang)
    return (words[0] in creates and not get_words_list("purpose_first.voc", lang)
            or " ".join(words).strip() in ["", *creates, *get_words_list("wake.voc", lang)]) \
        and not _names_day(text, lang, wall) \
        and not extract_durations(text, lang.split("-")[0].lower(), anchor=wall)


def parse_repeat_from_message(message: Message,
                              tokens: Optional[list] = None) -> Union[List[Weekdays], dt.timedelta]:
    """
    Parses the repeat schedule from a message, returning repeat weekdays or an interval.
      
    If the message or utterance indicates "everyday", "weekends", or "weekdays", returns the corresponding list of `Weekdays`. If a repeat interval or specific days are provided, parses and returns either a list of `Weekdays` or a `timedelta` representing the repeat interval. Removes handled tokens from the provided token list if applicable.
     
    Args:
        message: The message containing the utterance and intent data.
        tokens: Optional list of tokens to update as repeat information is parsed.
    
    Returns:
        A list of `Weekdays` if repeating on specific days, or a `timedelta` if repeating at a fixed interval.
    """
    repeat_days = list()
    lang = get_message_lang(message)
    # NOTE: voc_match is used in case intent was invoked without using adapt
    # (eg. a padatious template intent, which does not populate __tags__ /
    # message.data["weekdays"]/["weekends"]/["everyday"] the way adapt does).
    # In that case the recurrence phrase (eg. "weekday") is still sitting
    # inside the token(s) that later give the alert time and the name, and
    # needs to be stripped here just like adapt already strips its tagged
    # keywords: chronologia reads pt "fim de semana" as the coming weekend,
    # and the name would keep the words.
    utt = message.data.get("utterance", "")
    if message.data.get("everyday") or voc_match(utt, "everyday", lang=lang):
        repeat_days = [Weekdays(i) for i in range(0, 7)]
        if not message.data.get("everyday"):
            _strip_voc_phrase(tokens, "everyday", lang)
    elif message.data.get("weekends") or voc_match(utt, "weekends", lang=lang):
        repeat_days = [Weekdays(i) for i in (5, 6)]
        if not message.data.get("weekends"):
            _strip_voc_phrase(tokens, "weekends", lang)
    elif message.data.get("weekdays") or voc_match(utt, "weekdays", lang=lang):
        repeat_days = [Weekdays(i) for i in range(0, 5)]
        if not message.data.get("weekdays"):
            _strip_voc_phrase(tokens, "weekdays", lang)
    elif message.data.get("repeat") or voc_match(utt, "repeat", lang=lang):
        tokens = tokens or tokenize_utterance(message)
        if message.data.get("repeat") in tokens:
            repeat_index = tokens.index(message.data["repeat"]) + 1
        else:
            repeat_index = _voc_match_index(tokens, "repeat", lang)
            if repeat_index is None:
                return []
        if repeat_index > len(tokens) - 1:
            return []

        repeat_clause = tokens.pop(repeat_index)
        repeat_days = list()
        remainder = ""
        # Parse repeat days
        if voc_match(repeat_clause, "days", lang):
            for word in repeat_clause.split():  # Iterate over possible weekdays
                if word.isnumeric():
                    # Don't try to parse time intervals
                    remainder += f' {word}'
                    continue
                weekday = _read_weekday(word, lang)
                if weekday is not None:
                    repeat_days.append(weekday)
                    remainder += '\n'
                else:
                    remainder += f' {word}'
            LOG.debug(("Parsed repeat days from message: "
                       f"{[d.name for d in repeat_days]}"))

        # Parse repeat interval
        if not repeat_days:
            extracted_duration = extract_duration(repeat_clause, lang)
            if extracted_duration and not extracted_duration[0]:
                # Replace "the next week" with "1 week", etc.
                extracted_duration = extract_duration(f"1 {extracted_duration[1]}", lang)
            if extracted_duration and extracted_duration[0]:
                duration, remainder = extracted_duration
                if remainder and remainder.strip():
                    tokens.insert(repeat_index, remainder.strip())
                LOG.debug("Parsed repeat frequency from message: {duration}")
                return duration

        if remainder:
            new_tokens = remainder.split('\n')
            for token in new_tokens:
                if token.strip():
                    tokens.insert(repeat_index, token.strip())
                    repeat_index += 1
    # the days of "a daily alarm on mondays" are the mondays
    repeat_days = repeat_days or _read_repeat_days(
        _without(utt.lower(), "everyday_alert", lang), lang, tokens)
    if not repeat_days and _is_daily_alert(
            utt, lang, _wall_clock(dt.datetime.now(get_session_tz(message)))):
        return list(EVERYDAY)
    return repeat_days


def parse_end_condition_from_message(message: Message,
                                     tokens: Optional[list] = None,
                                     timezone: dt.tzinfo = None,
                                     anchor_time: dt.datetime = None) \
        -> Union[dt.datetime, dt.timedelta, None]:
    """
    Parses an end condition (such as "until" or "all day") from a message and optional tokens.
     
    If an "until" clause is present, extracts a datetime or duration for the end condition and updates the tokens accordingly. If an "all day" condition is detected, returns the end of the current day. Returns None if no end condition is found.
     
    Args:
        message: The message containing the utterance and intent data.
        tokens: Optional list of tokens parsed from the message.
        timezone: The timezone to use for datetime calculations.
        anchor_time: The reference datetime for relative parsing.
     
    Returns:
        A datetime or timedelta representing the end condition, or None if not found.
    """
    lang = get_message_lang(message)

    tokens = tokens or tokenize_utterance(message)
    timezone = timezone or get_default_tz()
    anchor_date = anchor_time or dt.datetime.now(timezone)
    utt = message.data.get("utterance", "")
    if message.data.get("until") or voc_match(utt, "until", lang=lang):
        if message.data.get("until"):
            idx = tokens.index(message.data["until"]) + 1
        else:
            idx = _voc_match_index(tokens, "until", lang)
            if idx is None:
                return None
        if idx > len(tokens) - 1:
            return None
        end_clause = tokens.pop(idx)

        extracted_duration = extract_duration(end_clause, lang, anchor_date)
        # extract duration first because of overlaps
        if extracted_duration and not extracted_duration[0]:
            # Replace "the next week" with "1 week", etc.
            extracted_duration = extract_duration(f"1 {extracted_duration[1]}", lang, anchor_date)
        if extracted_duration and extracted_duration[0]:
            end_time, remainder = extracted_duration
        else:
            extracted_dt = extract_datetime(end_clause, lang, anchor_date)
            if extracted_dt is None:
                end_time = extracted_dt
                remainder = end_clause
            else:
                end_time, remainder = extracted_dt
        tokens.insert(idx, remainder)

        LOG.debug(f"Parsed end time from message: {end_time}")
        return end_time
    elif message.data.get("all_day") or voc_match(message.data.get("utterance", ""), "all_day", lang=lang):
        return anchor_date.replace(hour=23, minute=59, second=59)

    return None


def add_elapsed(anchor_time: dt.datetime, duration: dt.timedelta) -> dt.datetime:
    """Add elapsed time to an aware datetime, across any DST change in its zone."""
    return (anchor_time.astimezone(dt.timezone.utc) + duration).astimezone(anchor_time.tzinfo)


def parse_alert_time_from_message(message: Message,
                                  tokens: Tokens = None,
                                  timezone: dt.tzinfo = None,
                                  anchor_time: dt.datetime = None,
                                  new_entry: bool = False,
                                  alert_type: Optional[AlertType] = None) -> \
        Optional[dt.datetime]:
    """
    Parse a requested alert time from the request utterance
    :param message: Message associated with intent match
    :param tokens: optional tokens parsed from message by `tokenize_utterances`
    :param timezone: timezone of request, defaults to mycroft location
    :param anchor_time: The base datetime the utterance is relative to
    :param new_entry: the time is that of a new or a moved alert, see ``_read_timespan``
    :param alert_type: the type of a new alert. Only the thing of a reminder
        or of an event can have a length of its own
    :returns: Parsed datetime for the alert or None if no time is extracted
    """
    lang = get_message_lang(message)

    timezone = timezone or get_default_tz()
    tokens = tokens or tokenize_utterance(message)
    anchor_time = anchor_time or dt.datetime.now(timezone)

    # ensure correct tzinfo (dt.timezone(dt.timedelta))
    # TODO Test if this is only relevat for unittests
    # tz = anchor_time.tzinfo.utcoffset(anchor_time)
    # anchor_time = anchor_time.replace(tzinfo=dt.timezone(tz))

    alert_time = None
    tokens.extracted_last = None
    lengths_first = alert_type not in (AlertType.REMINDER, AlertType.EVENT)
    for token in [] if lengths_first else tokens.unmatched():
        # the end of an alert that repeats is the end of the series
        found = _read_new_time(token, lang, anchor_time, new_entry, alert_type == AlertType.EVENT,
                               has_end=alert_type == AlertType.EVENT and new_entry)
        if found:
            alert_time, tokens.extracted_last, remainder, tokens.extracted_length = found
            if isinstance(alert_time, dt.timedelta):
                tokens.counted_from_now = True
                alert_time = add_elapsed(anchor_time, alert_time)
            tokens[tokens.index(token)] = remainder
            break
    # "every monday to run for an hour" names no clock time, and its length is none
    for token in tokens.unmatched() if lengths_first or not alert_time and new_entry else []:
        LOG.debug(f"Trying to parse time from token: {token}")
        extracted = extract_duration(token, lang, anchor_time)
        if extracted and extracted[0]:
            duration, remainder = extracted
            alert_time = add_elapsed(anchor_time, duration)
            tokens.counted_from_now = True
            tokens[tokens.index(token)] = remainder
            break
        extracted = _read_timespan(token, lang, anchor_time, new_entry)
        if extracted:
            alert_time, tokens.extracted_last, remainder = extracted
            tokens[tokens.index(token)] = remainder
            break
    LOG.debug(f"Parsed alert time from message: {alert_time}")
    # mark the tokens as time stripped
    tokens.extracted_time = alert_time
    tokens.time_stripped = True
    return alert_time


def parse_timedelta_from_message(message: Message,
                                 tokens: Tokens = None,
                                 timezone: dt.tzinfo = None,
                                 anchor_time: dt.datetime = None) -> \
        Optional[dt.timedelta]:
    """
    Parse the timedelta relative to the anchortime from the request utterance
    :param message: Message associated with intent match
    :param tokens: optional tokens parsed from message by `tokenize_utterances`
    :param timezone: timezone of request, defaults to mycroft location
    :param anchor_time: The base datetime the utterance is relative to
    :returns: Parsed datetime for the alert or None if no time is extracted
    """
    timezone = timezone or get_default_tz()
    anchor_time = anchor_time or dt.datetime.now(timezone)

    alert_time = parse_alert_time_from_message(message, tokens,
                                               timezone, anchor_time)

    if not alert_time:
        return None
    return alert_time.astimezone(dt.timezone.utc) - anchor_time.astimezone(dt.timezone.utc)


# TODO: Toss - should be handled via OCP
def parse_audio_file_from_message(message: Message,
                                  tokens: Optional[list] = None) -> Optional[str]:
    """
    Parses the requested audio file name from the message, returning its file path if found.
  
    If the message indicates a playable alert, attempts to locate a resource file matching the alert name with supported audio extensions. Returns the file path if found, otherwise None.
    """
    tokens = tokens or tokenize_utterance(message)
    file = None
    if message.data.get("playable") or voc_match(message.data.get("utterance", ""), "playable"):
        name = parse_alert_name_from_message(message, tokens)
        file = find_resource_file(name, ("wav", "mp3", "ogg",))
    return file


def parse_alert_priority_from_message(message: Message,
                                      tokens: Optional[list] = None) -> AlertPriority:
    """
    Extracts the alert priority from a message or tokens.
  
    If a priority is specified in the message data or detected in the utterance, attempts to extract a numeric priority value from unmatched tokens. Returns the extracted priority if valid (1–10), otherwise returns the default average priority.
    """
    tokens = tokens or tokenize_utterance(message)
    lang = get_message_lang(message)

    priority = AlertPriority.AVERAGE.value
    if message.data.get("priority") or voc_match(message.data.get("utterance", ""), "priority", lang=lang):
        num = extract_count(" ".join(tokens.unmatched()), lang)
        priority = num if num and num in range(1, 11) else priority
    return priority


def parse_alert_name_from_message(message: Message,
                                  tokens: Tokens = None,
                                  noise_words: List[str] = None) -> str:
    """
    Try to parse an alert name from unparsed tokens
    :param message: Message associated with the request
    :param tokens: optional tokens parsed from message by `tokenize_utterances`
    :returns: Best guess at a name extracted from tokens
    """
    lang = get_message_lang(message)

    # A padatious intent fills its own slot and populates no `__tags__`, so
    # `tokens.unmatched()` is the whole utterance: "delete my shopping list"
    # parses as the name "delete shopping list", and the skill then speaks
    # "There is no entry delete shopping list stored." The slot the intent
    # file declares is the name the user said, so it wins when it is there.
    # Adapt keeps working: it populates `__tags__` and neither slot.
    #
    # Both slots that carry a name the user said are read. `{list_name}` is
    # declared by the list intents; `{name}` by cancel_alert, timer_status and
    # reschedule_alert, which held the identical defect. No intent file
    # declares both, so the order settles a tie that cannot occur.
    #
    # `{event}`, `{reminder}` and `{items}` are deliberately not read here.
    # `{items}` holds the items to add, not a name. `{event}` and `{reminder}`
    # name a thing being created rather than one to match, and the suite
    # asserts token-parsed names for them, such as "start making dinner", so
    # reading those slots would change behaviour this change does not measure.
    for slot_key in ("list_name", "name"):
        slot_name = message.data.get(slot_key)
        if slot_name and isinstance(slot_name, str) and slot_name.strip():
            return slot_name.strip().lower()

    tokens = tokens or tokenize_utterance(message)
    tokens.strip_time()

    noise_words = noise_words or get_words_list("noise_words.voc", lang)
    normalizer = UtteranceNormalizerPlugin.get_normalizer(lang=lang)
    candidate_names = list()
    # First try to parse a name from the remainder tokens
    for chunk in tokens.unmatched():
        chunk = normalizer.normalize(chunk).lower()
        # A word with no letter or digit in it is punctuation left over by the
        # normaliser, not a name. The tokenizer keeps the trailing period of
        # "wake me up every monday and thursday at 9 AM." as its own " ."
        # token, and after `strip_time()` that period is the whole remainder,
        # so without this the alert is named ".".
        cleaned_chunk = " ".join([word.lower() for word in chunk.split()
                                  if word not in noise_words
                                  and any(c.isalnum() for c in word)])
        if cleaned_chunk:
            candidate_names.append(cleaned_chunk)
    # default name
    if not candidate_names:
        return ""

    LOG.info(f"Parsed possible names: {candidate_names}")
    return candidate_names[0]


def parse_alert_name_and_time_from_message(
        message: Message,
        tokens: list = None,
        timezone: dt.tzinfo = None,
        anchor_time: dt.datetime = None
) -> Tuple[Optional[str], Optional[dt.datetime]]:
    """
    Parse an alert name and time from a request
    :param message: Message associated with request
    :param tokens: optional tokens parsed from message by `tokenize_utterances`
    :param timezone: timezone of request, defaults to mycroft location
    :returns tuple containing alert name and alert time
    """
    tokens = tokens or tokenize_utterance(message)
    timezone = timezone or get_default_tz()
    return (
        parse_alert_time_from_message(message, tokens, timezone, anchor_time),
        parse_alert_name_from_message(message, tokens),
    )


def parse_alert_context_from_message(message: Message) -> dict:
    """
    Parse the request message context and ensure required parameters exist
    :param message: Message associated with the request
    :returns: dict context to include in Alert object
    """
    # TODO: what could the rest of message context be good for? {**message.context, **required_context}
    required_context = {
        "source": message.context.get("source") or ["skills"],
        "destination": message.context.get("destination") or "audio",
        # "session": message.context.get("session") or dict(),
        "user": message.context.get("user") or LOCAL_USER,
        "lang": get_message_lang(message),
        "ident": message.context.get("ident") or str(uuid4()),
        "origin_ident": message.context.get('ident'),
        "created": time()
    }
    return required_context


# TODO: no need for timezone in the signature
def extract_dt_or_duration(
        text: str, lang: str,
        anchor_time: dt.datetime = None,
        timezone: dt.tzinfo = None,
        add: bool = True,
        new_entry: bool = False
) -> Union[dt.datetime, dt.timedelta, None]:
    """
    Helper to extract either a duration or datetime
    If a duration is extracted and no anchor date is passed the timedelta will be
    returned else added/substracted to/from the anchor date
    :param text: the string to be parsed
    :param anchorDate: a datetime to which a timedelta is added to
    :param add: whether a duration should be added or substracted
    :param new_entry: the time is that of a new or a moved alert, see ``_read_timespan``
    """
    lang = lang or get_default_lang()
    # timezone = timezone or get_default_tz()
    # if anchor_time:
    #     timezone = anchor_time.tzinfo
    # else:
    #     anchor_time = dt.datetime.now(timezone)

    time_, remainder = extract_duration(text, lang, anchor_time)
    if time_ is None:
        time_, remainder = extract_datetime(text, lang, anchor_time, new_entry) or (None, text)
    if isinstance(time_, (dt.timedelta, relativedelta)):
        if anchor_time is not None:
            return anchor_time + time_ if add else anchor_time - time_, remainder
        else:
            return time_ if add else time_ * -1, remainder

    return time_, remainder


def parse_relative_time_from_message(message: Message,
                                     tokens: Optional[Tokens] = None,
                                     timezone: Optional[dt.tzinfo] = None,
                                     anchor_time: Optional[dt.datetime] = None):
    """
    Parse the new time of a rescheduled alert.

    A duration is returned as a signed delta for the caller to apply to the
    alert: negative when the utterance asks for earlier, by a word of
    earlier.voc or by Adapt's ``earlier`` tag. A time of day is read on the
    day of ``anchor_time``, the alert's own day, so "move the event to 8 pm"
    keeps the event's date. A phrase that resolves to another day, such as
    "tomorrow at 8 pm", a phrase that names today by a word of today.voc,
    such as "tonight at 10", and a time already past on the alert's day are
    read from now.
    :param message: Message associated with the request
    :param tokens: optional tokens parsed from message by `tokenize_utterances`
    :param timezone: timezone of the request
    :param anchor_time: the alert's day; the time of day is ignored
    :returns: datetime, signed timedelta or relativedelta, or None
    """
    lang = get_message_lang(message)
    earlier = "earlier" in message.data or \
        voc_match(message.data.get("utterance", ""), "earlier", lang)

    timezone = timezone or get_default_tz()
    tokens = tokens or tokenize_utterance(message)

    for token in tokens.unmatched():
        time_, remainder = extract_dt_or_duration(token, lang, None,
                                                  timezone, not earlier,
                                                  new_entry=True)
        if not time_:
            continue
        # "tonight at 10" names today: read it from now, not on the alert's day
        if anchor_time is not None and isinstance(time_, dt.datetime) and \
                not voc_match(token, "today", lang):
            day = anchor_time.replace(hour=0, minute=0, second=0,
                                      microsecond=0)
            on_day, on_day_remainder = extract_datetime(
                token, lang, day, new_entry=True) or (None, remainder)
            if on_day and on_day.date() == day.date() and \
                    on_day > dt.datetime.now(on_day.tzinfo):
                time_, remainder = on_day, on_day_remainder
        tokens[tokens.index(token)] = remainder
        return time_
    return None


def split_move_request(message: Message, alerts: List[Alert]
                       ) -> Tuple[Optional[List[Alert]], str, bool]:
    """
    Split "change my 7 am alarm to 8 am" into the alerts at 7 am and "_ alarm to 8 am".

    The ``time`` slot holds the new time. Each alert explains some of the other words: those
    in its name, and the times at which it rings. The alert that explains more than each
    other one is meant. A timer has no clock time: "change my timer from 10 to 20 minutes".
    :returns: the alert, or the alerts to choose from: all when the request tells none. None
        when it names no time but the new one. The words that hold the new time. And whether the one alert can be
        another than the user means: "my sales meeting at 3 pm" is not "team meeting"
    """
    lang = get_message_lang(message)
    code = lang.split("-")[0].lower()
    request = message.data.get("utterance", "").lower()
    target = (message.data.get("time") or "").lower()

    def spans(slot: str, line: str) -> List[Tuple[int, int]]:
        """padatious writes the slot "10:30" as "10 : 30"."""
        pattern = r"\s*".join(map(re.escape, slot.split()))
        return [found.span() for found in re.finditer(pattern, line) if pattern]

    stored = [alert for alert in alerts if alert.expiration]
    alerts = [alert for alert in stored if alert.alert_type != AlertType.TIMER]
    if not spans(target, request) or not alerts:
        return None, request, False
    first, last = spans(target, request)[-1]
    text = request[:first] + " " * (last - first) + request[last:]
    fillers = {word for resource in _MOVE_FILLERS for phrase in get_words_list(resource, lang)
               for word in re.findall(r"\w+", phrase.lower())}
    words = {found.start(): found[0] for found in re.finditer(r"\w+", text)
             if found[0] not in fillers}

    def starts(time: Union[TimeMention, NumberMention]) -> Set[int]:
        return {start for start in words if time.char_span[0] <= start < time.char_span[1]}

    slots = [(message.data.get(key) or "").lower() for key in ("old", "name", "schedkind")]
    wall = _wall_clock(dt.datetime.now(get_default_tz()))
    mentions, later = (_dated_mentions(text, code, anchor) for anchor in _anchors(wall))
    tagged = tag_numbers(text, code)
    numbers = [number for number in tagged
               if number.value.isdigit() and 0 < int(number.value) <= 24
               # "the 12th" is a date. "My second event" and "the dentist one" have no time
               and (text[number.char_span[0]].isdigit()
                    or number.kind is Kind.CARDINAL and number.value != "1")
               # "7 am" is no "7"
               and not any(time.char_span[0] <= number.char_span[0]
                           and number.char_span[1] < time.char_span[1] for time in mentions)]
    # "the other one", which is 1 pm for _resolve_requested_alert
    says_one = any(number.value == "1" and number.kind is Kind.CARDINAL
                   and Reason.ARTICLE not in number.reasons for number in tagged)
    # the slots leave out the "change" of the request, which can be in a name: "change filter"
    spoken = set(re.findall(r"\w+", " ".join(slots)))
    names = [spoken.intersection(re.findall(r"\w+", alert.alert_name.lower()))
             if has_chosen_name(alert, lang) else set() for alert in alerts]
    explained = [{start for start, word in words.items() if word in name} for name in names]
    named = set().union(*explained)
    for alert, known in zip(alerts, explained):
        known.update(*(starts(time) for time in mentions
                       if _is_at_mention(alert, time, later, text, lang, wall)),
                     *(starts(time) for time in numbers
                       if _is_at_number(alert, time, text) or _is_on_date(alert, time, wall)))
    times = mentions + numbers
    timed = set().union(*map(starts, times))

    # the slot of the new time can hold words of another one
    whole_slots = [slot for slot in slots if slot and target not in slot]
    around = [time.char_span for time in times] \
        + [(start, start + len(words[start])) for start in named] \
        + [span for slot in whole_slots for span in spans(slot, text)]
    start = max((end for _, end in around if end <= first), default=0)
    stop = min((begin for begin, _ in around if begin >= last), default=None)
    # da "til klokken 8" alone is "until 8"
    new_time = ("_ " if start else "") + request[start:stop]
    if not times and not says_one:
        return None, new_time, False

    # a slot that goes too far holds words of the template: "at 7 am move it to 8 am"
    template = re.findall(r"\w+", re.sub(r"\{.*?\}", "", " ".join(
        get_words_list("reschedule_alert.intent", lang))))
    said = " ".join(whole_slots)
    unknown = any(re.search(rf"\b{word}\b(?!['’])", said) for start, word in words.items()
                  if start not in timed | named and word not in template)
    # "room 12" and "at 12 main street" can be no hour
    unsure = [starts(number) for number in numbers] if unknown else []
    sure = set().union(*(starts(time) for time in times if starts(time) not in unsure))
    if len(stored) == 1 and not sure | explained[0]:
        return None, new_time, False
    best = [(alert, known) for alert, known in zip(alerts, explained)
            if known and not any(known < other for other in explained)]
    found = [alert for alert, _ in best] or stored
    whole = _named_in(text, found, lang)
    if not sure <= set().union(*(known for _, known in best)):
        found = []
    elif len(whole) == 1 and all(known == best[0][1] for _, known in best):
        found = whole
    return found, new_time, unknown and not whole


# the words of a request to move an alert that tell nothing about the alert
_MOVE_FILLERS = ("noise_words.voc", "answer_time_words.voc", "next.voc", "alarm.voc",
                 "reminder.voc", "event.voc", "schedkind.entity")


def _is_on_date(alert: Alert, number: NumberMention, wall: dt.datetime) -> bool:
    """Whether "the 12" is the date of ``alert``. Today and tomorrow are not called so."""
    due = _wall_clock(alert.expiration)
    return due.day == int(number.value) and due.date() > wall.date() + dt.timedelta(days=1)


def _is_at_mention(alert: Alert, mention: TimeMention, later: List[TimeMention], text: str,
                   lang: str, wall: dt.datetime) -> bool:
    """Whether ``alert`` stands at a time that a text names.

    :param later: the times of ``text`` read 12 hours later. They give the other half
        of the day of "half past six"
    """
    start, end = mention.span.start_datetime, mention.span.end_datetime
    if _is_whole_days(mention.span):
        return _rings_within(alert, start, end)
    said = text[slice(*mention.char_span)]
    rests = _split_day(said, lang, wall)[1]
    midnight = start.replace(hour=0, minute=0, second=0, microsecond=0)
    if rests and not _rings_within(alert, midnight, midnight + dt.timedelta(days=1)):
        return False
    if end - start > _INSTANT:
        return _fits_part_of_day(_wall_clock(alert.expiration), mention.span)
    times = [start, *(other.span.start_datetime for other in later
                      if other.char_span == mention.char_span)]
    # "friday at 3" is 3 am for chronologia
    return bool(_at_clock([alert], times)) or any(
        _at_time_of_day(rest, [alert], lang, wall, either_half=True) for rest in rests)


def _rings_within(alert: Alert, start: dt.datetime, end: dt.datetime) -> bool:
    """Whether ``alert`` rings on one of the days from ``start`` to ``end``. One that
    repeats after a length of time counts on each day."""
    if alert.repeat_days:
        return any(Weekdays((start + dt.timedelta(days=day)).weekday()) in alert.repeat_days
                   for day in range(min((end - start).days, 7)))
    return alert.has_repeat or start <= _wall_clock(alert.expiration) < end


def parse_timeframe_from_message(message: Message,
                                 tokens: Optional[Tokens] = None,
                                 timezone: Optional[dt.tzinfo] = None):
    """
    Parses a time frame with a start and optional end time from a message.
     
    One clock time has no end: the "and" of es "las seis y media de la tarde"
    joins no second time. Any other "and" splits the message into a start and an
    end. A span of whole days ends with its last second.
     
    Args:
        message: The message containing the utterance to parse.
        tokens: Optional pre-tokenized representation of the utterance.
        timezone: Optional timezone information for interpreting times.
     
    Returns:
        A tuple (begin, end) where both are datetime objects or None if not found.
    """
    end = None
    tokens = tokens or tokenize_utterance(message)
    lang = get_message_lang(message)
    utterance = message.data.get("utterance", "")
    zone = timezone or get_default_tz()
    clock = _read_clock_time(utterance, lang, _wall_clock(dt.datetime.now(zone)))
    if clock:
        return clock[0][0].replace(tzinfo=zone), None

    has_and = message.data.get("and") or voc_match(utterance, "and", lang=lang)

    if has_and and not message.data.get("and"):
        # NOTE: adapt already splits the token stream on a tagged "and",
        # giving parse_alert_time_from_message a clean "before"/"after"
        # token for each clock time. A padatious template intent never
        # populates message.data["and"], so without this split a single
        # extract_datetime() call across the whole "between X and Y" phrase
        # only returns the last time and silently drops the first one.
        _voc_match_index(tokens, "and", lang)

    begin = parse_alert_time_from_message(message, tokens, timezone)
    begin_last = tokens.extracted_last

    if has_and:
        end = parse_alert_time_from_message(message,
                                            tokens,
                                            timezone,
                                            anchor_time=begin)
        # "today and tomorrow" ends with the last second of tomorrow
        end = tokens.extracted_last or end
    # a span of whole days ("tomorrow", "this week", "3rd of october")
    # covers each of its days
    if end is None:
        end = begin_last

    return begin, end


def alerts_at_requested_clock(message: Message, alerts: List[Alert]
                              ) -> Tuple[Optional[List[Alert]], bool]:
    """
    Keep the alerts at the one clock time that a request names.

    When the words around the time hold the name of an alert, only alerts with
    such a name count.
    :returns: the alerts, or None when the request names no single clock time,
        and whether the request leaves the half of the day open ("half past
        six"). The alerts are then those of both halves.
    """
    lang = get_message_lang(message)
    clock = _read_clock_time(message.data.get("utterance", "").lower(), lang,
                             _wall_clock(dt.datetime.now(get_default_tz())))
    if clock is None:
        return None, False
    times, rest = clock
    return _at_clock(_named_in(rest, alerts, lang) or alerts, times), len(times) > 1


def _named_in(text: str, alerts: List[Alert], lang: str) -> List[Alert]:
    """The alerts with a chosen name that stands in ``text``."""
    return [alert for alert in alerts
            if has_chosen_name(alert, lang) and _name_pattern(alert).search(text)]


def _name_pattern(alert: Alert) -> re.Pattern:
    return re.compile(r"(?<!\w)" + re.escape(alert.alert_name.lower()) + r"(?!\w)")


def _without_names(text: str, alerts: List[Alert]) -> str:
    """``text`` with ``_`` for each character of the names of ``alerts``."""
    for alert in alerts:
        text = _name_pattern(alert).sub(lambda name: "_" * len(name[0]), text)
    return text


def has_exception(message: Message, alerts: List[Alert]) -> bool:
    """Whether a request leaves alerts out: "all alarms except the one at 7". A
    word for "except" in the name of an alert is none."""
    lang = get_message_lang(message)
    text = message.data.get("utterance", "").lower().replace("’", "'")
    return voc_match(_without_names(text, _named_in(text, alerts, lang)), "except", lang)


def means_no_alert_at_clock(message: Message, alerts: List[Alert]) -> bool:
    """
    Whether the clock time of a request means none of ``alerts``: "after 7 pm",
    "945 am", or "the reminder at 7 pm" with one at 16:00.

    False selects no alert, it only leaves the request to the other rules. A length
    ("in two hours"), a day, a part of the day and a name are no clock time. A user
    does not know the end of a timer as a clock time, so a timer never counts.
    """
    if any(alert.alert_type == AlertType.TIMER for alert in alerts):
        return False
    lang = get_message_lang(message)
    code = lang.split("-")[0].lower()
    are_alarms = all(alert.alert_type == AlertType.ALARM for alert in alerts)
    utterance = message.data.get("utterance", "").lower()
    named = _named_in(utterance, alerts, lang)
    text = _without_names(utterance, named)
    alerts = named or alerts
    wall = _wall_clock(dt.datetime.now(get_default_tz()))
    now, later = (_dated_mentions(text, code, anchor) for anchor in _anchors(wall))
    if named:
        # "for 2 kids" is no time, and "for 2 ____" looks like one
        said = [mention.char_span for mention in _dated_mentions(utterance, code, wall)]
        now = [mention for mention in now if any(
            first < mention.char_span[1] and mention.char_span[0] < last for first, last in said)]
    half = dt.timedelta(hours=12)
    clocks = []
    for mention in now:
        span = mention.span
        starts = [other.span.start_datetime for other in later
                  if not (other.span.start_datetime - span.start_datetime) % half]
        # noon is a part of the day too, one minute wide
        is_part = span.end_datetime - span.start_datetime > _INSTANT and \
            (span.start_datetime.time(), span.end_datetime.time()) in _day_parts(code)
        if starts and not _is_whole_days(span) and not is_part:
            clocks.append((mention, starts))
    rest = text
    for first, last in (mention.char_span for mention in now):
        rest = rest[:first] + " " * (last - first) + rest[last:]
    unread = _unread_numbers(text, rest, code)
    hours = [mention.char_span for mention, _ in clocks] \
        or [found.span() for found in re.finditer(r"\d+:\d\d", rest)] \
        or [number.char_span for number in unread
            if _stands_as_hour(text, rest, number.char_span, lang, wall)]
    if not hours:
        return False
    if not are_alarms and not clocks and extract_durations(text, code):
        # an event has a length too: nl "een half uur", fr "une demi-heure"
        return False
    if not are_alarms and unread and unread[0].char_span[1] < hours[0][0] \
            and not _without(_without(text[unread[0].char_span[1]:hours[0][0]], "until", lang),
                             "answer_time_words", lang).strip() \
            and any(_is_at_number(alert, unread[0], text) for alert in alerts):
        # an event from one hour to another: de "von 4 bis 6"
        return False
    if _is_time_of_others(text, rest, hours[0], unread, lang):
        return True
    if len(alerts) == 1 and _is_at_hour_and_minutes(alerts[0], text, rest, code):
        return False
    # nl "7 uur 30", sv "sju trettio": the number is the minutes. "The 7 am one" has none
    last = hours[0][1]
    if clocks and any(number.char_span[0] >= last and number.value != "1"
                      and not text[last:number.char_span[0]].strip() for number in unread):
        return True
    if not clocks:
        # an hour, a day or "voor 7": with several alerts the number picks none
        is_meant = len(alerts) == len(unread) == 1 and _is_at_number(alerts[0], unread[0], text) \
            if are_alarms else any(_is_at_number(alert, number, text)
                                   for alert in alerts for number in unread)
        return not is_meant
    (clock, starts), *others = clocks
    start, end = clock.span.start_datetime, clock.span.end_datetime
    if end - start > _INSTANT:
        said = [_wall_clock(alert.expiration) for alert in alerts if alert.expiration]
        # an event "from 4:00 to 6:00" can be in either half of the day
        return not any(start <= time < end for time in said) and (
            are_alarms or not any((time - start) % half < end - start < half for time in said))
    meant = _at_clock(alerts, [start, *starts])
    if not meant:
        return True
    if len(meant) > 1:
        # a plain time of two alarms never comes here. Of two reminders at one clock
        # time the other rules can ask which one is meant
        return are_alarms \
            or len({(alert.expiration.hour, alert.expiration.minute) for alert in meant}) > 1
    # "at 7 am or at 9 am", and "at 1 or 2" in either half of the day
    times = [mention.span.start_datetime for mention, _ in others]
    return bool(_at_clock(alerts, times + [time + half for time in times])) or any(
        _is_at_number(alert, number, text) for alert in alerts if alert not in meant
        for number in unread if not _is_day_number(number, text))


def _is_time_of_others(text: str, rest: str, hour: Tuple[int, int],
                       unread: List[NumberMention], lang: str) -> bool:
    """Whether the clock time at ``hour`` only tells which other alerts a request means.

    A bound stands right in front of it: "before 7". Or a bound stands behind the verb,
    with no time in between: "cancel all alarms after my alarm at 7", "I get up at 7,
    cancel the alarms before that". Or a number does: "my alarm at 7 is fine, cancel
    the other 2". ``rest`` has a space for each character of a time.
    """
    def words(resource: str, within: str) -> List[Tuple[int, int]]:
        return [found.span() for word in get_words_list(f"{resource}.voc", lang)
                for found in re.finditer(r"(?<!\w)" + re.escape(word.lower()) + r"(?!\w)", within)]

    first, last = hour
    # nl "voor 7 uur" is "for 7" too
    plain = words("answer_time_words", rest)
    bounds = [bound for resource in ("until", "before_after")
              for bound in words(resource, rest) if bound not in plain]
    verbs = [end for _, end in words("answer_cancel", text)]

    def has_only_kinds(said: str) -> bool:
        for kind in ("answer_time_words", "alarm", "reminder", "event"):
            said = _without(said, kind, lang)
        return not said.strip()

    return any(end <= first and has_only_kinds(text[end:first])
               or any(verb <= start and not verb <= first < start for verb in verbs)
               for start, end in bounds) \
        or any(last <= verb <= number.char_span[0] for verb in verbs for number in unread)


def _stands_as_hour(text: str, rest: str, extent: Tuple[int, int], lang: str,
                    wall: dt.datetime) -> bool:
    """Whether a number that chronologia does not read stands as an hour.

    It stands at the end of ``rest`` behind a word of a time ("before 7"), or in
    front of a word that makes an hour of a number ("945 am"). ``rest`` has a
    space for each character of a time and a "_" for each one of a name: "for 2 pizzas".
    """
    first, last = extent
    if not any(char.isalnum() or char == "_" for char in _without(rest[last:], "courtesy", lang)) \
            and any(re.search(r"(?<!\w)" + re.escape(word) + r"\s*$", rest[:first])
                    for resource in ("answer_time_words", "before_after", "until")
                    for word in get_words_list(f"{resource}.voc", lang)):
        return True
    return any(mention.char_span[0] == 0
               and mention.span.end_datetime - mention.span.start_datetime <= _INSTANT
               for mention in _dated_mentions("7" + text[last:], lang.split("-")[0].lower(), wall))


def _is_at_hour_and_minutes(alert: Alert, text: str, rest: str, code: str) -> bool:
    """Whether the only two numbers of a request are the hour and the minutes of
    ``alert``: nl "7 uur 30". ``rest`` has a space for each character of a time."""
    numbers = tag_numbers(text, code)
    if len(numbers) != 2 or not alert.expiration:
        return False
    hour, minutes = numbers
    return not rest[hour.char_span[1]:minutes.char_span[0]].strip() \
        and minutes.value == str(alert.expiration.minute) \
        and hour.value in (str(alert.expiration.hour), str(alert.expiration.hour % 12 or 12))


def _is_day_number(number: NumberMention, text: str) -> bool:
    """Whether a number has the form of a day of the month: "5th", de "5."."""
    first, last = number.char_span
    return number.kind is Kind.ORDINAL and text[first].isdigit() \
        or text[last:last + 1] == "."


def _is_at_number(alert: Alert, number: NumberMention, text: str) -> bool:
    """Whether a number alone can mean ``alert``. "The 5th" is a day of the month.
    "5" is a full hour in either half of the day, or a day: de "am 5."."""
    if not alert.expiration or not number.value.isdigit():
        return False
    value = int(number.value)
    first, last = number.char_span
    is_day = number.kind is Kind.ORDINAL and text[first].isdigit()
    if _is_day_number(number, text) and alert.expiration.day == value:
        return True
    hours = {value % 24} if value > 12 else {value % 24, (value + 12) % 24}
    return not is_day and value <= 24 \
        and alert.expiration.minute == 0 and alert.expiration.hour in hours


def _at_clock(alerts: List[Alert], times: List[dt.datetime]) -> List[Alert]:
    """The alerts at the clock of one of ``times``, on any day."""
    clocks = {(time.hour, time.minute) for time in times}
    return [alert for alert in alerts if alert.expiration
            and (alert.expiration.hour, alert.expiration.minute) in clocks]


def alerts_in_answer(answer: str, alerts: List[Alert], lang: str) -> List[Alert]:
    """
    The alerts that the user picks from a numbered list of alerts.

    :param answer: a time, a part of the day, a day, a number of the list or
        "both"
    :returns: the alerts, or none when the answer refuses, names no alert of
        the list or leaves more than one
    """
    answer = answer.lower()
    # the words of the question, some of which chronologia does not read: ru
    # "шесть утра", eu "goizeko seiak"
    said = _without(_without(answer, "answer_cancel", lang), "courtesy", lang).strip()
    echoed = [alert for alert in alerts
              if spoken_clock(alert.expiration, lang, part_of_day=True).lower() == said]
    if echoed:
        return echoed if len(echoed) == 1 else []
    if voc_match(answer, "answer_none", lang):
        return []
    if voc_match(answer, "answer_both", lang) \
            and _is_read_whole(_without(answer, "answer_both", lang), lang):
        # es "las dos" is also two o'clock
        heard = set(answer.split())
        is_clock = any((alert.expiration.hour % 12, alert.expiration.minute) == (2, 0) and heard
                       & set(spoken_clock(alert.expiration, lang, part_of_day=True).lower().split())
                       for alert in alerts)
        return alerts if len(alerts) == 2 and not is_clock else []
    # "one" in "the evening one" is no hour
    for words in (answer, _without(answer, "answer_option", lang)):
        picked = _at_spoken_time(words, alerts, lang)
        if picked:
            return picked if len(picked) == 1 else []
    index = _list_number(answer, lang)
    return alerts[index - 1:index] if index else []


def _is_read_whole(rest: str, lang: str, *resources: str) -> bool:
    """Whether the words around what an answer names say nothing more: "the one
    at", "cancel ... please", but not "what's the weather"."""
    for resource in ("answer_cancel", "answer_option", "courtesy") + resources:
        rest = _without(rest, resource, lang)
    return not any(char.isalnum() for char in rest)


def _at_spoken_time(text: str, alerts: List[Alert], lang: str) -> List[Alert]:
    """The alerts at the time, the part of the day and the day of an answer that
    names nothing else."""
    wall = _wall_clock(dt.datetime.now(get_default_tz()))
    day, rests = _split_day(text, lang, wall)
    if not day:
        return _at_time_of_day(text, alerts, lang, wall)
    for rest in rests:
        picked = _on_day(text, day, rest, alerts, lang, wall)
        if picked:
            return picked
    return []


def _on_day(text: str, day: Tuple[dt.datetime, dt.datetime], rest: str, alerts: List[Alert],
            lang: str, wall: dt.datetime) -> List[Alert]:
    """The alerts of ``day`` at the time or in the part of the day of ``rest``,
    the words of the answer ``text`` without the day."""
    part = _part_of_day(rest, lang.split("-")[0].lower(), wall)
    start, end = day
    if part and (part.span.start_datetime.hour >= 18 or part.span.start_datetime.hour == 0):
        # "friday night" ends on saturday
        end += _NIGHT
        if start > wall and part.span.start_datetime.hour >= 18:
            start += _NIGHT
    alerts = [alert for alert in alerts if start <= _wall_clock(alert.expiration) < end]
    if _is_read_whole(rest, lang, "answer_time_words"):
        return alerts
    # de "früh" is a part of the day only behind "morgen"
    return _at_time_of_day(rest, alerts, lang, wall, either_half=True) \
        or _at_time_of_day(text, alerts, lang, wall)


def _at_time_of_day(text: str, alerts: List[Alert], lang: str, wall: dt.datetime,
                    either_half: bool = False) -> List[Alert]:
    """The alerts at the clock time or in the part of the day of a text, on any day.

    :param either_half: "half past six" is an alert at 6:30 and one at 18:30
    """
    clock = _read_clock_time(text, lang, wall)
    if clock:
        times, rest = clock
        return _at_clock(alerts, times) if (either_half or len(times) == 1) \
            and _is_read_whole(rest, lang, "answer_time_words") else []
    code = lang.split("-")[0].lower()
    part = _part_of_day(text, code, wall)
    if not part or len(extract_timespans(text, code, wall)) > 1:
        return []
    first, last = part.char_span
    if not _is_read_whole(text[:first] + " " + text[last:], lang, "answer_time_words"):
        return []
    return [alert for alert in alerts if _fits_part_of_day(alert.expiration, part.span)]


def _split_day(text: str, lang: str, wall: dt.datetime
               ) -> Tuple[Optional[Tuple[dt.datetime, dt.datetime]], List[str]]:
    """The start and the end of the days that a text names, and the words around
    them: "the one on" and "at 7". (None, []) when it names no day.

    The words of the day can start at more than one word. The rest of the longest
    comes first: "next friday" before "friday", "dem wochenende" before "wochenende".

    A word that is a day and a part of it stays in the text: "tonight", nl
    "vrijdagavond".
    """
    if not _names_day(text, lang, wall):
        return None, []
    code = lang.split("-")[0].lower()
    mentions = _dated_mentions(text, code, wall)
    dated = [mention.span for mention in mentions]
    words = [word.span() for word in re.finditer(r"\w+", text) if any(
        mention.char_span[0] <= word.start() < mention.char_span[1] for mention in mentions)]
    day, day_end, rests = None, None, []
    for size in range(len(words), 0, -1):
        for (first, _), (_, last) in zip(words, words[size - 1:]):
            found = _dated_mentions(text[first:last], code, wall)
            if len(found) != 1 or found[0].char_span != (0, last - first) \
                    or not _is_whole_days(found[0].span) \
                    or day and (found[0].span, last) != (day, day_end):
                continue
            around = text[:first] + " " + text[last:]
            if not _names_day(around, lang, wall):
                day, day_end = found[0].span, last
                rests.append(around)
    if day:
        start, end = day.start_datetime, day.end_datetime
    else:
        days = {wall.date() if _is_night_of_today(span, text, lang)
                else span.start_datetime.date() for span in dated}
        start = dt.datetime.combine(min(days, default=wall), dt.time())
        # no alert is on two days
        end = start + dt.timedelta(days=len(days) == 1)
    # "friday night at 2" is on saturday
    if any(end <= span.start_datetime < end + _NIGHT and span.end_datetime - span.start_datetime
           <= _INSTANT for span in dated):
        start, end = end, end + _NIGHT
    return (start, end), rests or [text]


def _is_night_of_today(span: DateSpan, text: str, lang: str) -> bool:
    """Whether a night is that of today and starts after midnight: da "i nat"."""
    times = span.start_datetime.time(), span.end_datetime.time()
    return times[0] == dt.time() and times in _day_parts(lang.split("-")[0].lower()) \
        and voc_match(text, "today", lang)


def _names_day(text: str, lang: str, wall: dt.datetime) -> bool:
    """Whether a text names a day, and not only a time or a part of any day.

    "at 7" and "in the evening" read from today are today, and read from
    tomorrow they are one day later. "Friday at 7" does not move by a day,
    and "tomorrow at 7" is not today.
    """
    if voc_match(text, "today", lang):
        return True
    code, day = lang.split("-")[0].lower(), dt.timedelta(days=1)
    today = wall.replace(hour=0, minute=1, second=0, microsecond=0)
    now, later = ([mention.span for mention in _dated_mentions(text, code, anchor)]
                  for anchor in (today, today + day))
    return len(now) != len(later) or any(
        _is_whole_days(span) or next_.start_datetime - span.start_datetime != day
        or span.start_datetime.replace(tzinfo=None) - today >= day
        for span, next_ in zip(now, later))


def _dated_mentions(text: str, code: str, wall: dt.datetime) -> List[TimeMention]:
    """The mentions that the calendar of Python holds: not "44 BC"."""
    return [mention for mention in extract_timespans(text, code, wall)
            if mention.span.start_datetime and mention.span.end_datetime]


def _is_whole_days(span: DateSpan) -> bool:
    start, end = span.start_datetime, span.end_datetime
    return start.time() == end.time() == dt.time() and end > start


def _without(text: str, resource: str, lang: str) -> str:
    """``text`` with no phrase of ``<resource>.voc``."""
    for phrase in sorted(get_words_list(f"{resource}.voc", lang), key=len, reverse=True):
        text = re.sub(r"(?i)(?<!\w)" + re.escape(phrase) + r"(?!\w)", " ", text)
    return text


def _list_number(answer: str, lang: str) -> Optional[int]:
    """The number of an answer that is only a number of a list: "the second one".

    No number for "the last one", "the one" and "wait a second".
    """
    if extract_duration(answer, lang)[0]:
        return None
    numbers = [number for number in tag_numbers(answer, lang.split("-")[0].lower())
               if number.value.isdigit() and Reason.ARTICLE not in number.reasons]
    ordinals = [number for number in numbers if number.kind is Kind.ORDINAL]
    chosen = ordinals or numbers
    if len(chosen) != 1:
        return None
    first, last = chosen[0].char_span
    if not _is_read_whole(answer[:first] + " " + answer[last:], lang,
                          *["answer_time_words"] * bool(ordinals)):
        return None
    return int(chosen[0].value)


def validate_dt_or_delta(response: str, alert: Optional[Alert] = None, request: str = ""
                         ) -> Union[dt.datetime, dt.timedelta, str, None]:
    """
    Validates if the sentence contains a datetime or duration
    :param alert: the new alert that the time is for. A clock time gives its first repeat day
    :param request: the request for ``alert``. When its repeat has two clock times, only
        an answer with one clock time is valid
    """
    message = dig_for_message()  # used inside get_response
    lang = get_message_lang(message) if message else get_default_lang()
    if voc_match(response, "no", lang):
        return "no"
    if alert:
        wall = _wall_clock(alert.created)
        # nl "acht uur" and fr "sept heures" are a length too
        clock = _read_clock_time(response, lang, wall)
        if clock:
            return first_repeat(clock[0][0].replace(tzinfo=alert.created.tzinfo),
                                alert.repeat_days, response, lang)
        if _has_second_clock(request.lower(), lang, wall):
            return None
    new_entry = not (alert and alert.has_repeat)
    found = alert and alert.alert_type in (AlertType.REMINDER, AlertType.EVENT) \
        and _read_new_time(response, lang, alert.created, new_entry,
                           alert.alert_type == AlertType.EVENT)
    time = found[0] if found else extract_dt_or_duration(response, lang=lang,
                                                         new_entry=new_entry)[0]
    if alert and isinstance(time, dt.datetime):
        time = first_repeat(time, alert.repeat_days, response, lang)
    return time


def validate_dt(response: str) -> Union[dt.datetime, str]:
    """
    Validates if the sentence contains a datetime
    """
    message = dig_for_message()  # used inside get_response
    lang = get_message_lang(message) if message else get_default_lang()
    if voc_match(response, "no", lang):
        return "no"
    else:
        dt_ = extract_datetime(response, lang)
        return dt_ if dt_ is None else dt_[0]


def validate_number(response: str) -> int:
    message = dig_for_message()  # used inside get_response
    lang = get_message_lang(message) if message else get_default_lang()
    return extract_count(response, lang) or False


def get_week_range(ref_date: dt.datetime) -> Tuple[dt.datetime, dt.datetime]:
    """
    Get the start and end dates of the week containing the given reference date.

    Args:
        ref_date (datetime): The reference date to use for calculating the week
                             range.

    Returns:
        Tuple[datetime, datetime]: A tuple of datetime objects representing the
                                   start and end dates of the week containing the
                                   given reference date.
    """
    start = ref_date - dt.timedelta(days=ref_date.weekday())
    end = start + dt.timedelta(days=6)
    return start, end


def fuzzy_match(test: str, against: str, confidence: int = None) -> Any:
    """
    Rapidfuzz matcher
    Compares with different mechanisms (ratio/partial ratio/token sort ratio)
    to account for potential STT misbehaviour
    If no confindence cut [0-100] is passed, it returns the aggegated confidence
    else it compares the aggegated confidence to the confidence cut
    :param test: the test string
    :param against: the string to test against
    :param conf: confidence cut (optional)
    """

    ratio = fuzz.ratio(test, against)
    partial_ratio = fuzz.partial_ratio(test, against)
    token_sort_ratio = fuzz.token_sort_ratio(test, against)
    best = max(ratio, partial_ratio, token_sort_ratio)
    # LOG.debug(f"Fuzzy Match value {best}")

    return best > confidence if confidence is not None else best


def fuzzy_match_alerts(test: List[Alert], against: str, confidence: int = None) \
        -> Optional[Alert]:
    """
    Fuzzy matches a list of Alerts and returns the best match (alert names are
    tested)
    If a confidence cut [0-100] is passed only those matched above are considerred
    :param test: the alert list to test
    :param against: the string to test against
    :param conf: confidence cut (optional)
    """
    result = []
    for alert in test:
        fuzzy_conf = fuzzy_match(alert.alert_name, against)
        if confidence and fuzzy_conf > confidence:
            result.append((alert, fuzzy_conf))
    if result:
        return sorted(result, key=lambda x: x[1])[-1][0]
    return None
