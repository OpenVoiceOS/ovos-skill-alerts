# Settings and CalDAV sync
<!-- agent-hint
covers: every setting with its default, and the connection to a CalDAV server
source: util/config.py:DEFAULT_SETTINGS, util/dav_utils.py, util/alert_manager.py
generated: no
verify: python3 docs/check_examples.py
see: scheduling.md
-->

This page lists the settings of the skill and tells how to connect a CalDAV server.

## Example

```json
{
  "snooze_mins": 10,
  "services": "nextcloud",
  "frequency": 15
}
```

The skill reads `settings.json`.
By default the file is `~/.config/mycroft/skills/ovos-skill-alerts.openvoiceos/settings.json`.
It does not read these keys from `mycroft.conf` ([#66](https://github.com/OpenVoiceOS/ovos-skill-alerts/issues/66)).

## Settings

| Key | Default | Effect |
| :--- | :--- | :--- |
| `speak_alarm` | `false` | speak an alarm in place of the sound |
| `speak_timer` | `true` | speak a timer in place of the sound |
| `sound_alarm` | `"constant_beep.mp3"` | sound of an alarm: a full path, or the name of a file in `locale/<lang>/` of the skill |
| `sound_timer` | `"beep4.mp3"` | sound of a timer: a full path, or the name of a file in `locale/<lang>/` of the skill |
| `snooze_mins` | `15` | snooze length in whole minutes, when you give no length |
| `timeout_min` | `1` | how long an alert rings, see [How alerts ring](scheduling.md) |
| `play_volume` | `90` | volume of the alert sound, in percent |
| `escalate_volume` | `true` | alarms only: start at 10 percent and raise the volume in steps |
| `priority_cutoff` | `8` | no code reads this key |
| `services` | `""` | names of the CalDAV services, separated by commas with no spaces |
| `frequency` | `15` | minutes between two syncs |
| `sync_ask` | `false` | ask before the skill syncs an alert that you create |

The package does not hold `constant_beep.mp3` or `beep4.mp3`.
With the default values, the skill plays `res/snd/default-alarm.wav` and `res/snd/default-timer.wav`.
The same files play when the file of a setting is not found.

With `escalate_volume` on, an alarm rings at 10 percent or more, also when `play_volume` is lower.
When `timeout_min` is too short for the steps, the alarm rings at `play_volume` from the start.
With `escalate_volume` off, a `play_volume` of 0 is silent.
When `play_volume` is negative or not a number, the skill uses 90.
When `timeout_min` is 0, negative or not a number, the skill uses 1.

The settings form in `settingsmeta.yml` shows 2 for `timeout_min` ([#498](https://github.com/OpenVoiceOS/ovos-skill-alerts/issues/498)).
The form also shows `quiet_hours`, which no code reads.

The skill takes the time format, the date format and the default time zone from `mycroft.conf`.

## Connect a CalDAV server

1. Start the skill one time.
   It writes `dav_credentials.json` in `~/.local/share/mycroft/filesystem/skills/ovos-skill-alerts.openvoiceos/`.
2. Add one entry for each service.
   The name of the entry is the name of the service.

   ```json
   {
     "nextcloud": {
       "url": "https://<host>/remote.php/dav",
       "username": "<user>",
       "password": "<password>",
       "ssl_verify_cert": true
     }
   }
   ```

   The skill gives the keys of an entry to the `caldav` client as they are.
3. Put the service names in `services` in `settings.json`, for example `"nextcloud"`.
4. Restart OpenVoiceOS.
5. Say "which calendars are available" to hear the calendars.
   Say "sync my calendar" to sync at once.

The skill tells you when an entry is not complete or a server does not answer.
The skill reads the credentials file again when `services` or `frequency` changes.
After you edit only the file, or remove a service, restart OpenVoiceOS.

## What syncs

- Events, reminders and todo lists sync. Alarms and timers do not.
- The skill reads the todos, and the events of the next 365 days.
- When you create a reminder, an event or a todo list with sync on, the skill picks a calendar.
  With more than one service or calendar, it asks you.
- An alert from the [bus](bus-api.md) does not sync, unless it is an item on a synced list.
- A change by voice goes to the server.
- When you delete an alert on the server, the next sync removes it from the skill.
  A repeating alert can stay.

An event or a reminder whose UID holds an `@` does not ring ([#544](https://github.com/OpenVoiceOS/ovos-skill-alerts/issues/544)).

---
[← Voice commands](voice-commands.md) · [Home](index.md) · [How alerts ring →](scheduling.md)
