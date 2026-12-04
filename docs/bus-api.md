# Alerts for other skills: the bus messages
<!-- agent-hint
covers: the messages other skills use to read, create and cancel alerts, and their answers
source: __init__.py:_event_get_alerts, _event_create_alert, _event_cancel_alert
generated: no
verify: .venv/bin/python -m pytest -q test/test_bus_api.py
see: usage.md
-->

Other skills can read, create and cancel alerts over the bus: a calendar skill sets "remind me an hour before", a shopping-list skill puts "milk" on the list the skill keeps. The skill does not speak for these messages – the asking skill does. The alerts ring, sync with CalDAV and show on the screen as if they were set by voice.

## Example

```python
answer = bus.wait_for_response(
    Message("ovos.alerts.create", {"alert_type": "reminder", "name": "Emil's football",
                                   "expiration": "2026-12-05T15:00:00+01:00"}),
    "ovos.alerts.create.response")
# answer.data == {"ok": True, "ident": "…", "alert": "<the alert as JSON>"}
```

## Messages

| Message | Data | Answer |
| :--- | :--- | :--- |
| `ovos.alerts.get_alerts` | `alert_type` (`all`, `alarm`, `timer`, `reminder`, `event`, `todo`), `disposition` (`pending`, `missed`), `user` | `{ident: alert JSON}` |
| `ovos.alerts.create` | see below | `{ok, ident, alert}` or `{ok: false, error}` |
| `ovos.alerts.cancel` | `ident` | `{ok, ident}` or `{ok: false, error}` |

Each answer is `<message>.response`.

## Create

| Field | For | Meaning |
| :--- | :--- | :--- |
| `alert_type` | all | `alarm`, `timer`, `reminder`, `event` or `todo` |
| `name` | all | the alert's name; alarms and timers get a default name from their time |
| `expiration` | all but todo | ISO 8601 time; without an offset, the session's time zone |
| `duration` | timer | seconds, in place of `expiration` |
| `until` | event, repeats | ISO time: an event's end, or the last repeat |
| `repeat_days` | repeats | weekdays, 0 is Monday |
| `repeat_frequency` | repeats | seconds between two repeats |
| `prenotification` | reminder, event | seconds before, for a notice |
| `list` | todo | the ident or name of a list: the todo is an item on it |
| `lang` | all | the alert's language; the skill's by default |

A todo with no `list` is a new list. A second list with the same name is refused.

## Cancel

An item on a list is marked done, also on a CalDAV server, and leaves the list. Anything else is removed as when it is cancelled by voice, also on a CalDAV server.

---
[← Alert types and phrases](usage.md) · [Home](index.md) · [How the skill reads times →](times.md)
