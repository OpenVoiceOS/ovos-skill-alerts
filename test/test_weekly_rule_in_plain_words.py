"""A request that names its days in the plural repeats, and one with a single day does not.

The dates come from the calendar of March 2026: the 3rd is a Tuesday. The requests
are made on it at 8:00 (BEFORE) and at 13:04 (AFTER).
"""
import datetime as dt
from unittest.mock import Mock, patch

import pytest
import time_machine
from ovos_bus_client.message import Message
from test_first_ring_of_a_repeat import (  # noqa: F401
    AFTER, BEFORE, _at, _create, _rings, module_run, run)
from test_move_to_a_past_time import Run, _march

from ovos_skill_alerts.util import Weekdays

TUESDAYS = [
    ("en-US", "set an alarm at 9 am on tuesdays"),
    ("en-US", "set an alarm on tuesdays at 9 am"),
    ("en-US", "set an alarm each tuesday at 9 am"),
    ("de-DE", "stelle einen Alarm dienstags um 9:00 Uhr"),
    ("es-ES", "pon una alarma los martes a las 9:00 de la mañana"),
    ("es-ES", "pon una alarma todos los martes a las 9:00 de la mañana"),
    ("fr-FR", "mets une alarme chaque mardi à 9:00 du matin"),
    ("fr-FR", "mets une alarme tous les mardis à 9:00 du matin"),
    ("fr-FR", "mets une alarme les mardis à 9:00 du matin"),
    ("it-IT", "imposta una sveglia tutti i martedì alle 9 di mattina"),
    ("nl-NL", "zet een wekker iedere dinsdag om 9:00 in de ochtend"),
    ("pt-PT", "cria um alarme cada terça-feira às 9:00 da manhã"),
    ("pt-PT", "cria um alarme todas as terças-feiras às 9 da manhã"),
    ("pt-PT", "cria um alarme todas as terças às 9 da manhã"),
    ("pt-PT", "cria um alarme às terças às 9 da manhã"),
    # the singular repeats too: https://ciberduvidas.iscte-iul.pt/consultorio/perguntas/as-segundas-feiras/31385
    ("pt-PT", "cria um alarme à terça às 9 da manhã"),
    ("sv-SE", "ställ ett alarm varje tisdag klockan 9:00 på morgonen"),
]


@pytest.fixture
def own_run(tmp_path):
    with time_machine.travel(BEFORE, tick=False) as clock:
        run = Run(tmp_path, clock)
        yield run
        run.skill.shutdown()
        run.service.shutdown()


CHRONOLOGIA = "https://github.com/TigreGotico/chronologia/issues/2646"


@pytest.mark.parametrize("now, days", [(BEFORE, (3, 10, 17)), (AFTER, (10, 17, 24))])
@pytest.mark.parametrize("lang, utterance", TUESDAYS)
def test_one_day(run, lang, utterance, now, days):
    alert = _create(run, now, utterance, lang)
    assert set(alert.repeat_days) == {Weekdays.TUE}
    assert _rings(alert) == _at(9, *days)


@pytest.mark.parametrize("lang, utterance", TUESDAYS)
def test_the_scheduler_rings_each_week(own_run, lang, utterance):
    run = own_run
    _create(run, AFTER, utterance, lang)
    run.schedules(1)
    assert run.rings_by(_march(10, 8, 59)) == 0
    for count, day in enumerate((10, 17, 24), 1):
        assert run.rings_by(_march(day, 9, 0, 1)) == count
        assert run.rings_by(_march(day + 6, 9, 0, 1)) == count


@pytest.mark.parametrize("lang, utterance", [
    ("en-US", "set an alarm on mondays and thursdays at 9 am"),
    ("de-DE", "stelle einen Alarm montags und donnerstags um 9:00 Uhr"),
    ("es-ES", "pon una alarma los lunes y jueves a las 9:00 de la mañana"),
    ("es-ES", "pon una alarma todos los lunes y jueves a las 9:00 de la mañana"),
    ("fr-FR", "mets une alarme tous les lundis et jeudis à 9:00 du matin"),
    ("it-IT", "imposta una sveglia tutti i lunedì e giovedì alle 9 di mattina"),
    ("pt-PT", "cria um alarme às segundas e quintas às 9 da manhã"),
])
def test_two_days(run, lang, utterance):
    assert _rings(_create(run, AFTER, utterance, lang)) == _at(9, 5, 9, 12)


@pytest.mark.parametrize("lang, utterance", [
    ("en-US", "set an alarm each saturday and sunday at 9 am"),
    ("de-DE", "stelle einen Alarm samstags und sonntags um 9:00 Uhr"),
    ("es-ES", "pon una alarma los sábados y domingos a las 9:00 de la mañana"),
    ("fr-FR", "mets une alarme chaque samedi et dimanche à 9:00 du matin"),
    ("nl-NL", "zet een wekker iedere zaterdag en zondag om 9:00 in de ochtend"),
    ("pt-PT", "cria um alarme cada sábado e domingo às 9 da manhã"),
])
def test_the_first_of_two_days_is_not_lost(run, lang, utterance):
    assert _rings(_create(run, AFTER, utterance, lang)) == _at(9, 7, 8, 14)


def test_an_open_half_of_the_day_is_read_on_the_repeat_day(run):
    alert = _create(run, AFTER, "me lembre de pagar o aluguel toda terça às dez e meia",
                    "pt-BR", "reminder")
    assert _rings(alert) == _at(10, 10, 17, 24, minute=30)


@pytest.mark.parametrize("lang, utterance, name", [
    ("en-US", "remind me on sundays at 6 pm to call mum", "remind call mum"),
    ("en-US", "remind me to call mum on sundays at 6 pm", "remind call mum"),
    ("de-DE", "erinnere mich sonntags um 18:00 Uhr Mama anzurufen", "erinnere uhr mama anzurufen"),
    ("es-ES", "recuérdame llamar a mamá los domingos a las 18:00", "recuérdame llamar mamá"),
    ("fr-FR", "rappelle-moi tous les dimanches à 18:00 d'appeler maman", "rappelle-moi"),
    ("it-IT", "ricordami tutti i lunedì alle 18:00 di chiamare mamma", "ricordami chiamare mamma"),
    ("pt-PT", "lembra-me aos domingos às 18:00 de ligar à mãe", "lembra ligar à mãe"),
])
def test_a_reminder_keeps_its_text(run, lang, utterance, name):
    alert = _create(run, AFTER, utterance, lang, "reminder")
    assert _rings(alert) == _at(18, *((9, 16, 23) if lang == "it-IT" else (8, 15, 22)))
    assert alert.alert_name == name


@pytest.mark.parametrize("utterance", [
    "set an alarm every tuesday at 9 am until june",
    "set an alarm on tuesdays at 9 am until june",
    "set an alarm on tuesdays at 9 am until march 20",
])
def test_a_rule_with_an_end(run, utterance):
    alert = _create(run, AFTER, utterance)
    assert set(alert.repeat_days) == {Weekdays.TUE}
    assert _rings(alert, 2) == _at(9, 10, 17)


@pytest.mark.xfail(strict=True, reason="a repeat drops the end that the words give (#627)")
def test_the_end_of_a_rule_is_kept(run):
    alert = _create(run, AFTER, "set an alarm on tuesdays at 9 am until march 20")
    assert alert.until.date() == dt.date(2026, 3, 20)


@pytest.mark.parametrize("lang, kind, utterance, day", [
    # (day of March, hour, minute) of the only ring
    ("en-US", "alarm", "set an alarm on tuesday at 9 am", (10, 9, 0)),
    ("en-US", "alarm", "set an alarm next tuesday at 9 am", (10, 9, 0)),
    ("de-DE", "alarm", "stelle einen Alarm am Dienstag um 9:00 Uhr", (10, 9, 0)),
    ("es-ES", "alarm", "pon una alarma el martes a las 9:00 de la mañana", (10, 9, 0)),
    ("fr-FR", "alarm", "mets une alarme mardi à 9:00 du matin", (10, 9, 0)),
    # open: Larousse and Grevisse give this singular both senses
    ("fr-FR", "alarm", "mets une alarme le mardi à 9:00 du matin", (10, 9, 0)),
    ("fr-FR", "alarm", "mets une alarme le mardi 10 mars à 9:00 du matin", (10, 9, 0)),
    ("it-IT", "alarm", "imposta una sveglia martedì alle 9 di mattina", (10, 9, 0)),
    ("nl-NL", "alarm", "zet een wekker op dinsdag om 9:00 in de ochtend", (10, 9, 0)),
    ("pt-PT", "alarm", "cria um alarme na terça às 9 da manhã", (10, 9, 0)),
    ("pt-PT", "alarm", "cria um alarme na terça-feira às 9 da manhã", (10, 9, 0)),
    ("sv-SE", "alarm", "ställ ett alarm på tisdag klockan 9:00 på morgonen", (10, 9, 0)),
    # the day is one of the thing
    ("en-US", "reminder", "remind me tomorrow at 9 am that the shop is closed on sundays", (4, 9, 0)),
    ("en-US", "reminder", "remind me at 9 pm that the shop is closed on sundays", (3, 21, 0)),
    ("en-US", "reminder", "remind me that the shop is closed on sundays at 9 am", (4, 9, 0)),
    ("en-US", "reminder", "remind me in 2 hours that we close on fridays", (3, 15, 4)),
    ("en-US", "reminder", "remind me on friday at 6 pm that we close on sundays", (6, 18, 0)),
    ("en-US", "reminder", "remind me of the tuesdays meeting at 9 am", (4, 9, 0)),
    ("en-US", "reminder", "remind me of the tuesday meeting at 9 am", (10, 9, 0)),
    ("en-US", "event", "add an event called taco tuesdays tomorrow at 6 pm", (4, 18, 0)),
    ("de-DE", "reminder", "erinnere mich morgen um 9:00 Uhr dass der Laden sonntags zu ist", (4, 9, 0)),
    ("de-DE", "reminder", "erinnere mich dass der Laden sonntags zu ist um 18:00 Uhr", (3, 18, 0)),
    ("es-ES", "reminder", "recuérdame a las 18:00 que la tienda cierra los domingos", (3, 18, 0)),
    ("es-ES", "reminder", "recuérdame que la tienda cierra los domingos a las 18:00", (3, 18, 0)),
    ("fr-FR", "reminder", "rappelle-moi que le magasin est fermé les dimanches à 18:00", (3, 18, 0)),
    ("fr-FR", "reminder", "rappelle-moi dans 2 heures que nous fermons les vendredis", (3, 15, 4)),
    ("it-IT", "reminder", "ricordami alle 18:00 che il negozio chiude tutti i venerdì", (3, 18, 0)),
    ("nl-NL", "reminder", "herinner me om 18:00 dat de winkel iedere zondag dicht is", (3, 18, 0)),
    ("pt-PT", "reminder", "lembra-me que a loja fecha aos domingos às 18:00", (3, 18, 0)),
    ("pt-PT", "reminder", "lembra-me às 18:00 de ir à segunda loja", (3, 18, 0)),
])
def test_one_ring(own_run, lang, kind, utterance, day):
    run = own_run
    alert = _create(run, AFTER, utterance, lang, kind)
    assert not alert.has_repeat
    assert _rings(alert, 1) == [day]
    run.schedules(1)
    assert run.rings_by(AFTER) == 0
    assert run.rings_by(_march(*day, 1)) == 1
    assert run.rings_by(_march(31, 23)) == 1


@pytest.mark.parametrize("lang, utterance", [
    ("it-IT", "ricordami che il negozio chiude tutti i venerdì alle 18:00"),
    ("nl-NL", "herinner me eraan dat de winkel iedere zondag dicht is om 18:00"),
])
def test_a_day_in_a_clause_is_no_repeat(run, lang, utterance):
    assert not _create(run, AFTER, utterance, lang, "reminder").has_repeat


@pytest.mark.parametrize("lang, utterance, said", [
    ("en-US", "set an alarm on tuesdays at 9 am", "Tuesday"),
    ("de-DE", "stelle einen Alarm dienstags um 9:00 Uhr", "dienstag"),
    ("es-ES", "pon una alarma los martes a las 9:00 de la mañana", "Martes"),
    ("fr-FR", "mets une alarme tous les mardis à 9:00 du matin", "Mardi"),
    ("it-IT", "imposta una sveglia tutti i martedì alle 9 di mattina", "Martedì"),
    ("nl-NL", "zet een wekker iedere dinsdag om 9:00 in de ochtend", "dinsdag"),
    ("pt-PT", "cria um alarme à terça às 9 da manhã", "Terça-feira"),
    ("sv-SE", "ställ ett alarm varje tisdag klockan 9:00 på morgonen", "tisdag"),
])
def test_the_answer_says_the_repeat(run, lang, utterance, said):
    run.clock.move_to(AFTER)
    with patch.multiple(run.skill, speak=Mock(), _display_alert=Mock(),
                        _update_homescreen=Mock()):
        run.skill.handle_create_alarm(Message(
            "create_alarm.intent", {"utterance": utterance, "lang": lang}, {"lang": lang}))
        dialog = run.skill.speak.call_args[0][0]
    assert said.lower() in dialog.lower()


@pytest.mark.parametrize("lang, utterance, days", [
    pytest.param(*row, marks=pytest.mark.xfail(strict=True, reason=CHRONOLOGIA)) for row in [
        ("de-DE", "stelle einen Alarm an jedem Dienstag um 9:00 Uhr", (10, 17, 24)),
        ("nl-NL", "zet een wekker op dinsdagen om 9:00 in de ochtend", (10, 17, 24)),
        ("nl-NL", "zet een wekker dinsdags om 9:00 in de ochtend", (10, 17, 24)),
        ("it-IT", "imposta una sveglia tutti i sabati alle 9 di mattina", (7, 14, 21)),
        ("it-IT", "imposta una sveglia tutte le domeniche alle 9 di mattina", (8, 15, 22)),
        ("sv-SE", "ställ ett alarm på tisdagar klockan 9:00 på morgonen", (10, 17, 24)),
        ("en-US", "set an alarm on tuesdays and on thursdays at 9 am", (5, 10, 12)),
        ("fr-FR", "mets une alarme chaque lundi et chaque jeudi à 9:00 du matin", (5, 9, 12)),
        ("es-ES", "pon una alarma todos los lunes y los jueves a las 9:00 de la mañana",
         (5, 9, 12)),
        ("pt-PT", "cria um alarme às terças e às quintas às 9 da manhã", (5, 10, 12)),
    ]])
def test_rules_that_chronologia_does_not_read(run, lang, utterance, days):
    assert _rings(_create(run, AFTER, utterance, lang)) == _at(9, *days)


@pytest.mark.xfail(strict=True, reason=CHRONOLOGIA)
def test_an_ordinal_before_a_noun_is_no_day(run):
    alert = _create(run, AFTER, "lembra-me de ligar à quinta pessoa às 18:00", "pt-PT", "reminder")
    assert not alert.has_repeat
