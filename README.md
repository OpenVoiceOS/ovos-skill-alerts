# Alerts
<!-- agent-hint
covers: what the skill does, install, example sentences with answers, the main settings, the docs links
source: __init__.py, util/config.py, locale/, pyproject.toml
generated: no
verify: python3 docs/check_examples.py
see: docs/index.md
-->

This [OpenVoiceOS](https://github.com/OpenVoiceOS) skill sets alarms, timers, reminders, events and todo lists by voice.
It can sync reminders, events and todo lists with a CalDAV server.

## Install

```bash
uv pip install --prerelease=allow ovos-skill-alerts
```

The stable release on PyPI is older than these pages: for example, it has no `ovos.alerts.create` message.
For that reason the command takes a prerelease.

Run the command in the environment that runs OpenVoiceOS.
Then restart OpenVoiceOS.
The skill id is `ovos-skill-alerts.openvoiceos`.

This skill replaces the Mycroft alarm, reminder and timer skills.
Remove them first, because their intents collide with this skill.

## What to say

| You say | Result | It answers |
| :--- | :--- | :--- |
| "set an alarm for 8 am" | sets an alarm | `Your {kind} is set for {begin}, in {remaining}.` |
| "wake me up at 7 am" | sets an alarm | `Your {kind} is set for {begin}, in {remaining}.` |
| "start a timer for 5 minutes" | starts a timer | `Timer for {remaining}, starting now.` |
| "remind me to call mom at 9 am" | sets a reminder | `Your {kind} is set for {begin}, in {remaining}.` |
| "what are my upcoming reminders" | reads the reminders | `You have the following {kind}s:` or `You have no upcoming {kind}s.` |
| "cancel my next alarm" | removes the next alarm | `Cancelling the {kind} called {name}.` |
| "what is on my shopping list" | reads a list | `On the {name} list is {items}.` or `There is no entry {name} stored.` |
| "did i miss anything" | reads the missed alerts | `Here's what you missed:` or `You haven't missed any alerts.` |

The words in braces are values that the skill fills in.

The skill has intent files in other languages too.
For example, say "põe um alarme" (pt-PT), "stelle einen Alarm" (de-DE) or "mets une alarme" (fr-FR).

Some requests do not work as you can expect.
Read [Known limits](docs/troubleshooting.md) before you use the skill for a wake-up call.

## Settings

The skill reads its own `settings.json`.
By default the file is `~/.config/mycroft/skills/ovos-skill-alerts.openvoiceos/settings.json`.

| Key | Default | Effect |
| :--- | :--- | :--- |
| `speak_alarm` | `false` | speak an alarm in place of the sound |
| `speak_timer` | `true` | speak a timer in place of the sound |
| `snooze_mins` | `15` | snooze length in minutes |
| `timeout_min` | `1` | how long an alert rings |
| `services` | `""` | CalDAV services to sync |

[Settings and CalDAV sync](docs/settings.md) lists every setting.

## Documentation

| Page | What you get there |
| :--- | :--- |
| [Voice commands](docs/voice-commands.md) | each intent, with a sentence and its effect, and the languages |
| [Settings and CalDAV sync](docs/settings.md) | every setting, and how to connect a CalDAV server |
| [How alerts ring](docs/scheduling.md) | what you hear, snooze, stop, missed alerts and restarts |
| [How the skill reads times](docs/times.md) | which time a phrase gives |
| [Bus messages](docs/bus-api.md) | read, create and cancel alerts from another skill or a screen |
| [Translations](docs/translations.md) | the locale files, and how to test them |
| [Known limits](docs/troubleshooting.md) | requests that fail, and what to say in their place |
| [OpenVoiceOS technical manual](https://openvoiceos.github.io/beta-technical-manual/skill-examples-alerts-time/) | the alerts skill with the date and time and naptime skills |

## Credits

[NeonGeckoCom](https://github.com/NeonGeckoCom), [NeonDaniel](https://github.com/NeonDaniel).

## License

[BSD-3-Clause](LICENSE.md).
