"""Compare the tables of README.md and docs/ with the source files.

Reads the source as text or as a syntax tree and never imports the skill.
Prints what it compared and exits 1 on a difference.
"""
import ast
import json
import re
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FAILED = []


def read(path):
    return (ROOT / path).read_text(encoding="utf-8")


def check(label, ok):
    if not ok:
        FAILED.append(label)


def rows(path, *header):
    """The body rows of the table of ``path`` whose first cells are ``header``."""
    lines = read(path).splitlines()
    for i, line in enumerate(lines):
        cells = [c.strip() for c in line.strip("|").split("|")]
        if line.startswith("|") and cells[:len(header)] == list(header):
            out = []
            for row in lines[i + 2:]:
                if not row.startswith("|"):
                    break
                out.append([c.strip() for c in row.strip("|").split("|")])
            return out
    FAILED.append(f"{path}: no table {header}")
    return []


def code(cell):
    return cell.strip("`")


def quoted(text):
    return re.findall(r'"([^"]+)"', text)


def expand(template):
    """Every sentence of a locale template, with ``{slot}`` left in place."""
    group = re.search(r"\(([^()\[\]]*)\)|\[([^()\[\]]*)\]", template)
    if not group:
        return [template]
    options = group[1].split("|") if group[1] is not None else group[2].split("|") + [""]
    head, tail = template[:group.start()], template[group.end():]
    return [s for o in options for s in expand(head + o + tail)]


def lines_of(path):
    return [x.strip() for x in read(path).splitlines()
            if x.strip() and not x.lstrip().startswith("#")]


def matches(sentence, lang, intent):
    said = sentence.lower().strip(" ?.!")
    for line in lines_of(f"locale/{lang}/intent/{intent}.intent"):
        for form in expand(line):
            parts = re.split(r"\{[^}]*\}", " ".join(form.lower().split()))
            if re.fullmatch(".+".join(re.escape(p) for p in parts), said):
                return True
    return False


INTENTS = sorted(p.stem for p in (ROOT / "locale/en-US/intent").glob("*.intent"))
SKILL = ast.parse(read("__init__.py"))


def calls(tree, name):
    """The first string argument of every call of ``name``."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and node.args \
                and getattr(node.func, "attr", getattr(node.func, "id", None)) == name \
                and isinstance(node.args[0], ast.Constant):
            yield node.args[0].value


def assigned(path, name):
    for node in ast.parse(read(path)).body:
        if isinstance(node, ast.Assign) and any(getattr(t, "id", None) == name for t in node.targets):
            return ast.literal_eval(node.value)
    raise KeyError(name)


def check_intents():
    table = {code(r[0]): r[1] for r in rows("docs/voice-commands.md", "Intent", "Example")}
    handlers = sorted(c.removesuffix(".intent") for c in calls(SKILL, "intent_handler"))
    check("intent table = locale/en-US/intent", sorted(table) == INTENTS)
    check("intent table = @intent_handler", sorted(table) == handlers)
    for intent, example in table.items():
        check(f"{intent}: {example}", intent in INTENTS and matches(quoted(example)[0], "en-US", intent))
    print(f"intents: {len(table)}")


def check_sentences():
    """Each quoted command of a page matches an en-US intent template."""
    answers = {line.strip() for p in (ROOT / "locale/en-US/dialog").glob("*.dialog")
               for line in p.read_text(encoding="utf-8").splitlines() if line.strip()}
    sentences = []
    for row in rows("README.md", "You say"):
        sentences.append(quoted(row[0])[0])
        for answer in re.findall(r"`([^`]+)`", row[2]):
            check(f"README answer: {answer}", answer in answers)
    sentences += [quoted(x)[0] for x in read("docs/voice-commands.md").splitlines()
                  if x.startswith('- "')]
    for row in rows("docs/troubleshooting.md", "You say"):
        sentences += quoted(row[2])
    for sentence in sentences:
        check(f"no en-US template: {sentence}",
              any(matches(sentence, "en-US", i) for i in INTENTS))
    spoken = re.findall(r"`([^`]*[.?:!])`", read("docs/scheduling.md"))
    spoken += re.findall(r"`(I want [^`]+)`", read("docs/scheduling.md"))
    for answer in spoken:
        check(f"scheduling answer: {answer}", answer in answers)
    print(f"sentences: {len(sentences)}, spoken lines: {len(spoken)}")


def check_languages():
    table = rows("docs/voice-commands.md", "Language", "Say")
    for lang, say in table:
        if say == "not supported":
            check(f"{lang} is supported", not (ROOT / "locale" / lang).is_dir())
        else:
            check(f"{lang}: {say}", matches(quoted(say)[0], lang, "query_list_names"))
    for sentence, lang in re.findall(r'"([^"]+)" \(([a-z]{2}-[A-Z]{2})\)', read("README.md")):
        check(f"README {lang}: {sentence}", matches(sentence, lang, "create_alarm"))
    print(f"languages: {len(table)}")


def check_ringing():
    def voc(name):
        return {x.lower() for x in lines_of(f"locale/en-US/vocab/{name}.voc")}
    table = rows("docs/scheduling.md", "Say", "Result")
    for say, _ in table:
        phrase = quoted(say)[0]
        words = re.split(r" (?=\d)", phrase)[0]
        check(f"ringing answer: {phrase}", phrase in voc("dismiss") or words in voc("snooze"))
    print(f"ringing answers: {len(table)}")


def check_settings():
    defaults = assigned("util/config.py", "DEFAULT_SETTINGS")
    full = {code(r[0]): json.loads(code(r[1])) for r in rows("docs/settings.md", "Key", "Default")}
    check("settings table = DEFAULT_SETTINGS", full == defaults)
    short = {code(r[0]): json.loads(code(r[1])) for r in rows("README.md", "Key", "Default")}
    for key, value in short.items():
        check(f"README setting {key}", key in defaults and defaults[key] == value)
    print(f"settings: {len(full)} in docs, {len(short)} in README")


def check_bus():
    listened = set(calls(SKILL, "add_event")) | set(calls(SKILL, "register_handler"))
    listened.add(assigned("util/alert_manager.py", "SCHEDULER_MISSED"))
    for header in (("Message", "Data"), ("Message", "Use")):
        check(f"bus table {header}", bool(rows("docs/bus-api.md", *header)))
    sent = set(calls(SKILL, "Message")) | set(calls(ast.parse(read("util/media.py")), "Message"))
    text = read("docs/bus-api.md")
    part = text.split("## Messages the skill sends")[1]
    sent_docs = set(re.findall(r"^\| `([^`]+)`", part, re.M))
    received = set(re.findall(r"^\| `([^`]+)`", text.split("## Messages the skill sends")[0]
                              .split("## Requests")[1].split("## Fields")[0], re.M))
    received |= set(re.findall(r"^\| `([^`]+)`", text.split("## Messages from a screen")[1]
                               .split("## Messages the skill sends")[0], re.M))
    check(f"listened messages differ: {listened ^ received}", listened == received)
    check(f"sent messages differ: {sent ^ sent_docs}", sent == sent_docs)

    fields = {code(r[0]) for r in rows("docs/bus-api.md", "Field")}
    fn = next(n for n in ast.walk(SKILL)
              if isinstance(n, ast.FunctionDef) and n.name == "_alert_from_data")
    read_keys = set(calls(fn, "when"))
    for node in ast.walk(fn):
        if isinstance(node, ast.Call) and getattr(node.func, "attr", None) == "get" \
                and getattr(node.func.value, "id", None) == "data" and isinstance(node.args[0], ast.Constant):
            read_keys.add(node.args[0].value)
    check(f"create fields differ: {fields ^ read_keys}", fields == read_keys)
    print(f"bus: {len(received)} received, {len(sent_docs)} sent, {len(fields)} create fields")


def check_genders():
    genders = assigned("util/locale.py", "NOUN_GENDER")
    table = rows("docs/translations.md", "Dialog")
    check("gender table rows", {code(r[0]) for r in table} == set(genders))
    for row in table:
        dialog = code(row[0])
        for name, cell in zip(("masculine", "feminine", "neuter"), row[2:]):
            said = set() if cell == "none" else set(cell.split(", "))
            check(f"{dialog} {name}", said == {k for k, v in genders.get(dialog, {}).items() if v == name})
    print(f"gender rows: {len(table)}")


def check_times():
    test = " ".join(read("test/test_chronologia_direct.py").split())
    expected = {
        "27 June, 13:34": "ANCHOR + dt.timedelta(minutes=30)",
        "28 June, 10:00": "dt.datetime(2017, 6, 28, 10, 0, tzinfo=UTC)",
        "27 June, 20:00": "dt.datetime(2017, 6, 27, 20, 0, tzinfo=UTC)",
        "28 June, 09:00": "dt.datetime(2017, 6, 28, 9, 0, tzinfo=UTC)",
        "27 June, 16:30": "later)",
        "4 July, 09:00": "ANCHOR.replace(hour=9, minute=0) + dt.timedelta(weeks=1)",
    }
    table = rows("docs/times.md", "Language", "Utterance")
    for lang, utterance, result in table:
        call = f'"{quoted(utterance)[0]}", "{lang}")'
        case = test.partition(call)[2].split("def test_")[0]
        check(f"time example: {lang} {utterance} {result}",
              result in expected and expected[result] in case)
    print(f"time examples: {len(table)}")


def check_names():
    skill_id, = tomllib.loads(read("pyproject.toml"))["project"]["entry-points"]["opm.skill"]
    check("README skill id", f"skill id is `{skill_id}`" in read("README.md"))
    print(f"skill id: {skill_id}")


for run in (check_names, check_intents, check_sentences, check_languages, check_ringing,
            check_settings, check_bus, check_genders, check_times):
    run()
for failure in FAILED:
    print("DIFFERENT:", failure)
print(f"{len(FAILED)} differences")
sys.exit(1 if FAILED else 0)
