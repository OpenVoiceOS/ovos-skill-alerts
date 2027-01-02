# Voice commands
<!-- agent-hint
covers: every intent with an example sentence, the behaviour of each alert type, and the languages
source: locale/en-US/intent/, __init__.py
generated: no
verify: python3 docs/check_examples.py
see: scheduling.md
-->

This page lists what you can ask the skill to do.
"Alert" is the general word for an alarm, a timer, a reminder, an event and a todo.

## Intents

| Intent | Example | Effect |
| :--- | :--- | :--- |
| `create_alarm` | "set an alarm for 8 am" | sets an alarm |
| `create_timer` | "start a timer for 5 minutes" | starts a timer |
| `create_reminder` | "remind me to call mom at 9 am" | sets a reminder |
| `create_event` | "schedule an appointment for tennis" | creates an event |
| `reschedule_alert` | "move my next alarm to 9 am" | moves an alert to another time |
| `change_priority` | "set the priority to 9 for my alarm" | sets a priority from 1 to 10 |
| `change_repeat` | "change my alarm to repeat every monday" | changes when an alert repeats ([limit](troubleshooting.md)) |
| `change_until` | "extend my event to last for 2 hours" | fails, and the end of the alert stays the same ([limit](troubleshooting.md)) |
| `change_media_properties` | "change my alarm to play music" | changes the sound of an alert ([limit](troubleshooting.md)) |
| `list_alerts` | "what are my upcoming reminders" | reads alerts, also for a time frame |
| `timer_status` | "what is the timer status" | says the time left on timers ([limit](troubleshooting.md)) |
| `missed_alerts` | "did i miss anything" | reads the missed alerts and clears them |
| `cancel_alert` | "cancel my next alarm" | removes alerts |
| `create_list` | "create a shopping list" | creates a todo list, then asks for its items |
| `add_list_subitems` | "add items to my shopping list" | asks for items and adds them |
| `query_list_names` | "what lists do i have" | says the names of the lists that have items |
| `query_list_entries` | "what is on my shopping list" | reads a list, or the todos |
| `delete_list_entries` | "delete all items from my shopping list" | removes items from a list |
| `delete_list` | "delete my shopping list" | removes a list and its items |
| `calendar_list` | "which calendars are available" | says the CalDAV calendars |
| `dav_sync` | "sync my calendar" | syncs with the CalDAV server |

## Alarms

An alarm rings at a time of day.
It can repeat every day, on weekdays, on weekends, on named days or after a fixed interval.
When you give no time, the skill asks for one.

- "set an alarm every weekday at 7 am"
- "set an alarm on tuesdays and thursdays at 9 am"
- "wake me up in 20 minutes"

## Timers

A timer counts down a length of time.
A timer with no length counts up: say "start a timer", then "stop".
The skill then says the elapsed time.

## Reminders and events

When a reminder has no time, the skill asks "should i remind you at a specific time?".
With no time in the answer, the skill stores the text as a todo.

The time can fall inside an alert of the same type that has an end time.
The skill then asks before it saves.
For an event, the skill also asks if you want a notice before it.

## Todo lists

The skill asks for the items one at a time.
It stops when you say nothing.
It does not take an item from the first sentence: "add milk to my shopping list" also makes the skill ask.

- "show me the items on my shopping list"
- "what is on my todo list"

With CalDAV sync, a removed item becomes a completed task on the server.

## Questions about alerts

- "do i have any appointments on friday"
- "what are my upcoming alarms"

The skill reads at most 10 alerts from a full list.

## Changes and cancels

To move an alert, say the new time behind "to": "change my alarm to 8 am".
When you have more than one, name the alert by its time or its day: "change my 7 am alarm to 8 am", "move my 3 pm event to 4 pm", "move my friday event to 5 pm".
The skill moves nothing when no alert stands at that time. When two alerts stand there, it reads them and asks which one.
When your words do not fit the name of the only event or reminder at that time, it reads that one and moves it after "yes".

When an alert repeats, a move asks "This is a repeating {type}. Do you want to reschedule them all?".
Say "no" to move only the next one.

To cancel one alarm, say its time: "cancel the alarm at half past six in the evening". With the half of the day, the skill cancels only an alarm at that time, and nothing when none stands there. "Half past six" alone selects the alarm at that time in the morning or in the evening. When there is more than one, the skill reads the times and asks which one. Answer with a time ("half past six in the evening"), a part of the day ("the evening one"), a number of the list ("the second one") or "both". "Cancel" before the answer is fine: "cancel the evening one". Any other answer cancels nothing, and so does an answer with one more word: "keep the evening one", "what's the weather tomorrow". The name of an alarm is not an answer. When a word can be both an hour and "both", as "las dos" for alarms at two o'clock, name the part of the day.
Say only the time, with no second clause or number: a word such as "before", "after", "until" or "and", or one more number, can hide the alarm that you mean.
The skill then cancels nothing, or only an alarm at the time that you said: "go and cancel my alarm at 7" cancels nothing when several alarms are stored, and "cancel the alarms after 7 pm" cancels nothing.
Name one clock time in each request. "Cancel the alarm at 7 or at 9" cancels nothing when an alarm stands at each time, and so does "cancel the 7 am alarm, I'll get up at 7:30". "Cancel the alarms at 7 am and 9 am" is read as a period, and can cancel an alarm between the two times.
Cancel and set in two requests. "Cancel the alarm and set one for 8 am" cancels nothing and sets nothing, when no alarm is at 8 am. When only one alarm is stored, "change my alarm to 8 am" moves it.
Do not use a range of hours, "between 7 and 8", or "before 7 tomorrow": the skill does not read these limits, and can cancel an alarm outside them.
The same rules apply to a reminder and to the start of an event: "cancel the reminder at 7 pm" cancels nothing when the only reminder is at 4 pm. "Remove the reminder, it's already 10 o'clock" cancels nothing too. Say only "remove the reminder". A clock time does not select a timer: "cancel the timer at 7 pm" cancels the only timer, whatever its end.
The skill cannot leave an alert out: "cancel all alarms except the one at 7 am" cancels nothing.
Do not use "leave" or "keep" for this: "cancel all my alarms, leave the 7 am one" cancels the alarm at 7 am.
To cancel the alerts of a period, name the day: "cancel the alarms on saturday".
Read [Known limits](troubleshooting.md) before you use "cancel all".

## Languages

The intent files of each language are in `locale/<lang>/intent/`.
This table gives the sentence for "what lists do i have" from the files of each language.
Languages with a language leader come first.

| Language | Say |
| :--- | :--- |
| pt-PT | "que listas tenho" |
| pt-BR | "quais listas eu tenho" |
| es-CO | "qué listas tengo" |
| fr-FR | "quelles listes ai-je" |
| it-IT | "quali liste ho" |
| de-DE | "welche Listen habe ich" |
| nl-NL | "welke lijsten heb ik" |
| da-DK | "hvilke lister har jeg" |
| kab | "anwi tibdiwin i sɛiɣ" |
| hi-IN | not supported |
| bn-IN | not supported |
| mwr | not supported |

To list every language folder, run `ls locale`.

---
[Home](index.md) · [Settings and CalDAV sync →](settings.md)
