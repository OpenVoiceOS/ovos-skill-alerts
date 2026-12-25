# Bus messages
<!-- agent-hint
covers: the messages that another skill or a screen sends to the skill, and the messages the skill sends
source: __init__.py, util/media.py, util/alert_manager.py
generated: no
verify: python3 docs/check_examples.py
see: translations.md
-->

Another skill can read, create and cancel alerts over the bus.
The skill says nothing for these three messages: the skill that asks must speak.

## Example

```python
answer = bus.wait_for_response(
    Message("ovos.alerts.create", {"alert_type": "reminder",
                                   "name": "Emil's football",
                                   "expiration": "2030-12-05T15:00:00+01:00"}),
    "ovos.alerts.create.response")
# answer.data holds "ok", "ident" and "alert"
```

## Requests

Each answer is on `<message>.response`.

| Message | Data | Answer |
| :--- | :--- | :--- |
| `ovos.alerts.get_alerts` | `alert_type`, `disposition`, `user` | `{ident: alert as JSON}` |
| `ovos.alerts.create` | the fields below | `{ok, ident, alert}` or `{ok: false, error}` |
| `ovos.alerts.cancel` | `ident` | `{ok, ident}` or `{ok: false, error}` |

For `get_alerts`, `alert_type` is `all` (the default), `alarm`, `timer`, `reminder`, `event` or `todo`.
`disposition` is `pending` (the default), `active` or `missed`.
Without `user`, the answer holds the alerts of the local user.
A wrong `alert_type` or `disposition` gets `{error}`.

## Fields of a create request

| Field | For | Meaning |
| :--- | :--- | :--- |
| `alert_type` | all | `alarm`, `timer`, `reminder`, `event` or `todo` |
| `name` | all | name of the alert; a todo needs one |
| `expiration` | all but todo | ISO 8601 time; without an offset, the time zone of the session |
| `duration` | timer | seconds, in place of `expiration` |
| `until` | event, repeats | ISO 8601 time of the end of an event, or of the last repeat |
| `repeat_days` | repeats | list of weekdays, 0 is Monday |
| `repeat_frequency` | repeats | seconds between two repeats |
| `prenotification` | reminder, event | seconds before the time, for a notice |
| `list` | todo | id or name of a list: the todo is then an item on it |
| `lang` | all | language of the alert; the default is the language of the request |

An alert with no `name` gets a name from its time.
A time in the past is an error, unless the alert has a later repeat.
`repeat_days` and `repeat_frequency` give repeats, and `until` alone gives one each day.
A repeat after `until` does not count.
A todo with no `list` is a list.
A second list with the same name is an error.

The alerts ring as alerts from voice do.
The skill opens no page when it creates them.
A ringing alert opens its page.
See [What syncs](settings.md#what-syncs) for CalDAV.

## Cancel

For an item on a list, the skill marks the item as done and removes it from the list.
For a list, it also completes the items.
The skill removes each other alert as a cancel by voice does.

## Messages from a screen

| Message | Data | Effect |
| :--- | :--- | :--- |
| `ovos.alerts.cancel_alarm` | `alarmIndex` | stops the alarm with this id |
| `ovos.alerts.snooze_alarm` | `alarmIndex` | snoozes the alarm with this id |
| `ovos.alerts.dismiss_notification` | `alert` | removes a ringing or missed alert and its notice |
| `ovos.gui.show.active.timers` | none | shows the timers |
| `ovos.gui.show.active.alarms` | none | shows the alarms |
| `ovos.alerts.cancel_timer` | `timer.alertId` | stops the timer; GUI event only |

A GUI event has the skill id as a prefix.
For example, the last row is `ovos-skill-alerts.openvoiceos.ovos.alerts.cancel_timer`.

## Messages the skill listens to for itself

| Message | Use |
| :--- | :--- |
| `mycroft.ready` | with no GUI: start the sync and the home screen counts |
| `ovos.homescreen.displayed` | the same, with a GUI |
| `ovos.scheduler.missed` | move an alert to the missed list |

## Messages the skill sends

| Message | Use |
| :--- | :--- |
| `ovos.widgets.update` | alarm and timer counts |
| `ovos.notification.api.storage.clear.item` | remove a notice |
| `mycroft.volume.get` | read the volume |
| `mycroft.volume.set` | set the volume of an alert |
| `mycroft.volume.increase` | raise the volume of an alarm |
| `ovos.common_play.ping` | look for a media player |
| `ovos.common_play.play` | play media |
| `ovos.common_play.stop` | stop media |
| `system.display.homescreen` | go back to the home screen |

---
[← How the skill reads times](times.md) · [Home](index.md) · [Translations →](translations.md)
