# How the skill reads times
<!-- agent-hint
covers: which time a phrase gives, with examples that a test asserts
source: util/parse_utils.py, test/test_chronologia_direct.py
generated: no
verify: python3 docs/check_examples.py
see: bus-api.md
-->

This page tells which time the skill takes from what you say.
The skill reads times and lengths with chronologia, and counts with numtag.

## Examples

The test file `test/test_chronologia_direct.py` asserts these results.
The clock of the test is Tuesday 27 June 2017 at 13:04 UTC, unless the row says a different time.

| Language | Utterance | Result |
| :--- | :--- | :--- |
| pt-PT | "põe um temporizador de meia hora" | 27 June, 13:34 |
| de-DE | "plane eine Erinnerung, dass ich morgen um zehn den Arzt anrufe" | 28 June, 10:00 |
| pt-BR | "me lembre de tomar o remédio às oito da noite" | 27 June, 20:00 |
| pt-PT | "lembra-me amanhã de manhã de ligar à mãe" | 28 June, 09:00 |
| en-US | "remind me this afternoon to call mom" (at 16:30) | 27 June, 16:30 |
| it-IT | "segna un appuntamento dal dentista martedì alle 9" | 4 July, 09:00 |

## Rules

1. When you create a timer or an alarm, a length of time counts from the time of the request.
   A reminder or an event can have a thing with a length of its own.
   This is so when a word such as "for" stands directly in front of the length: "remind me at 6 pm to run for an hour" is due at 18:00.
   Words such as "about", "exactly" or "at least" can stand between them.
   Every other length counts from the time of the request: "remind me about the 5 pm call in 20 minutes" is due in 20 minutes.
   This includes "for 20 minutes from now".
   It also includes each request with the noun "reminder": "set a reminder about the 5 pm call for 20 minutes" is due in 20 minutes.
   So "set a reminder at 6 pm to run for an hour" is due in an hour, and "remind me at 6 pm to run for an hour" is due at 18:00 ([#646](https://github.com/OpenVoiceOS/ovos-skill-alerts/issues/646)).
   It also includes a length with no such word, as in "remind me at 6 pm to take the 8 hour pill" ([#646](https://github.com/OpenVoiceOS/ovos-skill-alerts/issues/646)).
   A length that is one time with a clock time, as in "in 3 days at 9 am" and "an hour before 5 pm", is read as that time.
   An event that does not repeat ends after its length: "tomorrow at 3 pm for 2 hours" is from 15:00 to 17:00.
   A length of 24 hours or more stays in the name and gives no end ([#643](https://github.com/OpenVoiceOS/ovos-skill-alerts/issues/643)).
   In other alerts, the length stays in the name.
   When you move an alert by a length of time, such as "two hours earlier", it counts from the time of the alert.
2. A part of the day with no clock time, such as "tomorrow morning", gives the middle of that part.
   For a night that goes past midnight, only the part before midnight counts.
   In English, "tonight" gives 22:30.
   When you are in that part and its middle has passed, it gives the current time.
3. A span of whole days, such as "tomorrow", covers each of its days in a question or a cancel.
4. When you move an alert to a time of day, the alert keeps its date.
   The skill counts from today when you name another day or "tonight".
   It also counts from today when the time on that date has passed.
   An event keeps its length: its end moves with its start.
5. A range of clock times that has started gives the next day when you create or move an alert.
   At 13:04, "from 9 in the morning to 3 in the afternoon" starts tomorrow at 09:00.
   When you name the day or start with a part of it, as in "today from 9 to 3" and "this afternoon from 1 to 5", the alert does not move to the next day.
   For a new alarm, reminder or event, the skill then asks for a time.
   In a question, a range that has started is that of today.
6. An alert that repeats on weekdays rings first on the first of these days.
   "Every tuesday at 9 am", said on a Tuesday at 13:04, rings first on the next Tuesday.
   When you name the first day, as in "tomorrow at 7 am and every weekday", the alert rings on that day too.
   It also rings after the length of time in "in 2 hours and every monday".
   The same applies to your answer when the skill asks for the time.
7. When you change the repeat of an alert to other days, the alert keeps its clock time and rings on the first of these days.
   An alert that has not started, such as one from 1 June, rings on the first of these days from 1 June.
   When you change the repeat to a length of time, such as "every 2 hours", the alert starts at its next ring.
   A daily alarm at 07:00 then rings at 07:00, 09:00 and 11:00.

When you create an alert, the skill reads the time in that sentence in the time zone of the session.
Without one, it uses the time zone in `mycroft.conf`.
Questions, cancels, changes and answers to a question of the skill use the time zone in `mycroft.conf`.
A move to another day also uses it.
A move to a time on the date of the alert, and "snooze until", use the time zone of the alert.

## Spoken results

`chronologia` writes the times and lengths that the skill says and shows.
The `time_format` value in `mycroft.conf` selects the 12-hour or the 24-hour clock.
The skill says a time in words that it can read back.
For that reason some languages say some minutes on the 24-hour clock, also when `time_format` is `half`: Polish says "osiemnasta trzydzieści" for 6:30 PM.
The `date_format` value selects the order of the day and the month in the name of an all-day alert.
A language that does not write that order with the name of a month uses its own order.

---
[← How alerts ring](scheduling.md) · [Home](index.md) · [Bus messages →](bus-api.md)
