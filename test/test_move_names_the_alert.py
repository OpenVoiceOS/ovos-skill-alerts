"""A move that names its alert by a time: "change my 7 am alarm to 8 am".

padacioso matches each sentence with the templates of its language, and the real
handler gets the slots of that match. The clock stands at Wednesday 4 March 2026,
22:00. An alert at "7:00" is one of Thursday.
"""
import datetime as dt
import json
from functools import lru_cache
from pathlib import Path
from unittest.mock import Mock, patch

import pytest
import time_machine
from ovos_bus_client.message import Message
from ovos_spec_tools.expansion import expand
from padacioso import IntentContainer
from test_known_intent_ties import LOCALES, _lines
from test_move_to_a_past_time import Run, _march

from ovos_skill_alerts.util import AlertType, Weekdays
from ovos_skill_alerts.util.alert import Alert
from ovos_skill_alerts.util.parse_utils import get_default_alert_name

KINDS = {"alarm": AlertType.ALARM, "reminder": AlertType.REMINDER, "event": AlertType.EVENT,
         "timer": AlertType.TIMER}
NONE_THERE = "error_no_scheduled_kind"


@lru_cache
def _templates(lang):
    container = IntentContainer(fuzz=False)
    vocs = {f.stem: _lines(f) for f in (LOCALES / lang / "vocab").glob("*.voc")}
    for f in (LOCALES / lang / "entity").glob("*.entity"):
        vocs[f.stem] = _lines(f)
        container.add_entity(f.stem, vocs[f.stem])
    container.add_intent("reschedule_alert", [
        sample for line in _lines(LOCALES / lang / "intent" / "reschedule_alert.intent")
        for sample in expand(line, vocs)])
    return container


@pytest.fixture(scope="module")
def module_run(tmp_path_factory):
    with time_machine.travel(_march(4, 22), tick=False) as clock:
        run = Run(tmp_path_factory.mktemp("skill"), clock)
        yield run
        run.skill.shutdown()
        run.skill.default_shutdown()


@pytest.fixture
def move(module_run):
    """Store alerts, say a sentence, and give what stands then and what the skill says."""
    skill, manager = module_run.skill, module_run.manager
    idents = []

    def _move(utterance, *stored, lang="en-US", kind="alarm", pick=(), slots=None,
              question=None, answer="yes"):
        for when, name, *repeat in stored:
            idents.append(manager.add_alert(Alert.create(
                expiration=when, alert_type=KINDS[kind], lang=lang,
                alert_name=name or get_default_alert_name(when, KINDS[kind], lang=lang),
                **dict(repeat))))
        if slots is None:
            slots = _templates(lang).calc_intent(utterance)["entities"]
        speak, which = Mock(), Mock(side_effect=lambda alerts: [alerts[i] for i in pick])
        ask = Mock(return_value=answer)
        with patch.multiple(skill, speak_dialog=speak, _ask_which_by_time=which,
                            _display_alert=Mock(), ask_yesno=ask):
            skill.handle_reschedule_alert(Message(
                "reschedule_alert.intent", {"utterance": utterance, "lang": lang, **slots},
                {"lang": lang}))
        asked = [call[0][0] for call in ask.call_args_list
                 if call[0][0] != "reschedule_recurring_ask"]
        assert asked == ([question] if question else [])
        now = [manager.pending_alerts[ident].expiration for ident in idents]
        if answer != "yes":
            speak.assert_not_called()
            return now
        speak.assert_called_once()
        dialog = speak.call_args[0][0]
        assert which.called == bool(pick)
        return now, \
            "moved" if dialog.startswith("alert_rescheduled") else dialog

    yield _move
    for ident in idents:
        manager.rm_alert(ident)


def _at(*clocks, day=5):
    return [_march(day, *map(int, clock.split(":"))) for clock in clocks]


MONDAY = (_march(9, 7), "", ("repeat_days", {Weekdays.MON}))
FRIDAY = (_march(6, 7), "", ("repeat_days", {Weekdays.FRI}))

IN_EACH_LANGUAGE = [
    ("en-US", "change my 7 am alarm to 8 am"),
    ("en-US", "change my alarm from 7 am to 8 am"),
    ("en-US", "from 7 am to 8 am move my alarm"),
    ("en-US", "the alarm at 7 am move it to 8 am"),
    ("en-US", "can you move my 7 am alarm to 8 am"),
    ("en-US", "move my alarm from seven to eight in the morning"),
    ("en-US", "change the 7 o'clock alarm to 8 am"),
    ("ca-ES", "canvia la alarma de les 7 a les 8"),
    ("da-DK", "flyt min alarm fra klokken 7 til klokken 8"),
    ("de-DE", "verschiebe meinen Wecker von 7 Uhr auf 8 Uhr"),
    ("de-DE", "ändere den 7 Uhr Wecker auf 8 Uhr"),
    ("es-CO", "mueve la alarma de las siete a las ocho"),
    ("es-ES", "cambia mi alarma de las 7 a las 8"),
    ("fa-IR", "من ساعت هفت هشدار حرکت به ساعت هشت"),
    ("fr-FR", "déplace mon alarme de 7 heures à 8 heures"),
    ("gl-ES", "cambia a alarma das 7 ás 8"),
    ("it-IT", "sposta la sveglia dalle 7 alle 8"),
    ("nb-NO", "flytt min alarm fra klokken 7 til klokken 8"),
    ("pl-PL", "przesuń mój alarm od 7 rano do 8 rano"),
    ("pt-BR", "mova o meu alarme das sete da manhã para as oito da manhã"),
    ("pt-PT", "muda o alarme das 7 da manhã para as 8 da manhã"),
    ("ru-RU", "перенеси мой будильник с 7 утра на 8 утра"),
    ("sv-SE", "flytta min alarm från klockan 7 till klockan 8"),
]


@pytest.mark.parametrize("lang, utterance", IN_EACH_LANGUAGE)
@pytest.mark.parametrize("stored, then, says", [
    (["7:00"], ["8:00"], "moved"),
    (["7:00", "9:00"], ["8:00", "9:00"], "moved"),
    (["9:00", "7:00"], ["9:00", "8:00"], "moved"),
    (["9:00"], ["9:00"], NONE_THERE),
])
def test_the_time_in_front_of_the_target_names_the_alarm(
        move, lang, utterance, stored, then, says):
    assert move(utterance, *((when, "") for when in _at(*stored)), lang=lang) == (_at(*then), says)


@pytest.mark.parametrize("utterance, slots", [
    ("change my 7 am alarm to 8 am", {"old": "7 am alarm to 8 am", "time": "8 am"}),
    ("the alarm at 7 am move it to 8 am",
     {"schedkind": "alarm", "old": "at 7 am move it to 8 am", "time": "8 am"}),
    ("move my alarm from 7 to 8 am",
     {"schedkind": "alarm", "old": "from 7 to 8 am", "time": "8 am"}),
])
@pytest.mark.parametrize("stored, then, says", [
    (["7:00", "9:00"], ["8:00", "9:00"], "moved"), (["9:00"], ["9:00"], NONE_THERE)])
def test_padatious_fills_the_slot_of_the_old_time_too_far(
        move, utterance, slots, stored, then, says):
    assert move(utterance, *((when, "") for when in _at(*stored)), slots=slots) == \
        (_at(*then), says)


@pytest.mark.parametrize("lang, utterance", [
    ("en-US", "move my alarm from 7 to 8"),
    ("pt-PT", "muda o alarme das 7 para as 8"),
    ("pt-BR", "mova o meu alarme das sete para as oito"),
    ("eu-ES", "aldatu 7ko alarma eta jarri 8etarako"),
    ("kab", "err alarme ad yili ɣef tmanya deg umkan n sebɛa"),
])
def test_an_hour_with_no_word_of_a_time_names_the_alarm_too(move, lang, utterance):
    assert move(utterance, *((when, "") for when in _at("9:00")), lang=lang) == \
        (_at("9:00"), NONE_THERE)


@pytest.mark.parametrize("kind", ["reminder", "event"])
@pytest.mark.parametrize("utterance, stored, then, says", [
    ("move my 3 pm {} to 4 pm", ["15:00 gym"], ["16:00"], "moved"),
    ("move my 3 pm {} to 4 pm", ["15:00 gym", "17:00 dentist"], ["16:00", "17:00"], "moved"),
    ("move my 3 pm {} to 4 pm", ["17:00 gym"], ["17:00"], NONE_THERE),
    # the name and the time name one alert together
    ("move my 3 pm dentist {} to 4 pm", ["15:00 gym", "15:00 dentist"], ["15:00", "16:00"],
     "moved"),
    # a number in a name is no time
    ("move the {} for 2 pizzas to 8 am", ["7:00 2 pizzas"], ["8:00"], "moved"),
    ("move the 7 am pills {} to 8 am", ["9:00 7 am pills"], ["8:00"], "moved"),
])
def test_a_reminder_and_an_event(move, kind, utterance, stored, then, says):
    alerts = [(_at(clock)[0], name) for clock, name in (row.split(" ", 1) for row in stored)]
    assert move(utterance.format(kind), *alerts, kind=kind) == (_at(*then), says)


@pytest.mark.parametrize("utterance, then", [
    ("move my event from monday to tuesday at 4 pm", [_march(10, 16), _march(6, 15)]),
    ("move my friday event to 5 pm", [_march(9, 15), _march(6, 17)]),
    ("move my event at 3 pm on friday to 5 pm", [_march(9, 15), _march(6, 17)]),
    ("move my saturday event to 5 pm", [_march(9, 15), _march(6, 15)]),
])
def test_a_day_names_the_event(move, utterance, then):
    """One event is on Monday 9 March, the other on Friday 6 March."""
    stored = [_march(9, 15), _march(6, 15)]
    assert move(utterance, *zip(stored, ("gym", "dentist")), kind="event") == \
        (then, "moved" if then != stored else NONE_THERE)


@pytest.mark.parametrize("utterance, stored, pick, then", [
    ("change the 7:30 alarm to 9 pm", ["7:30", "19:30"], [1], ["7:30", "21:00"]),
    ("move my alarm from 8 to 9:30 am", ["8:00", "20:00"], [0], ["9:30", "20:00"]),
])
def test_two_alarms_at_the_time_give_a_question(move, utterance, stored, pick, then):
    assert move(utterance, *((when, "") for when in _at(*stored)), pick=pick) == \
        (_at(*then), "moved")


@pytest.mark.parametrize("utterance, stored, then", [
    ("change my 7 pm alarm to 8 pm", ["7:00", "19:00"], ["7:00", "20:00"]),
    ("move my morning alarm to 8 am", ["19:00", "7:00"], ["19:00", "8:00"]),
    ("move my evening alarm to 8 pm", ["7:00", "19:00"], ["7:00", "20:00"]),
])
def test_the_half_and_the_part_of_the_day_name_the_alarm(move, utterance, stored, then):
    assert move(utterance, *((when, "") for when in _at(*stored))) == (_at(*then), "moved")


@pytest.mark.parametrize("lang, kind, utterance, when", [
    ("en-US", "event", "move the event for route 66 to 5 pm", "17:00"),
    ("en-US", "event", "move the event for room 101 to 8 am", "8:00"),
    ("en-US", "event", "move the event for flight 747 to 8 am", "8:00"),
    ("da-DK", "alarm", "flyt min alarm værelse 101 til klokken 17", "17:00"),
    ("it-IT", "alarm", "sposta la sveglia stanza 101 alle 17", "17:00"),
    ("it-IT", "alarm", "sposta la sveglia stanza 12 alle 17", "17:00"),
])
def test_a_number_that_is_no_hour(move, lang, kind, utterance, when):
    assert move(utterance, (_at("15:00")[0], "gym"), lang=lang, kind=kind) == (_at(when), "moved")


A_ROOM_AND_AN_HOUR = [
    ("en-US", "clean room 12", "move my event from room 12 to 5 pm",
     "move my event from 12 to 5 pm"),
    ("fr-FR", "nettoyer salle 12", "déplace mon rendez-vous de salle 12 à 17 heures",
     "déplace mon rendez-vous de 12 à 17 heures"),
    ("es-ES", "reunión en sala 12", "mueve mi evento de sala 12 a las 5 de la tarde",
     "mueve mi evento de las 12 a las 5 de la tarde"),
    ("es-CO", "reunión en sala 12", "mueve mi evento de sala 12 a las 5 de la tarde",
     "mueve mi evento de las 12 a las 5 de la tarde"),
    ("de-DE", "Treffen Zimmer 12", "verschiebe meinen Termin von Zimmer 12 auf 17 Uhr",
     "verschiebe meinen Termin von 12 auf 17 Uhr"),
    ("nl-NL", "vergadering kamer 12", "verplaats mijn afspraak van kamer 12 naar 17:00",
     "verplaats mijn afspraak van 12 naar 17:00"),
    ("sv-SE", "möte rum 12", "flytta mitt möte från rum 12 till klockan 17",
     "flytta mitt möte från 12 till klockan 17"),
    ("da-DK", "møde lokale 12", "flyt min aftale fra lokale 12 til klokken 17",
     "flyt min aftale fra 12 til klokken 17"),
    ("nb-NO", "møte rom 12", "flytt min avtale fra rom 12 til klokken 17",
     "flytt min avtale fra 12 til klokken 17"),
    ("gl-ES", "reunión sala 12", "move o meu evento de sala 12 ás 17",
     "move o meu evento das 12 ás 17"),
    ("ca-ES", "reunió sala 12", "mou el meu esdeveniment de sala 12 a les 17",
     "mou el meu esdeveniment de les 12 a les 17"),
    ("it-IT", "riunione sala 12", "sposta il mio evento da sala 12 alle 17",
     "sposta il mio evento dalle 12 alle 17"),
    ("pt-PT", "reunião na sala 12", "muda o meu evento de sala 12 para as 5 da tarde",
     "muda o meu evento das 12 para as 5 da tarde"),
    ("pt-BR", "reunião na sala 12", "mude o meu evento da sala 12 para as 5 da tarde",
     "mude o meu evento das 12 para as 5 da tarde"),
    ("pl-PL", "sala 12 spotkanie", "przesuń mój wydarzenie od sala 12 do 17:00",
     "przesuń mój wydarzenie od 12 do 17:00"),
    ("ru-RU", "встреча комната 12", "перенеси мой событие с комната 12 на 17:00",
     "перенеси мой событие с 12 на 17:00"),
]


@pytest.mark.parametrize("lang, name, room", [row[:3] for row in A_ROOM_AND_AN_HOUR])
@pytest.mark.parametrize("other", [[], [(_march(5, 12), "sport")]])
def test_from_room_12_is_the_event_in_room_12(move, lang, name, room, other):
    assert move(room, (_march(5, 15), name), *other, lang=lang, kind="event") == (
        [_march(5, 17), *(when for when, _ in other)], "moved")


@pytest.mark.parametrize("lang, hour", [(row[0], row[3]) for row in A_ROOM_AND_AN_HOUR])
def test_from_12_is_the_event_at_12(move, lang, hour):
    assert move(hour, (_march(5, 15), "gym"), (_march(5, 12), "sport"),
                lang=lang, kind="event") == ([_march(5, 15), _march(5, 17)], "moved")


@pytest.mark.parametrize("lang, name, hour", [
    (lang, name, hour) for lang, name, _, hour in A_ROOM_AND_AN_HOUR])
def test_from_12_can_be_the_event_in_room_12(move, lang, name, hour):
    """The alerts of the question are in the order of their time."""
    assert move(hour, (_march(5, 15), name), (_march(5, 12), "sport"), pick=[0],
                lang=lang, kind="event") == ([_march(5, 15), _march(5, 17)], "moved")


GYM = "16:00 gym"


@pytest.mark.parametrize("lang, kind, utterance, stored, then", [
    # a number in the name that is also the hour of another alert
    ("en-US", "event", "move the dinner for 4 event to 8 pm", ["19:00 dinner for 4", GYM],
     ["20:00", "16:00"]),
    ("en-US", "reminder", "move the meet at 7 reminder to 8 pm", ["19:00 meet at 7", "7:00 pill"],
     ["20:00", "7:00"]),
    ("en-US", "event", "move my appointment at 12 main street to 5 pm",
     ["15:00 dentist at 12 main street", "12:00 lunch"], ["17:00", "12:00"]),
    ("fr-FR", "event", "déplace le rendez-vous de table de 6 à 20 heures",
     ["15:00 dîner table de 6", "18:00 sport"], ["20:00", "18:00"]),
    ("es-ES", "event", "mueve el evento de mesa de 6 a las 8 de la noche",
     ["15:00 cena mesa de 6", "18:00 gimnasio"], ["20:00", "18:00"]),
    ("pt-PT", "event", "muda o evento de mesa de 6 para as 8 da noite",
     ["15:00 jantar mesa de 6", "18:00 ginásio"], ["20:00", "18:00"]),
    ("gl-ES", "event", "move o meu evento de cea de 8 ás 21",
     ["15:00 cea de 8 amigos", "20:00 ximnasio"], ["21:00", "20:00"]),
    ("ru-RU", "event", "перенеси мероприятие для встречи в 12 кабинете на 17:00",
     ["15:00 встреча в 12 кабинете", "12:00 спорт"], ["17:00", "12:00"]),
    ("en-US", "reminder", "move my reminder from apartment 5 to 6 pm",
     ["15:00 package from apartment 5", "17:00 take pills"], ["18:00", "17:00"]),
    # the name and the time name one alert together
    ("en-US", "event", "move my 7 am gym event to 8 am", ["7:00 gym", "18:00 gym"],
     ["8:00", "18:00"]),
    # the whole name
    ("en-US", "event", "move the dinner at 7 event to 5 pm",
     ["15:00 dinner at 7", "16:00 dinner with ana at 7"], ["17:00", "16:00"]),
])
def test_the_alert_that_explains_more_words_moves(move, lang, kind, utterance, stored, then):
    alerts = [(_at(clock)[0], name) for clock, name in (row.split(" ", 1) for row in stored)]
    assert move(utterance, *alerts, lang=lang, kind=kind) == (_at(*then), "moved")


@pytest.mark.parametrize("lang, kind, utterance, stored", [
    ("en-US", "event", "move the dinner event for 4 to 8 pm", ["19:00 dinner", GYM]),
    ("en-US", "event", "move my 3 pm dentist event to 4 pm", ["15:00 gym", "17:00 dentist"]),
    ("en-US", "event", "move the event for the 7 to 5 pm", ["15:00 bus 7 trip", "7:00 gym"]),
    ("en-US", "reminder", "move my reminder from studio 5 to 6 pm",
     ["15:00 package from apartment 5", "17:00 take pills"]),
    ("sv-SE", "event", "flytta mitt möte från 12 till klockan 17",
     ["15:00 möte i rum 12", "12:00 sport"]),
])
@pytest.mark.parametrize("pick", [0, 1])
def test_words_that_name_two_alerts_or_none_give_a_question(
        move, lang, kind, utterance, stored, pick):
    alerts = sorted((_at(clock)[0], name) for clock, name in (row.split(" ", 1) for row in stored))
    then, says = move(utterance, *alerts, lang=lang, kind=kind, pick=[pick])
    assert says == "moved"
    assert [now != before for now, (before, _) in zip(then, alerts)] == [pick == 0, pick == 1]


def test_the_12_is_a_date_or_an_hour(move):
    exam, lunch = (_march(12, 15), "exam"), (_march(5, 12), "lunch")
    assert move("move my event on the 12 to 5 pm", lunch, exam, kind="event", pick=[1]) == (
        [_march(5, 12), _march(12, 17)], "moved")


@pytest.mark.parametrize("lang, utterance", [
    ("en-US", "move my event on the 12th to 5 pm"),
    ("en-US", "move my event from the 12th to 5 pm"),
    ("de-DE", "verschiebe meinen Termin vom 12. auf 17 Uhr"),
])
def test_the_12th_is_a_date(move, lang, utterance):
    assert move(utterance, (_march(5, 12), "sport"), (_march(12, 15), "exam"), lang=lang,
                kind="event") == ([_march(5, 12), _march(12, 17)], "moved")


@pytest.mark.parametrize("utterance, stored", [
    ("move my dentist appointment at 9 am to 8 am", (_march(5, 7), "pill")),
    ("move my dentist appointment on friday to 5 pm", (_march(9, 15), "dentist")),
])
def test_one_event_that_is_not_the_named_one_stays(move, utterance, stored):
    assert move(utterance, stored, kind="event") == ([stored[0]], NONE_THERE)


@pytest.mark.parametrize("answer", ["yes", "no"])
@pytest.mark.parametrize("lang, kind, utterance, slots, stored, then, question", [
    ("en-US", "event", "move my sales meeting event at 3 pm to 4 pm", None,
     ["15:00 team meeting", "13:00 gym"], ["16:00", "13:00"],
     "team meeting, three o'clock in the afternoon?"),
    ("en-US", "event", "move my dinner event with ana at 3 pm to 5 pm", None,
     ["15:00 dinner with bob"], ["17:00"], "dinner with bob, three o'clock in the afternoon?"),
    ("en-US", "event", "move the event we have at 3 pm to 4 pm",
     {"old": "event we have at 3 pm", "time": "4 pm"},
     ["15:00 dentist", "12:00 lunch"], ["16:00", "12:00"],
     "dentist, three o'clock in the afternoon?"),
    ("en-US", "event", "move my dentist appointment at 7 am to 8 am", None,
     ["7:00 pill", GYM], ["8:00", "16:00"], "pill, seven o'clock in the morning?"),
    ("en-US", "event", "move my appointment at 12 main street to 5 pm", None,
     ["15:00 dentist", "12:00 lunch"], ["15:00", "17:00"], "lunch, noon?"),
    ("pt-PT", "event", "muda a minha consulta das 3 da tarde para as 5 da tarde", None,
     ["15:00 dentista", "13:00 ginásio"], ["17:00", "13:00"], "dentista, três da tarde?"),
])
def test_a_word_that_the_one_alert_at_the_time_does_not_explain_gives_a_question(
        move, lang, kind, utterance, slots, stored, then, question, answer):
    alerts = [(_at(clock)[0], name) for clock, name in (row.split(" ", 1) for row in stored)]
    assert move(utterance, *alerts, lang=lang, kind=kind, slots=slots, question=question,
                answer=answer) == (
        (_at(*then), "moved") if answer == "yes" else [when for when, _ in alerts])


@pytest.mark.parametrize("utterance, slots, stored, then", [
    ("move the alarm i have at 7 am to 8 am", None, ["7:00", "9:00"], ["8:00", "9:00"]),
    ("move my alarm set for 7 am to 8 am", {"old": "alarm set for 7 am", "time": "8 am"},
     ["7:00", "9:00"], ["8:00", "9:00"]),
    ("change my daily 7 am alarm to 8 am", None, ["7:00"], ["8:00"]),
    ("move my second alarm from 9 am to 10 am", None, ["7:00", "9:00"], ["7:00", "10:00"]),
    ("move the 7 am one to 8 am", None, ["7:00", "9:00"], ["8:00", "9:00"]),
])
def test_an_alarm_needs_no_word_but_its_time(move, utterance, slots, stored, then):
    assert move(utterance, *((when, "") for when in _at(*stored)), slots=slots) == (
        _at(*then), "moved")


@pytest.mark.parametrize("utterance", [
    "move the one for the dentist to 5 pm", "move my first dentist event to 5 pm",
    "move my second dentist event to 5 pm", "move my one dentist event to 5 pm",
    "change the dentist event one more time to 5 pm"])
def test_one_and_second_are_no_hour(move, utterance):
    assert move(utterance, (_march(5, 13), "gym"), (_march(5, 15), "dentist"),
                (_march(6, 2), "flight"), kind="event") == (
        [_march(5, 13), _march(5, 17), _march(6, 2)], "moved")


def test_the_dentist_one_is_not_the_event_at_1_pm(move):
    assert move("move the dentist one to 5 pm", (_march(5, 13), "gym"), (_march(5, 15), "dentist"),
                kind="event") == ([_march(5, 13), _march(5, 17)], "moved")


@pytest.mark.parametrize("pick, then", [(0, [(5, 17), (5, 15)]), (1, [(5, 13), (5, 17)])])
def test_the_other_one_gives_a_question(move, pick, then):
    assert move("move the other one to 5 pm", (_march(5, 13), "gym"), (_march(5, 15), "dentist"),
                kind="event", pick=[pick]) == ([_march(*when) for when in then], "moved")


def test_the_other_one_of_one_event(move):
    assert move("move the other one to 5 pm", (_march(5, 13), "gym"), kind="event") == (
        [_march(5, 17)], "moved")


def test_a_new_hour_that_is_read_as_a_length_moves_nothing(move):
    """ "As 16 horas" is read as 16 hours, and the skill does not say the new time."""
    assert move("muda o meu evento das 15 horas para as 16 horas", (_march(5, 15), "dentista"),
                (_march(5, 13), "ginásio"), lang="pt-PT", kind="event",
                question="dentista, três da tarde?") == (
        [_march(5, 15), _march(5, 13)], "error_no_time")


def _trained_moves():
    rows = Path(__file__).parent / "trained_move_slots.jsonl"
    for line in rows.read_text("utf-8").splitlines():
        row = json.loads(line)
        issue = f"OpenVoiceOS/ovos-skill-alerts#{row.get('issue')}"
        yield pytest.param(row, id=row["utterance"], marks=[
            pytest.mark.xfail(strict=True, reason=issue)] * ("issue" in row))


@pytest.mark.parametrize("row", _trained_moves())
def test_the_slots_of_a_trained_padatious(move, module_run, row):
    """The slots are recorded: each training gives others. It is 10:00."""
    def when(clock):
        hour, minute = map(int, clock.split(":"))
        return _march(4 if hour > 10 else 5, hour, minute)

    module_run.clock.move_to(_march(4, 10))
    try:
        stored = [(when(clock), name) for clock, _, name in (
            alert.partition(" ") for alert in row["stored"])]
        then = [at for at, _ in stored]
        then[row["moves"]] = when(row["to"])
        assert move(row["utterance"], *stored, lang=row["lang"], kind=row["kind"],
                    slots=row["slots"], question=row.get("question")) == (then, "moved")
    finally:
        module_run.clock.move_to(_march(4, 22))


@pytest.mark.parametrize("other", [[], [(_march(5, 12), "lunch")]])
def test_a_slot_that_holds_words_of_the_template(move, other):
    then, says = move("move the event for friday move it to monday", (_march(6, 15), "dentist"),
                      *other, kind="event",
                      slots={"schedkind": "event", "name": "friday move it", "time": "monday"})
    assert says == "moved"
    assert [when.date() for when in then] == [
        _march(9, 0).date(), *(when.date() for when, _ in other)]


@pytest.mark.parametrize("lang, utterance, slots", [
    ("en-US", "move my 7:00 am alarm to 10:30 am", {"old": "7 : 00 am", "time": "10 : 30 am"}),
    ("nl-NL", "verplaats mijn wekker van 07:00 naar 10:30",
     {"old": "07 : 00", "time": "10 : 30"}),
])
def test_padatious_writes_spaces_in_a_clock_time(move, lang, utterance, slots):
    assert move(utterance, *((when, "") for when in _at("7:00", "9:00")), lang=lang,
                slots=slots) == (_at("10:30", "9:00"), "moved")


def test_an_italian_name_with_the_word_of_a_range(move):
    course, gym = (_march(5, 15), "corso dalle suore"), (_march(5, 17), "palestra")
    assert move("sposta il mio evento corso dalle suore alle 18", course, gym, lang="it-IT",
                kind="event") == ([_march(5, 18), _march(5, 17)], "moved")


def test_the_verb_of_the_request_is_no_name(move):
    """ "Change" stands in the request and in the name of the other reminder."""
    assert move("change my 7 am reminder to 8 am", (_march(5, 7), "pill"),
                (_march(5, 9), "change filter"), kind="reminder") == (_at("8:00", "9:00"), "moved")


def test_7_am_is_not_7_pm(move):
    assert move("change my 7 am alarm to 8 am", (_march(5, 19), "")) == (
        [_march(5, 19)], NONE_THERE)


@pytest.mark.parametrize("lang, utterance", [
    ("en-US", "move my alarm on monday to 8 am"),
    ("ca-ES", "canvia la alarma de dilluns a les 8"),
    ("da-DK", "flyt min alarm på mandag til klokken 8"),
    ("de-DE", "verschiebe meinen Wecker am Montag auf 8 Uhr"),
    ("es-CO", "mueve mi alarma del lunes a las 8"),
    ("es-ES", "mueve mi alarma del lunes a las 8"),
    ("fa-IR", "من دوشنبه هشدار حرکت به ساعت هشت"),
    ("fr-FR", "déplace mon alarme de lundi à 8 heures"),
    ("gl-ES", "cambia a alarma do luns ás 8"),
    ("it-IT", "sposta la sveglia di lunedì alle 8"),
    ("nb-NO", "flytt min alarm på mandag til klokken 8"),
    ("nl-NL", "verplaats mijn wekker van maandag naar 08:00"),
    ("pl-PL", "przesuń mój alarm od poniedziałku do 8 rano"),
    ("pt-BR", "mova o meu alarme de segunda-feira para as oito da manhã"),
    ("pt-PT", "muda o alarme de segunda-feira para as 8 da manhã"),
    ("ru-RU", "перенеси мой будильник с понедельника на 8 утра"),
    ("sv-SE", "flytta min alarm på måndag till klockan 8"),
])
@pytest.mark.parametrize("other", [[], [(_march(5, 9), "")]])
def test_the_word_in_front_of_a_day_is_no_name(move, lang, utterance, other):
    assert move(utterance, MONDAY, *other, lang=lang) == (
        [_march(9, 8), *(when for when, _ in other)], "moved")


TIMERS = [
    ("en-US", "change my timer from 10 to 20 minutes"),
    ("de-DE", "ändere meinen Timer von 10 auf 20 Minuten"),
    ("es-ES", "cambia mi temporizador de 10 a 20 minutos"),
    ("fr-FR", "change mon minuteur de 10 à 20 minutes"),
    ("da-DK", "ændr min timer fra 10 til 20 minutter"),
    ("sv-SE", "ändra min timer från 10 till 20 minuter"),
]


@pytest.mark.parametrize("lang, utterance", TIMERS)
def test_a_timer_has_no_clock_time(move, lang, utterance):
    assert move(utterance, (_march(4, 22, 8), "pizza"), lang=lang, kind="timer")[1] == "moved"


@pytest.mark.parametrize("utterance", [
    "move my friday alarm to 8 am", "change my friday 7 am alarm to 8 am"])
@pytest.mark.parametrize("stored, then, says", [
    ([MONDAY], [_march(9, 7)], NONE_THERE),
    ([MONDAY, FRIDAY], [_march(9, 7), _march(6, 8)], "moved"),
    ([FRIDAY, MONDAY], [_march(6, 8), _march(9, 7)], "moved"),
])
def test_a_weekly_alarm_is_named_by_the_days_on_which_it_rings(
        move, utterance, stored, then, says):
    assert move(utterance, *stored) == (then, says)


@pytest.mark.parametrize("utterance, hour, then, says", [
    ("move my event on friday at 3 to 5 pm", 15, 17, "moved"),
    ("move my event on friday at 3 to 5 pm", 3, 17, "moved"),
    ("move my event on friday at 3 am to 5 pm", 15, 15, NONE_THERE),
])
def test_an_hour_on_a_day_is_in_either_half_of_the_day(move, utterance, hour, then, says):
    assert move(utterance, (_march(6, hour), "gym"), kind="event") == ([_march(6, then)], says)


def test_a_daily_alarm_is_named_by_its_time_on_any_day(move):
    daily = ("repeat_frequency", dt.timedelta(days=1))
    assert move("move my alarm from 7 am on friday to 8 am", (_at("7:00")[0], "", daily)) == \
        (_at("8:00"), "moved")


@pytest.mark.parametrize("utterance, when", [
    ("change my alarm to 8 am", _march(5, 8)),
    ("move my next alarm to 8 am", _march(5, 8)),
    ("move my alarm to 8 am tomorrow", _march(5, 8)),
    ("move my alarm to friday at 10", _march(6, 10)),
    ("move my alarm to tomorrow", _march(5, 0)),
    ("move my alarm an hour later", _march(5, 10)),
    ("move my alarm to an hour later", _march(5, 10)),
    ("postpone my alarm for 10 minutes", _march(5, 9, 10)),
    ("move my next alarm by 10 minutes earlier", _march(5, 8, 50)),
])
def test_a_move_that_names_no_time_of_the_alarm(move, utterance, when):
    assert move(utterance, (_march(5, 9), "")) == ([when], "moved")


def test_a_day_with_no_alarm_moves_nothing(move):
    """The only alarm is today."""
    assert move("move my alarm tomorrow to 8 am", (_march(4, 23), "")) == (
        [_march(4, 23)], NONE_THERE)


@pytest.mark.xfail(strict=True, reason="OpenVoiceOS/ovos-skill-alerts#678")
@pytest.mark.parametrize("lang, utterance", [
    ("en-US", "move my alarm from 7 to 8"),
    ("kab", "err alarme ad yili ɣef tmanya deg umkan n sebɛa"),
    ("nl-NL", "verplaats mijn wekker van 7 uur naar 8 uur"),
    ("pt-BR", "mova o meu alarme das sete para as oito"),
    ("pt-PT", "muda o alarme das 7 para as 8"),
])
def test_a_new_hour_that_is_not_read(move, lang, utterance):
    assert move(utterance, *((when, "") for when in _at("7:00")), lang=lang) == \
        (_at("8:00"), "moved")


@pytest.mark.xfail(strict=True, reason="OpenVoiceOS/ovos-skill-alerts#679")
@pytest.mark.parametrize("stored, then, says", [
    (["9:00"], ["9:00"], NONE_THERE), (["7:00", "9:00"], ["8:00", "9:00"], "moved")])
def test_a_move_by_a_length_names_the_alarm_too(move, stored, then, says):
    assert move("move my 7 am alarm an hour later", *((when, "") for when in _at(*stored))) == \
        (_at(*then), says)


@pytest.mark.xfail(strict=True, reason="OpenVoiceOS/ovos-skill-alerts#678")
@pytest.mark.parametrize("lang, utterance", [
    ("en-US", "change my alarm to 8"),
    ("kab", "beddel alarme-inu ɣer tmanya"),
    ("nl-NL", "verplaats mijn alarm naar 8 uur"),
    ("pt-BR", "mude o meu alarme para as 8"),
    ("pt-BR", "mude o meu alarme para 8 horas"),
    ("pt-PT", "muda o meu alarme para as 8 horas"),
])
def test_a_new_hour_that_is_not_read_and_no_old_one(move, lang, utterance):
    assert move(utterance, (_at("7:00")[0], ""), lang=lang, slots={}) == (_at("8:00"), "moved")


@pytest.mark.xfail(strict=True, reason="OpenVoiceOS/ovos-skill-alerts#678")
def test_a_norwegian_hour_behind_a_day(move):
    assert move("flytt avtalen i morgen til klokka femten", (_at("7:00")[0], "trening"),
                lang="nb-NO", kind="event", slots={}) == (_at("15:00"), "moved")


@pytest.mark.xfail(strict=True, reason="OpenVoiceOS/ovos-skill-alerts#679")
@pytest.mark.parametrize("lang, utterance", [
    ("en-US", "change my 7 am alarm to 8 am"),
    ("cs-CZ", "přesunout alarm z 7 hodin na 8 hodin"),
    ("fi-FI", "siirrä hälytys seitsemästä kahdeksaan"),
    ("hu-HU", "tedd át a riasztást 7 óráról 8 órára"),
])
def test_a_match_with_no_slots(move, lang, utterance):
    assert move(utterance, *((when, "") for when in _at("7:00", "9:00")), lang=lang,
                slots={}) == (_at("8:00", "9:00"), "moved")


@pytest.mark.xfail(strict=True, reason="OpenVoiceOS/ovos-skill-alerts#687")
@pytest.mark.parametrize("lang, utterance", [
    ("en-US", "change the timer to 20 minutes"),
    ("en-US", "move my 10 minute timer to 20 minutes"),
    *TIMERS,
])
def test_a_timer_gets_its_new_length(move, lang, utterance):
    """The timer starts now."""
    assert move(utterance, (_march(4, 22, 10), "pizza"), lang=lang, kind="timer")[0] == \
        [_march(4, 22, 20)]


@pytest.mark.parametrize("kind, utterance, name", [
    ("reminder", "move the christmas reminder to 5 pm", "christmas planning"),
    ("reminder", "move the monday reminder to 5 pm", "monday review"),
    ("reminder", "move the morning reminder to 5 pm", "morning run"),
    ("reminder", "move the reminder for 2 pizzas to 5 pm", "order pizza"),
    ("event", "move the event for 7 to 5 pm", "dinner at 7"),
])
def test_a_time_in_a_part_of_the_name(move, kind, utterance, name):
    assert move(utterance, (_march(5, 15), name), kind=kind) == ([_march(5, 17)], "moved")


@pytest.mark.xfail(strict=True, reason="OpenVoiceOS/ovos-skill-alerts#692")
def test_a_number_in_front_of_the_new_time(move):
    assert move("move my alarm 2 to 8 am", (_march(5, 15), "")) == ([_march(5, 8)], "moved")


@pytest.mark.xfail(strict=True, reason="OpenVoiceOS/ovos-skill-alerts#709")
@pytest.mark.parametrize("lang, kind, utterance, slots, stored, then", [
    ("es-ES", "alarm", "cambia la alarma de mañana a las 7 a las 8",
     {"schedkind": "alarma", "name": "mañana", "time": "las 7 a las 8"},
     ["7:00", "9:00"], ["8:00", "9:00"]),
    ("en-US", "reminder", "move my pay the gas bill reminder at 7 to 8 am",
     {"old": "pay the gas bill", "time": "at 7 to 8 am"},
     ["7:00 pay the gas bill", "15:00 pay rent"], ["8:00", "15:00"]),
    ("en-US", "event", "move our 3 pm event to 4 pm",
     {"schedkind": "move our 3 pm event to 4 pm"},
     ["15:00 dentist", "12:00 lunch"], ["16:00", "12:00"]),
])
def test_two_times_in_one_slot(move, lang, kind, utterance, slots, stored, then):
    alerts = [(_at(clock)[0], name) for clock, _, name in (row.partition(" ") for row in stored)]
    assert move(utterance, *alerts, lang=lang, kind=kind, slots=slots) == (_at(*then), "moved")


@pytest.mark.xfail(strict=True, reason="OpenVoiceOS/ovos-skill-alerts#710")
@pytest.mark.parametrize("utterance, then", [
    ("move the first alarm to 8 am", [_march(5, 8), _march(7, 9)]),
    ("move the last alarm to 10 am", [_march(5, 7), _march(7, 10)]),
    ("move my weekday alarm to 8 am", [_march(5, 8), _march(7, 9)]),
])
def test_a_position_or_a_repeat_names_an_alarm(move, utterance, then):
    workdays = {Weekdays(day) for day in range(5)}
    assert move(utterance, (_march(5, 7), "", ("repeat_days", workdays)),
                (_march(7, 9), "", ("repeat_days", {Weekdays.SAT, Weekdays.SUN}))) == (
        then, "moved")


@pytest.mark.xfail(strict=True, reason="OpenVoiceOS/ovos-skill-alerts#712")
def test_a_name_with_a_word_left_out(move):
    assert move("move my feed the cats reminder to 5 pm", (_march(5, 12), "feed the 2 cats"),
                (_march(5, 14), "gym"), kind="reminder") == (
        [_march(5, 17), _march(5, 14)], "moved")


@pytest.mark.xfail(strict=True, reason="OpenVoiceOS/ovos-skill-alerts#701")
@pytest.mark.parametrize("lang, utterance, named, other", [
    ("pl-PL", "przesuń mój wydarzenie od sali 12 do 17:00", (_march(5, 15), "sala 12 spotkanie"),
     (_march(5, 12), "sport")),
    ("pl-PL", "przesuń mój wydarzenie od autobusu 7 do 17:00",
     (_march(5, 15), "autobus 7 podróż"), (_march(5, 7), "sport")),
    ("pt-PT", "muda o evento na sexta para as 5 da tarde", (_march(6, 15), "dentista"),
     (_march(5, 12), "ginásio")),
])
def test_another_form_of_a_word(move, lang, utterance, named, other):
    assert move(utterance, named, other, lang=lang, kind="event") == (
        [named[0].replace(hour=17), other[0]], "moved")
