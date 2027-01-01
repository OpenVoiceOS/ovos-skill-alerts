# Known limits
<!-- agent-hint
covers: requests that fail or give a wrong result, the skills that collide, and support
source: __init__.py, util/, the open issues of the repository
generated: no
verify: python3 docs/check_examples.py
see: index.md
-->

This page lists requests that fail or give a wrong result, and what to say in their place.

## Alarms with music or other media

An alarm cannot play media ([#537](https://github.com/OpenVoiceOS/ovos-skill-alerts/issues/537)).
The skill says that the media player is not running, or its search finds nothing.
Set a plain alarm.

## Times and names

| You say | What can happen | Say in its place |
| :--- | :--- | :--- |
| "set a daily alarm for 7 am" | the skill takes "daily" as media ([#499](https://github.com/OpenVoiceOS/ovos-skill-alerts/issues/499)) | "set an alarm every day at 7 am" |
| "set an alarm in 30 minutes" | no intent matches ([#155](https://github.com/OpenVoiceOS/ovos-skill-alerts/issues/155)) | "wake me up in 30 minutes" |
| "every morning at 8" | the alarm can be at 20:00 ([#480](https://github.com/OpenVoiceOS/ovos-skill-alerts/issues/480)) | "set an alarm every day at 8 am" |

The name of an alert can be a word of the command, such as "set" ([#499](https://github.com/OpenVoiceOS/ovos-skill-alerts/issues/499)).

## Questions and cancels

- A timer question with no timer name can answer "There are no active timers." while a timer runs.
  See [#499](https://github.com/OpenVoiceOS/ovos-skill-alerts/issues/499).
- "cancel all alarms" does not cancel all of them when you have two or more.
  The same applies to timers and reminders. Name a day, or cancel one at a time.
- When only one list has items, the skill reads or deletes that list, also when you name a different list.
  This includes "delete my groceries list", so check the name in the answer.
- When the skill asks "which one", a number above the count of the choices gives no answer
  ([#481](https://github.com/OpenVoiceOS/ovos-skill-alerts/issues/481)).

## Changes

- When you change the repeat of an alert that has an end, the end stays.
  When the first new ring is after the end, the skill changes nothing and says so.
  Cancel the alert and set it again with the new repeat.
  An event that does not repeat is different: its end is not used for the repeat.
- A request such as "extend my event to last for 2 hours" fails, and the end of the alert stays the same.
  A new spoken request with a length does not help: "at 3 pm for 2 hours" gives a start 2 hours from the request, and no end.
  With CalDAV sync, change the end of the event on the server.
  Without it, cancel the event and create it over the [bus](bus-api.md) with `until`.

## Sound and screen

- After an alert sound, the volume can stay at the level of the alert.
- The timer count on the home screen is one behind ([#420](https://github.com/OpenVoiceOS/ovos-skill-alerts/issues/420)).

## CalDAV

When the skill says "DAV is inactive at the moment.", check two things.
The `services` value in `settings.json` must name an entry of `dav_credentials.json`.
The entry must have a `url` with a scheme and a host, and the server must answer.
Then restart OpenVoiceOS. See [Settings and CalDAV sync](settings.md).

## Skills that collide

The intents of these skills collide with this skill. Remove them first:

- [skill-reminder.mycroftAI](https://github.com/mycroftai/skill-reminder)
- [skill-alarm.mycroftAI](https://github.com/mycroftai/skill-alarm)
- [mycroft-timer.mycroftAI](https://github.com/mycroftai/mycroft-timer)
- [skill-alerts.NeonGeckoCom](https://github.com/NeonGeckoCom/skill-alerts)

## Support

- [Matrix chat](https://matrix.to/#/!XFpdtmgyCoPDxOMPpH:matrix.org?via=matrix.org)
- [GitHub issues](https://github.com/OpenVoiceOS/ovos-skill-alerts/issues)

---
[← Translations](translations.md) · [Home](index.md)
