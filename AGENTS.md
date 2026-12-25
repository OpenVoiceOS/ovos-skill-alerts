# ovos-skill-alerts: agent notes

An OpenVoiceOS skill for alarms, timers, reminders, events and todo lists, with optional CalDAV sync.

## Map

| Path | Contents |
| :--- | :--- |
| `__init__.py` | `AlertSkill`: intents, dialogs, converse, stop, bus messages, GUI |
| `util/alert.py` | the `Alert` model and its repeat rules |
| `util/alert_manager.py` | storage, schedules, missed alerts, CalDAV sync |
| `util/parse_utils.py` | reads times, names, repeats and counts from an utterance |
| `util/locale.py` | spoken numbers, durations, vocabulary checks |
| `util/dav_utils.py` | CalDAV items and credentials |
| `util/media.py` | media alarms |
| `util/config.py` | default settings and time zone |
| `locale/<lang>/` | intent, entity, vocab, dialog and blacklist files |
| `gui/qt5/` | QML pages |
| `test/`, `test/end2end/` | unit tests and ovoscope tests |
| `docs/` | user documentation; start at `docs/index.md` |

## Setup, test and lint

```bash
uv venv .venv
uv pip install --python .venv/bin/python --prerelease=allow -e '.[test]'
```

| Workflow file | What it runs |
| :--- | :--- |
| `.github/workflows/build-tests.yml` | `pytest` on `test/`, with the `test` extra |
| `.github/workflows/ovoscope.yml` | `pytest` on `test/end2end/`, with no parallel workers |
| `.github/workflows/coverage.yml` | coverage of `test/` |
| `.github/workflows/lint.yml` | `ruff check` |
| `.github/workflows/skill-check.yml` | locale report and `ovos-spec-lint`. A missing `locale/en-US/` folder or a lint error fails |

```bash
.venv/bin/python -m pytest test/ --ignore=test/end2end
.venv/bin/python -m pytest test/end2end/
ruff check .
python3 docs/check_examples.py
```

`pytest.ini` stops a test after 420 seconds.

## Rules that the tests enforce

- Each intent has one `.intent` file. A second file such as `_alt` or `_2` fails.
- Each language has each `en-US` intent file and dialog file.
- Each template line of a locale file expands.
- A `.voc` line holds more than punctuation.
- Each language has a golden utterance file, and each golden row names an intent file.
- Each utterance in a test file carries the language it is written in.
- `test/known_intent_ties.json` records the gold utterances that tie between intents.

## Docs

`docs/check_examples.py` compares the tables in the README and `docs/` with the source.
Change the pages with the code, then run it.
