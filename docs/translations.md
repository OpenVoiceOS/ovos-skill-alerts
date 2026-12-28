# Translations
<!-- agent-hint
covers: the locale file types, the number genders and the golden utterance files
source: locale/, util/locale.py, test/end2end/
generated: no
verify: python3 docs/check_examples.py
see: troubleshooting.md
-->

This page tells which files hold the words of a language and how the tests check them.
Translate the skill with OVOS Localize.

## File types

Each language has a folder `locale/<lang>/`.

| Folder | Contents |
| :--- | :--- |
| `intent/` | `.intent` files: the sentences of each intent |
| `entity/` | `.entity` files: values for a `{slot}` |
| `vocab/` | `.voc` files: words that the code looks for, such as `until`, `repeat` or `snooze` |
| `dialog/` | `.dialog` files: what the skill says, with `{placeholders}` |
| `blacklist/` | `.blacklist` files of the intents and slots |

The skill uses file intents. It registers no Adapt keyword intents.

Some files start with a comment that says a machine wrote them and no native speaker checked them.

## Rules that the tests check

- Each language has each `en-US` intent file, with at least one sentence.
- Each language has the dialog files of `en-US`, and each dialog that the code names.
- Each template line of a locale file expands.
- A `.voc` line holds more than punctuation.
- Each language has a golden utterance file.

## Golden utterances

The folder `test/end2end/` holds two files for each language:

- `golden_utterances_<lang>.jsonl`: sentences, each with the intent that it must reach.
- `negative_utterances_<lang>.jsonl`: sentences that must not reach the skill.

`test_golden_utterances.py` sends each row to the `ovos-m2v-pipeline` prototype pipeline.

## Numbers

The skill spells the numbers of these dialogs with numtag, in the gender of the noun.
The table `NOUN_GENDER` in `util/locale.py` holds these genders.

| Dialog | What it counts | Masculine | Feminine | Neuter |
| :--- | :--- | :--- | :--- | :--- |
| `timer_status` | timers, as ordinals | pt, es, fr, it, ca, gl | none | none |
| `list_todo_num_deleted` | removed entries | pt, de, ca, gl | es, fr, it | da, nb |
| `list_todo_subitems_added` | added entries | de, gl | pt, es, fr, it, ca | nb |
| `list_todo_lists` | lists | none | pt, es, fr, it, de, ca, gl | none |

The dialogs `list_alert_timeframe_intro`, `confirm_cancel_timeframe`, `confirm_cancel_all`, `property_changed_priority` and `selection_not_understood` get their number as digits.

A language that is not in a row gets the default of numtag.
When numtag cannot write a number in a language, the skill uses `ovos-number-parser`.

---
[← Bus messages](bus-api.md) · [Home](index.md) · [Known limits →](troubleshooting.md)
