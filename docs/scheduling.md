# How alerts ring
<!-- agent-hint
covers: the sound or speech of each alert type, snooze and stop, missed alerts, schedules and restarts
source: __init__.py, util/alert_manager.py
generated: no
verify: python3 docs/check_examples.py
see: times.md
-->

This page tells what happens when an alert is due, and what you can say then.

## What you hear

| Alert | With the default settings | It says |
| :--- | :--- | :--- |
| Alarm | plays a sound | `Your {name} alert is up.` when `speak_alarm` is on |
| Timer | speaks | `Your {name} timer is up.` |
| Reminder or event | speaks | `This is your reminder: {name}.` |

The skill repeats a spoken alert after 20 seconds, for `timeout_min` minutes.
For a sound, it plays the file a maximum of 60 times for each minute of `timeout_min`.
It waits one second after each time, so a long file rings longer than `timeout_min`.

A notice before an event says `I want to remind you about {reminder} in {time_until}`.

## Answer a ringing alert

| Say | Result |
| :--- | :--- |
| "stop" | the alert stops |
| "dismiss alarm" | the alert stops |
| "snooze" | the alert rings again after `snooze_mins` |
| "snooze for 5 minutes" | the alert rings again after 5 minutes |
| "snooze until 8 am" | the alert rings again at 8 am |
| "remind me at 10 am" | the alert rings again at 10 am |

The words for each language are in `locale/<lang>/vocab/dismiss.voc` and `snooze.voc`.
The skill takes a sentence that is a dismiss phrase and nothing more, or that holds a snooze word.
Any other sentence goes to the other intents.
When a sentence holds a snooze word but the skill cannot read the rest, it says `Sorry. i couldn't catch that. Please repeat.`

## Missed alerts

An alarm, a reminder or an event that you do not stop goes on the missed list.
A timer and an alarm that plays media stay active until you stop them.
Say "did i miss anything" to hear the missed list.
The skill then removes these entries from the list.

## Schedules and restarts

The skill has no clock of its own.
It asks the OVOS scheduled-events service to call it.

- Each alert with a time is one schedule, with the id of the alert as its name.
  A todo, a list and a timer with no length have no schedule.
- A notice before an event is a second schedule.
- An alert that repeats at a fixed interval is one periodic schedule.
- For named weekdays or an end date, the skill calculates each next time.
  The alert keeps its clock time across a daylight-saving change.
- The skill writes its alerts to `alerts.json` in its file folder.
- At start, it reads the file and schedules the pending alerts again.
- When the skill stops, a ringing alert goes on the missed list.
- A call that arrives more than 60 seconds late does not ring. The alert goes on the missed list.
- At start, an alert whose time passed goes on the missed list.
  This includes a repeating alert, and the skill does not schedule it again.

The skill needs `ovos-bus-client>=2.11.0a1` and `ovos-workshop>=9.6.4a1`.

## On a screen

The skill sends pages for timers, alarms and lists to the GUI.
A GUI adapter plugin shows them.
The skill also sends the alarm count, the timer count and the missed alerts to the home screen.

---
[← Settings and CalDAV sync](settings.md) · [Home](index.md) · [How the skill reads times →](times.md)
