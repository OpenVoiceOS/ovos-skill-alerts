"""The words for each day, weekdays and weekends give an alarm its repeat days.

The real skill, its storage and its scheduler run together, at Wednesday 4 March
2026, 10:00.
"""
import datetime as dt
from unittest.mock import Mock, patch

import pytest
import time_machine
from ovos_bus_client.message import Message
from ovos_config.locale import get_default_tz
from test_move_to_a_past_time import Run

from ovos_skill_alerts.util import EVERYDAY, WEEKDAYS, WEEKENDS

ONCE = set()


@pytest.fixture(scope="module")
def run(tmp_path_factory):
    now = dt.datetime(2026, 3, 4, 10, tzinfo=get_default_tz())
    with time_machine.travel(now, tick=False) as clock:
        run = Run(tmp_path_factory.mktemp("skill"), clock)
        yield run
        run.skill.shutdown()
        run.skill.default_shutdown()
        run.service.shutdown()


def _alert(run, lang, utterance, kind="alarm"):
    """The alert that the request makes."""
    with patch.multiple(run.skill, speak_dialog=Mock(), ask_for_prenotification=Mock(),
                        _display_alert=Mock(), _update_homescreen=Mock()):
        getattr(run.skill, f"handle_create_{kind}")(Message(
            f"create_{kind}.intent", {"utterance": utterance, "lang": lang}, {"lang": lang}))
    alert, = run.manager.pending_alerts.values()
    run.manager.rm_alert(alert.ident)
    return alert


def _create(run, lang, utterance, kind="alarm"):
    """The repeat days and the name of the alert that the request makes."""
    alert = _alert(run, lang, utterance, kind)
    return set(alert.repeat_days or []), alert.alert_name


@pytest.mark.parametrize("lang, utterance", [
    ("ca-ES", "posa una alarma diària a les 7:00"),
    ("ca-ES", "posa un recordatori diari a les 7:00"),
    ("cs-CZ", "nastav denní budík na 7:00"),
    ("cs-CZ", "nastav každodenní budík na 7:00"),
    ("da-DK", "sæt en daglig alarm klokken 7:00"),
    ("da-DK", "sæt den daglige alarm klokken 7:00"),
    ("da-DK", "sæt en alarm dagligt klokken 7:00"),
    ("de-DE", "stelle einen täglichen Wecker um 7:00 Uhr"),
    ("en-US", "set a daily alarm at 7:00"),
    ("es-CO", "pon una alarma diaria a las 7:00"),
    ("es-ES", "pon una alarma diaria a las 7:00"),
    ("es-ES", "pon un recordatorio diario a las 7:00"),
    ("eu-ES", "jarri eguneroko alarma 7:00etan"),
    ("fa-IR", "یک هشدار روزانه برای ساعت 7:00 بگذار"),
    ("fi-FI", "aseta päivittäinen herätys kello 7:00"),
    ("fr-FR", "mets une alarme quotidienne à 7:00"),
    ("fr-FR", "mets une alarme journalière à 7:00"),
    ("gl-ES", "pon unha alarma diaria ás 7:00"),
    ("gl-ES", "pon un recordatorio diario ás 7:00"),
    ("hu-HU", "állíts be napi ébresztőt 7:00-ra"),
    ("it-IT", "imposta una sveglia giornaliera alle 7:00"),
    ("it-IT", "imposta un allarme quotidiano alle 7:00"),
    ("nb-NO", "sett en daglig alarm klokken 7:00"),
    ("nb-NO", "sett den daglige alarmen klokken 7:00"),
    ("nl-NL", "zet een dagelijkse wekker om 7:00"),
    ("pl-PL", "ustaw codzienny alarm na 7:00"),
    ("pl-PL", "ustaw codzienne przypomnienie na 7:00"),
    ("pl-PL", "ustaw alarm każdego dnia na 7:00"),
    ("pt-BR", "coloque um alarme diário às 7:00"),
    ("pt-PT", "põe um alarme diário às 7:00"),
    ("pt-PT", "cria uma notificação diária às 7:00"),
    ("ru-RU", "поставь ежедневный будильник на 7:00"),
    ("ru-RU", "поставь ежедневное напоминание на 7:00"),
    ("sv-FI", "ställ ett dagligt alarm klockan 7:00"),
    ("sv-SE", "ställ ett dagligt alarm klockan 7:00"),
    ("sv-SE", "ställ en daglig väckning klockan 7:00"),
])
def test_a_daily_alarm_rings_each_day(run, lang, utterance):
    assert _create(run, lang, utterance)[0] == set(EVERYDAY)


@pytest.mark.parametrize("lang, utterance, days", [
    ("da-DK", "sæt en alarm hver hverdag klokken 7:00", WEEKDAYS),
    ("nb-NO", "sett en alarm hver hverdag klokken 7:00", WEEKDAYS),
    ("sv-SE", "ställ ett alarm varje vardag klockan 7:00", WEEKDAYS),
    ("eu-ES", "jarri alarma astegunetan 7:00etan", WEEKDAYS),
    ("es-ES", "pon una alarma en día laborable a las 7:00", WEEKDAYS),
    ("es-CO", "pon una alarma en día laborable a las 7:00", WEEKDAYS),
    ("es-ES", "pon una alarma de día laborable a las 7:00", WEEKDAYS),
    ("gl-ES", "pon unha alarma cada día laborable ás 7:00", WEEKDAYS),
    ("da-DK", "sæt en alarm i weekenderne klokken 7:00", WEEKENDS),
    ("eu-ES", "jarri alarma asteburuetan 7:00etan", WEEKENDS),
    ("fi-FI", "aseta herätys viikonloppuisin kello 7:00", WEEKENDS),
])
def test_an_alarm_on_weekdays_or_weekends(run, lang, utterance, days):
    assert _create(run, lang, utterance)[0] == set(days)


@pytest.mark.parametrize("lang, utterance, kind, word", [
    # a newspaper, a diary, a hotel bill
    ("es-ES", "recuérdame comprar el diario a las 7:00", "reminder", "diario"),
    ("es-ES", "pon una alarma llamada diario de Ana a las 7:00", "alarm", "diario"),
    ("ca-ES", "recorda'm comprar el diari a les 7:00", "reminder", "diari"),
    ("gl-ES", "lémbrame mercar o diario ás 7:00", "reminder", "diario"),
    ("it-IT", "ricordami di comprare il fatto quotidiano alle 7:00", "reminder", "quotidiano"),
    ("pt-BR", "me lembre de escrever no diário às 21:00", "reminder", "diário"),
    ("pt-BR", "me lembre de pagar a diária do hotel às 7:00", "reminder", "diária"),
    ("ru-RU", "напомни купить ежедневную газету в 7:00", "reminder", "ежедневную газету"),
    ("cs-CZ", "připomeň mi denní tisk v 7:00", "reminder", "denní tisk"),
    # a daily meeting
    ("es-ES", "pon una alarma llamada reunión diaria a las 7:00", "alarm", "reunión diaria"),
    ("fr-FR", "mets une alarme appelée réunion quotidienne à 7:00", "alarm", "réunion quotidienne"),
    ("it-IT", "imposta una sveglia chiamata riunione giornaliera alle 7:00", "alarm",
     "riunione giornaliera"),
    ("nl-NL", "zet een wekker genaamd dagelijkse vergadering om 7:00", "alarm",
     "dagelijkse vergadering"),
    ("sv-SE", "påminn mig om det dagliga mötet klockan 7:00", "reminder", "dagliga mötet"),
    # one day, not each of its kind
    ("gl-ES", "lémbrame a reunión o próximo día laborable ás 7:00", "reminder", "laborable"),
    ("gl-ES", "lémbrame que mañá é día laborable ás 7:00", "reminder", "laborable"),
    ("da-DK", "mind mig om weekenderne i sommerhuset klokken 7:00", "reminder", "weekenderne"),
    # a longer word
    ("da-DK", "mind mig om dagligstuen klokken 7:00", "reminder", "dagligstuen"),
    ("sv-SE", "ställ in ett alarm som heter vardagsrum klockan 7:00", "alarm", "vardagsrum"),
])
def test_a_word_of_the_name_is_no_repeat(run, lang, utterance, kind, word):
    days, name = _create(run, lang, utterance, kind)
    assert days == ONCE
    assert word in name


@pytest.mark.parametrize("lang, utterance, adjective", [
    ("ca-ES", "recorda'm apagar l'alarma diària demà a les 7:00", "diària"),
    ("cs-CZ", "připomeň mi zítra v 7:00 vypnout denní budík", "denní"),
    ("da-DK", "mind mig om at slukke den daglige alarm i morgen klokken 7:00", "daglige"),
    ("es-CO", "recuérdame quitar la alarma diaria mañana a las 7:00", "diaria"),
    ("es-ES", "recuérdame quitar la alarma diaria mañana a las 7:00", "diaria"),
    ("eu-ES", "gogorarazi eguneroko alarma kentzea bihar 7:00etan", "eguneroko"),
    ("fi-FI", "muistuta minua sammuttamaan päivittäinen herätys huomenna kello 7:00",
     "päivittäinen"),
    ("fr-FR", "rappelle-moi d'éteindre l'alarme quotidienne demain à 7:00", "quotidienne"),
    ("gl-ES", "lémbrame apagar a alarma diaria mañá ás 7:00", "diaria"),
    ("it-IT", "ricordami di spegnere la sveglia giornaliera domani alle 7:00", "giornaliera"),
    ("nb-NO", "minn meg på å slå av den daglige alarmen i morgen klokken 7:00", "daglige"),
    ("nl-NL", "herinner me eraan de dagelijkse wekker morgen om 7:00 uit te zetten", "dagelijkse"),
    ("pl-PL", "przypomnij mi usunąć codzienne przypomnienie jutro o 7:00", "codzienne"),
    ("pt-BR", "me lembre de desligar o alarme diário amanhã às 7:00", "diário"),
    ("pt-PT", "lembra-me de desligar os alarmes diários amanhã às 7:00", "diários"),
    ("ru-RU", "напомни выключить ежедневный будильник завтра в 7:00", "ежедневный"),
    ("sv-FI", "påminn mig om att stänga av det dagliga larmet i morgon klockan 7:00", "dagliga"),
    ("sv-SE", "påminn mig om att stänga av det dagliga larmet i morgon klockan 7:00", "dagliga"),
    ("es-ES", "recuérdame borrar el recordatorio diario mañana a las 7:00", "diario"),
])
def test_an_adjective_beside_one_day_is_no_repeat(run, lang, utterance, adjective):
    alert = _alert(run, lang, utterance, "reminder")
    assert set(alert.repeat_days or []) == ONCE
    assert (alert.expiration.date(), alert.expiration.hour) == (dt.date(2026, 3, 5), 7)
    assert adjective in alert.alert_name


@pytest.mark.parametrize("lang, utterance, kind", [
    ("en-US", "wake me up every day from tomorrow at 7:00", "alarm"),
    ("es-ES", "pon una alarma cada día a partir de mañana a las 7:00", "alarm"),
    ("en-US", "set a daily alarm for tomorrow at 7:00", "alarm"),
    ("en-US", "set a daily alarm from tomorrow at 7:00", "alarm"),
    ("en-US", "set a daily alarm at 7:00 starting on monday", "alarm"),
    ("en-US", "starting tomorrow set a daily alarm at 7:00", "alarm"),
    ("de-DE", "stelle einen täglichen Wecker ab morgen um 7:00 Uhr", "alarm"),
    ("hu-HU", "állíts be napi ébresztőt holnap 7:00-ra", "alarm"),
    ("pl-PL", "ustaw codzienny alarm na jutro na 7:00", "alarm"),
    ("pt-PT", "põe um alarme diário a partir de amanhã às 7:00", "alarm"),
    ("en-US", "set a daily alarm at 7:00 until friday", "alarm"),
    ("es-ES", "pon una alarma diaria a partir de mañana a las 7:00", "alarm"),
    ("es-ES", "pon una alarma diaria a las 7:00 hasta el viernes", "alarm"),
    ("en-US", "set a daily alarm at 7:00 in the morning", "alarm"),
    ("es-ES", "pon una alarma diaria a las 7:00 de la mañana", "alarm"),
])
def test_a_repeat_with_a_day_or_a_part_of_the_day(run, lang, utterance, kind):
    assert _create(run, lang, utterance, kind)[0] == set(EVERYDAY)


@pytest.mark.parametrize("lang, utterance", [
    ("en-US", "set a daily reminder to take my pills at 9 am starting tomorrow"),
    ("en-US", "set a daily reminder at 9 am to read today's news"),
    ("en-US", "set a daily reminder at 9 pm to review today"),
    ("de-DE", "stelle eine tägliche Erinnerung um 21 Uhr, die Termine von morgen zu prüfen"),
    ("cs-CZ", "nastav každodenní připomínku zítra v 7:00"),
    ("de-DE", "erstelle eine tägliche Medikamentenerinnerung ab morgen um 9:00 Uhr"),
    ("en-US", "set a daily alert to take my pills starting tomorrow at 9 am"),
    ("es-ES", "pon un recordatorio diario a las 9:00 a partir de mañana"),
    ("fr-FR", "mets un rappel de médicament quotidien à partir de demain à 9:00"),
    ("hu-HU", "állíts be napi emlékeztetőt holnap 9:00-ra"),
    ("it-IT", "crea un promemoria pillola giornaliero da domani alle 9:00"),
    ("pt-PT", "cria um lembrete diário às 21:00 para ver a agenda de amanhã"),
    ("pt-PT", "cria um lembrete de medicação diário a partir de amanhã às 9:00"),
    ("it-IT", "imposta un promemoria giornaliero alle 9:00 fino a venerdì"),
    ("pt-PT", "cria um lembrete diário às 9:00 até sexta-feira"),
])
def test_a_daily_reminder_with_a_day_in_the_request(run, lang, utterance):
    assert _create(run, lang, utterance, "reminder")[0] == set(EVERYDAY)


@pytest.mark.xfail(strict=True, reason="a daily alert with a day rings once (#614)")
@pytest.mark.parametrize("lang, utterance, kind", [
    ("fr-FR", "mets un rappel journalier à 9:00 à partir de demain", "reminder"),
    ("nl-NL", "zet een dagelijkse herinnering vanaf morgen om 9:00", "reminder"),
    ("fr-FR", "mets une alarme quotidienne à partir de demain à 7:00", "alarm"),
    ("it-IT", "imposta una sveglia giornaliera da domani alle 7:00", "alarm"),
    ("nl-NL", "zet een dagelijkse wekker vanaf morgen om 7:00", "alarm"),
])
def test_a_daily_alert_with_a_day_that_rings_once(run, lang, utterance, kind):
    assert _create(run, lang, utterance, kind)[0] == set(EVERYDAY)


@pytest.mark.parametrize("lang, utterance, days, hour", [
    ("ca-ES", "posa una alarma diària els caps de setmana a les 11:00", WEEKENDS, 11),
    ("es-ES", "pon una alarma diaria los fines de semana a las 11:00", WEEKENDS, 11),
    ("es-ES", "pon una alarma diaria los días laborables a las 7:00 de la mañana", WEEKDAYS, 7),
    ("es-ES", "pon una alarma diaria cada lunes y miércoles a las 11:00", {0, 2}, 11),
    ("es-ES", "pon una alarma diaria los lunes y miércoles a las 9:00 de la mañana", {0, 2}, 9),
    ("es-ES", "recuérdame los días laborables a las 11:00 leer el aviso diario", WEEKDAYS, 11),
    ("fr-FR", "mets une alarme quotidienne le week-end à 11:00", WEEKENDS, 11),
    ("fr-FR", "mets une alarme quotidienne tous les mardis à 9:00 du matin", {1}, 9),
    ("it-IT", "imposta una sveglia giornaliera nei giorni feriali alle 11:00", WEEKDAYS, 11),
    ("nl-NL", "zet een dagelijkse wekker in het weekend om 11:00", WEEKENDS, 11),
    ("pt-BR", "coloque um alarme diário nos fins de semana às 11:00", WEEKENDS, 11),
    ("pt-BR", "coloque um alarme diário nos dias úteis às 11:00", WEEKDAYS, 11),
    ("sv-SE", "ställ ett dagligt alarm på vardagar klockan 11:00", WEEKDAYS, 11),
])
def test_the_named_days_come_before_a_daily_phrase(run, lang, utterance, days, hour):
    alert = _alert(run, lang, utterance, "reminder" if "recuérdame" in utterance else "alarm")
    assert set(alert.repeat_days) == set(days)
    assert alert.expiration.hour == hour


def test_a_fixed_interval_comes_before_a_daily_phrase(run):
    alert = _alert(run, "es-ES", "recuérdame cada 8 horas revisar los avisos diarios", "reminder")
    assert alert.repeat_frequency == dt.timedelta(hours=8) and not alert.repeat_days


@pytest.mark.parametrize("lang, utterance, kind", [
    ("es-ES", "recuérdame a las 9:00 apagar la alarma diaria", "reminder"),
    ("es-ES", "recuérdame leer el aviso diario a las 7:00", "reminder"),
    ("es-ES", "recuérdame a medianoche apagar la alarma diaria", "reminder"),
    ("fr-FR", "rappelle-moi à 9:00 d'éteindre l'alarme quotidienne", "reminder"),
    ("it-IT", "ricordami alle 9:00 di spegnere la sveglia giornaliera", "reminder"),
    ("nl-NL", "herinner me om 9:00 de dagelijkse wekker uit te zetten", "reminder"),
    ("pt-BR", "me lembre às 9:00 de desligar o alarme diário", "reminder"),
    ("sv-SE", "påminn mig klockan 9:00 att stänga av det dagliga larmet", "reminder"),
    ("es-ES", "pon una alarma a las 9:00 para apagar la alarma diaria", "alarm"),
    ("es-ES", "pon una alarma llamada aviso diario a las 9:00", "alarm"),
    ("fr-FR", "mets une alarme appelée alerte quotidienne à 9:00", "alarm"),
    ("es-ES", "añade un evento llamado aviso diario a las 9:00", "event"),
    ("es-ES", "recuérdame a las 9:00 borrar el recordatorio diario", "reminder"),
    ("es-ES", "recuérdame a las 21:00 crear un recordatorio diario", "reminder"),
    ("es-ES", "recuérdame a las 21:00 revisar los recordatorios diarios", "reminder"),
    ("es-ES", "recuérdame a las 9:00 cambiar el recordatorio diario de las pastillas", "reminder"),
    ("es-ES", "crea un recordatorio a las 9:00 para borrar el recordatorio diario", "reminder"),
    ("es-ES", "pon un recordatorio para revisar el recordatorio diario a las 9:00", "reminder"),
    ("es-ES", "pon un recordatorio llamado recordatorio diario a las 9:00", "reminder"),
    ("es-ES", "recuérdame en la reunión de las 9:00 hablar del recordatorio diario", "reminder"),
    ("es-ES", "añade una reunión sobre la alarma diaria a las 9:00", "event"),
    ("es-ES", "agenda a las 9:00 revisar las alarmas diarias", "event"),
    ("es-ES", "apunta en la agenda revisar la alerta diaria a las 9:00", "event"),
    ("es-ES", "crea una reunión llamada aviso diario a las 9:00", "event"),
    ("es-ES", "avísame a las 9:00 para apagar la alarma diaria", "alarm"),
    ("es-ES", "suena a las 9:00 para el aviso diario", "alarm"),
    ("es-CO", "recuérdame a las 9:00 borrar el recordatorio diario", "reminder"),
    ("ca-ES", "recorda'm a les 9:00 esborrar el recordatori diari", "reminder"),
    ("fr-FR", "rappelle-moi à 9:00 de supprimer le rappel journalier", "reminder"),
    ("fr-FR", "rappelle-moi à 9:00 de vérifier les rappels quotidiens", "reminder"),
    ("fr-FR", "réveille-moi à 9:00 pour vérifier l'alerte quotidienne", "alarm"),
    ("fr-FR", "réveille-moi à 9:00 pour couper l'alarme quotidienne", "alarm"),
    ("fr-FR", "ajoute à mon agenda vérifier l'alarme quotidienne à 9:00", "event"),
    ("it-IT", "ricordami alle 9:00 di cancellare il promemoria quotidiano", "reminder"),
    ("it-IT", "ricordami alle 9:00 di controllare i promemoria giornalieri", "reminder"),
    ("it-IT", "svegliami alle 9:00 per controllare l'avviso quotidiano", "alarm"),
    ("it-IT", "svegliami alle 9:00 per spegnere la sveglia giornaliera", "alarm"),
    ("it-IT", "aggiungi una riunione sulla notifica giornaliera alle 9:00", "event"),
    ("nl-NL", "herinner me om 9:00 de dagelijkse herinnering te wissen", "reminder"),
    ("nl-NL", "herinner me om 9:00 aan de dagelijkse herinneringen", "reminder"),
    ("nl-NL", "maak me om 9:00 wakker om de dagelijkse wekker uit te zetten", "alarm"),
    ("nl-NL", "plan een vergadering over de dagelijkse melding om 9:00", "event"),
    ("nl-NL", "zet in mijn agenda om 9:00 de dagelijkse melding controleren", "event"),
    ("pt-PT", "lembra-me às 9:00 de apagar os lembretes diários", "reminder"),
    ("pt-PT", "marca uma reunião sobre a notificação diária às 9:00", "event"),
    ("pt-BR", "me lembre às 9:00 de apagar o lembrete diário", "reminder"),
    ("pt-BR", "me lembre de ver os lembretes diários às 9:00", "reminder"),
    ("pt-BR", "marque uma reunião sobre o alerta diário às 9:00", "event"),
    ("pt-BR", "agende às 9:00 revisar o alarme diário", "event"),
    ("sv-SE", "lägg in ett möte om det dagliga larmet klockan 9:00", "event"),
    ("da-DK", "mind mig klokken 9:00 om at slette den daglige påmindelse", "reminder"),
    ("da-DK", "mind mig klokken 9:00 om de daglige påmindelser", "reminder"),
    ("da-DK", "væk mig klokken 9:00 for at slukke den daglige alarm", "alarm"),
    ("da-DK", "opret et møde om den daglige alarm klokken 9:00", "event"),
    ("nb-NO", "minn meg klokken 9:00 på de daglige påminnelser", "reminder"),
    ("nb-NO", "vekk meg klokken 9:00 for å slå av den daglige alarmen", "alarm"),
    ("pl-PL", "przypomnij mi o 9:00 usunąć codzienne przypomnienie", "reminder"),
    ("pl-PL", "dodaj spotkanie o 9:00 w sprawie codziennego alarmu", "event"),
    ("cs-CZ", "vzbuď mě v 9:00 vypnout denní budík", "alarm"),
    ("ru-RU", "напомни в 9:00 удалить ежедневное напоминание", "reminder"),
    ("fi-FI", "muistuta minua kello 9:00 poistamaan päivittäinen muistutus", "reminder"),
    ("gl-ES", "engade unha reunión sobre a alarma diaria ás 9:00", "event"),
    ("eu-ES", "gogorarazi 9:00etan eguneroko gogorarazpen ezabatzea", "reminder"),
    ("es-ES", "despiértame a las 9:00 para la alarma diaria", "alarm"),
    ("es-ES", "pon una alarma a las 9:00 para la alarma diaria", "alarm"),
    # the phrase stands first, and another task is behind it
    ("es-ES", "la alarma diaria hay que apagarla a las 9:00, recuérdamelo", "reminder"),
    ("ca-ES", "l'alarma diària s'ha d'apagar a les 9:00", "reminder"),
    ("gl-ES", "a alarma diaria hai que apagala ás 9:00", "reminder"),
    ("pt-BR", "o alarme diário precisa ser desligado às 9:00", "reminder"),
    ("pt-PT", "a notificação diária tem de ser desligada às 9:00", "reminder"),
    ("fr-FR", "l'alarme quotidienne doit être coupée à 9:00", "reminder"),
    ("it-IT", "la sveglia giornaliera va spenta alle 9:00", "reminder"),
    ("nl-NL", "de dagelijkse wekker uitzetten om 9:00", "reminder"),
    ("nl-NL", "de dagelijkse wekker moet om 9:00 uit", "reminder"),
    ("sv-SE", "det dagliga larmet ska stängas av klockan 9:00", "reminder"),
    ("sv-FI", "det dagliga larmet ska stängas av klockan 9:00", "reminder"),
    ("da-DK", "den daglige alarm skal slukkes klokken 9:00", "reminder"),
    ("nb-NO", "den daglige alarmen må slås av klokken 9:00", "reminder"),
    ("pl-PL", "codzienne przypomnienie trzeba usunąć o 9:00", "reminder"),
    ("cs-CZ", "denní budík vypnout v 9:00", "reminder"),
    ("ru-RU", "ежедневный будильник надо выключить в 9:00", "reminder"),
    ("fi-FI", "päivittäinen herätys pitää poistaa kello 9:00", "reminder"),
    ("fi-FI", "kello 9:00 päivittäinen herätys pois", "reminder"),
    ("eu-ES", "eguneroko alarma kentzea gogorarazi 9:00etan", "reminder"),
    ("eu-ES", "eguneroko alarma kentzeko gogorarazi 9:00etan", "reminder"),
    ("eu-ES", "eguneroko alarma kendu behar dut 9:00etan", "reminder"),
    # the utterance normalizer puts a space before the ending
    ("eu-ES", "eguneroko alarma kentzea gogorarazi 9:00 etan", "reminder"),
    ("eu-ES", "eguneroko alarma kentzeko gogorarazi 9:00 etan", "reminder"),
    ("eu-ES", "eguneroko alarma kendu behar dut 9:00 etan", "reminder"),
    ("eu-ES", "9:00 etan eguneroko alarma kentzea gogorarazi", "reminder"),
    ("eu-ES", "gogorarazi 9:00 etan eguneroko gogorarazpen ezabatzea", "reminder"),
    ("eu-ES", "esnatu nazazu 9:00 etan eguneroko alarma jartzeko", "alarm"),
    # a reminder to remove or to change the daily alarm: the purpose stands before the noun
    ("eu-ES", "sortu eguneroko alarma kentzeko gogorarazpen bat 9:00 etan", "reminder"),
    ("eu-ES", "sortu eguneroko alarma kentzeko gogorarazpen bat 9:00etan", "reminder"),
    ("eu-ES", "jarri eguneroko alarma kentzeko gogorarazpena 9:00 etan", "reminder"),
    ("eu-ES", "sortu 9:00 etan eguneroko alarma kentzeko gogorarazpen bat", "reminder"),
    ("eu-ES", "gehitu 9:00 etarako eguneroko alarma aldatzeko gogorarazpen bat", "reminder"),
    ("eu-ES", "gehitu 9:00 etan eguneroko alarma kentzea gogorarazi", "reminder"),
    ("eu-ES", "ezarri eguneroko alarma itzaltzeko gogorarazpen bat bederatzietan", "reminder"),
    ("eu-ES", "esnatu nazazu 9:00etan eguneroko alarma jartzeko", "alarm"),
    # two words that create, or a wish or a duty
    ("es-ES", "a las 9:00 tengo que programar la alarma diaria", "reminder"),
    ("es-ES", "despiértame a las 9:00 que quiero programar la alarma diaria", "alarm"),
    ("es-ES", "despiértame a las 9:00 que tengo que programar la alarma diaria", "alarm"),
    ("es-ES", "despiértame a las 9:00 que necesito crear un recordatorio diario", "alarm"),
    ("es-ES", "despiértame a las 9:00 crear la alarma diaria", "alarm"),
    ("es-ES", "añade a las 9:00 crear la alarma diaria", "event"),
    ("pt-BR", "às 9:00 tenho de criar o lembrete diário", "reminder"),
    ("pt-BR", "agende às 9:00 criar o lembrete diário", "reminder"),
    ("pt-PT", "agenda às 9:00 criar a notificação diária", "event"),
    ("gl-ES", "espértame ás 9:00 quero crear a alarma diaria", "alarm"),
    ("gl-ES", "engade ás 9:00 crear a alarma diaria", "reminder"),
    ("it-IT", "aggiungi alle 9:00 creare il promemoria quotidiano", "reminder"),
    ("da-DK", "planlæg klokken 9:00 at starte den daglige alarm", "alarm"),
    ("da-DK", "tilføj klokken 9:00 at jeg skal starte den daglige alarm", "alarm"),
    ("sv-SE", "boka in klockan 9:00 starta det dagliga larmet", "alarm"),
    ("sv-SE", "lägg till klockan 9:00 ställa in det dagliga larmet", "event"),
    ("fr-FR", "ajoute à 9:00 mettre l'alarme quotidienne", "alarm"),
    ("pl-PL", "dodaj o 9:00 tworzyć codzienne przypomnienie", "event"),
    ("nb-NO", "legg til klokken 9:00 å stille den daglige alarmen", "event"),
])
def test_another_daily_alarm_in_the_text(run, lang, utterance, kind):
    assert _create(run, lang, utterance, kind)[0] == ONCE


@pytest.mark.parametrize("lang, utterance, days", [
    ("ru-RU", "поставь ежедневный будильник по будням на 9:00", WEEKDAYS),
    ("ru-RU", "поставь ежедневный будильник по рабочим дням на 9:00", WEEKDAYS),
    ("ru-RU", "поставь ежедневный будильник по выходным на 9:00", WEEKENDS),
    ("ru-RU", "поставь ежедневный будильник по понедельникам на 9:00", {0}),
    ("fi-FI", "aseta päivittäinen herätys arkipäivisin kello 9:00", WEEKDAYS),
    ("fi-FI", "aseta päivittäinen herätys maanantaisin kello 9:00", {0}),
    ("da-DK", "sæt et dagligt vækkeur om mandagen klokken 9:00", {0}),
])
def test_a_weekly_rule_behind_a_daily_phrase(run, lang, utterance, days):
    assert _create(run, lang, utterance, "alarm")[0] == set(days)


@pytest.mark.parametrize("lang, utterance", [
    ("ca-ES", "posa la meva alarma diària a les 9:00"),
    ("da-DK", "sæt min daglige alarm til klokken 9:00"),
    ("es-CO", "pon mi alarma diaria a las 9:00"),
    ("es-ES", "pon mi alarma diaria a las 9:00"),
    ("fr-FR", "mets mon alarme quotidienne à 9:00"),
    ("it-IT", "imposta la mia sveglia giornaliera alle 9:00"),
    ("nl-NL", "zet mijn dagelijkse wekker om 9:00"),
    ("pt-BR", "defina meu alarme diário às 9:00"),
    ("nb-NO", "sett min daglige alarm klokken 9:00"),
    ("pl-PL", "ustaw moje codzienne przypomnienie na 9:00"),
    ("ru-RU", "создай новое ежедневное напоминание на 9:00"),
    ("sv-SE", "ställ in mitt dagliga alarm klockan 9:00"),
])
def test_my_daily_alarm(run, lang, utterance):
    kind = "reminder" if "напоминание" in utterance or "przypomnienie" in utterance else "alarm"
    assert _create(run, lang, utterance, kind)[0] == set(EVERYDAY)


@pytest.mark.xfail(strict=True, reason="a word that is not read for these days (#651)")
@pytest.mark.parametrize("lang, utterance, days", [
    ("gl-ES", "pon unha alarma diaria entre semana ás 9:00", WEEKDAYS),
    ("cs-CZ", "nastav denní budík o víkendech na 9:00", WEEKENDS),
    ("nb-NO", "sett den daglige alarmen i helgene klokken 9:00", WEEKENDS),
    ("sv-SE", "ställ ett dagligt larm på helgerna klockan 9:00", WEEKENDS),
    ("cs-CZ", "nastav denní budík v pondělky na 9:00", {0}),
    ("eu-ES", "jarri eguneroko alarma astelehenetan 9:00etan", {0}),
    ("nb-NO", "sett den daglige alarmen på mandager klokken 9:00", {0}),
    ("nl-NL", "zet een dagelijkse wekker op maandagen om 9:00", {0}),
    ("pl-PL", "ustaw codzienną pobudkę w poniedziałki na 9:00", {0}),
    ("sv-SE", "ställ ett dagligt larm på måndagar klockan 9:00", {0}),
])
def test_days_that_are_not_read_beside_a_daily_phrase(run, lang, utterance, days):
    assert _create(run, lang, utterance)[0] == set(days)


@pytest.mark.parametrize("lang, utterance, kind", [
    ("es-ES", "pon una alarma diaria a las 9", "alarm"),
    ("es-ES", "a las 9 pon por favor un recordatorio diario para regar", "reminder"),
    ("es-ES", "por favor crea una nueva alarma diaria a las 9:00", "alarm"),
    ("es-ES", "ponme una alarma diaria a las 9:00", "alarm"),
    ("es-CO", "ponme una alarma diaria a las 9:00", "alarm"),
    ("ca-ES", "posa'm una alarma diària a les 9:00", "alarm"),
    ("gl-ES", "ponme unha alarma diaria ás 9:00", "alarm"),
    ("nl-NL", "zet om 9:00 een dagelijkse wekker", "alarm"),
    ("es-ES", "crea un aviso diario a las 9:00 para regar", "reminder"),
    ("fr-FR", "peux-tu mettre une alarme quotidienne à 9:00", "alarm"),
    ("gl-ES", "pon un recordatorio diario ás 9:00 para as pastillas", "reminder"),
    ("it-IT", "alle 9:00 imposta una sveglia giornaliera", "alarm"),
    ("pt-BR", "você pode criar um alarme diário às 9:00", "alarm"),
    ("pt-PT", "cria uma notificação diária às 9:00 para os comprimidos", "reminder"),
    ("ru-RU", "пожалуйста, поставь ежедневный будильник на 9:00", "alarm"),
    ("sv-SE", "klockan 9:00 ställ ett dagligt alarm", "alarm"),
])
def test_only_words_of_the_request_before_a_daily_phrase(run, lang, utterance, kind):
    assert _create(run, lang, utterance, kind)[0] == set(EVERYDAY)


@pytest.mark.parametrize("lang, utterance, kind", [
    ("eu-ES", "eguneroko alarma jarri 9:00etan", "alarm"),
    ("eu-ES", "eguneroko alarma 9:00etan", "alarm"),
    ("eu-ES", "9:00etan eguneroko alarma jarri", "alarm"),
    ("eu-ES", "eguneroko alarma bat ezarri 9:00etarako", "alarm"),
    # the utterance normalizer puts a space before the ending
    ("eu-ES", "eguneroko alarma jarri 9:00 etan", "alarm"),
    ("eu-ES", "eguneroko alarma 9:00 etan", "alarm"),
    ("eu-ES", "9:00 etan eguneroko alarma jarri", "alarm"),
    ("eu-ES", "eguneroko alarma bat ezarri 9:00 etarako", "alarm"),
    ("nl-NL", "dagelijkse wekker om 9:00", "alarm"),
    ("nl-NL", "een dagelijkse herinnering toevoegen om 9:00", "reminder"),
    ("es-ES", "alarma diaria a las 9:00", "alarm"),
    ("es-ES", "una alarma diaria para las 9:00", "alarm"),
    ("es-CO", "alarma diaria a las 9:00", "alarm"),
    ("ca-ES", "alarma diària a les 9:00", "alarm"),
    ("gl-ES", "alarma diaria ás 9:00", "alarm"),
    ("pt-BR", "alarme diário às 9:00", "alarm"),
    ("pt-BR", "alarme diário para as 9:00", "alarm"),
    ("pt-PT", "notificação diária às 9:00", "reminder"),
    ("fr-FR", "alarme quotidienne à 9:00", "alarm"),
    ("fr-FR", "une alarme quotidienne pour 9:00", "alarm"),
    ("it-IT", "sveglia giornaliera alle 9:00", "alarm"),
    ("it-IT", "una sveglia giornaliera per le 9:00", "alarm"),
    ("ru-RU", "ежедневный будильник на 9:00", "alarm"),
    ("ru-RU", "ежедневный будильник поставь на 9:00", "alarm"),
    ("ru-RU", "ежедневный будильник в 9:00", "alarm"),
    ("pl-PL", "codzienna pobudka o 9:00", "alarm"),
    ("pl-PL", "codzienną pobudkę ustaw na 9:00", "alarm"),
    ("cs-CZ", "denní budík na 9:00", "alarm"),
    ("cs-CZ", "denní budík nastav na 9:00", "alarm"),
    ("cs-CZ", "denní budík v 9:00", "alarm"),
    ("fi-FI", "päivittäinen herätys kello 9:00", "alarm"),
    ("fi-FI", "päivittäinen herätys aseta kello 9:00", "alarm"),
    ("da-DK", "dagligt vækkeur klokken 9:00", "alarm"),
    ("da-DK", "dagligt vækkeur til klokken 9:00", "alarm"),
    ("nb-NO", "daglige alarmen klokken 9:00", "alarm"),
    ("nb-NO", "daglige alarmen til klokken 9:00", "alarm"),
    ("sv-SE", "dagligt larm klockan 9:00", "alarm"),
    ("sv-SE", "dagligt larm till klockan 9:00", "alarm"),
    ("sv-FI", "dagligt larm klockan 9:00", "alarm"),
    ("es-ES", "pon una alarma diaria a las 9:00 para las pastillas", "alarm"),
])
def test_a_daily_phrase_that_stands_first(run, lang, utterance, kind):
    assert _create(run, lang, utterance, kind)[0] == set(EVERYDAY)


@pytest.mark.xfail(strict=True, reason="an opening that is not read (#657)")
@pytest.mark.parametrize("lang, utterance", [
    ("es-ES", "quiero una alarma diaria a las 9:00"),
    ("es-ES", "configura una alarma diaria a las 9:00"),
    ("da-DK", "indstil et dagligt vækkeur til klokken 9:00"),
    ("fr-FR", "je voudrais une alarme quotidienne à 9:00"),
    ("it-IT", "mettimi una sveglia giornaliera alle 9:00"),
    ("nl-NL", "ik wil een dagelijkse wekker om 9:00"),
    ("nl-NL", "een dagelijkse wekker zetten om 9:00"),
    ("pt-BR", "eu preciso de um alarme diário às 9:00"),
    ("pl-PL", "ustaw mi codzienną pobudkę na 9:00"),
    ("ru-RU", "поставь мне ежедневный будильник на 9:00"),
])
def test_another_opening(run, lang, utterance):
    assert _create(run, lang, utterance)[0] == set(EVERYDAY)


@pytest.mark.xfail(strict=True, reason="a purpose, a name or a verb behind the phrase (#662)")
@pytest.mark.parametrize("lang, utterance, kind", [
    ("es-ES", "alarma diaria a las 9:00 para las pastillas", "alarm"),
    ("es-ES", "alarma diaria llamada pastillas a las 9:00", "alarm"),
    ("fr-FR", "rappel journalier à 9:00 pour les médicaments", "reminder"),
    ("it-IT", "promemoria quotidiano alle 9:00 per le pillole", "reminder"),
    ("nl-NL", "dagelijkse herinnering om 9:00 voor de pillen", "reminder"),
    ("nl-NL", "een dagelijkse herinnering aanmaken om 9:00", "reminder"),
    ("pt-BR", "lembrete diário às 9:00 para os comprimidos", "reminder"),
    ("eu-ES", "eguneroko alarma bat jarri nahi dut 9:00 etan", "alarm"),
    ("eu-ES", "eguneroko alarma bat jarriko duzu 9:00 etan", "alarm"),
    ("eu-ES", "eguneroko alarma jar ezazu 9:00 etan", "alarm"),
    ("eu-ES", "jar ezazu eguneroko alarma bat 9:00 etan", "alarm"),
    ("eu-ES", "eguneroko gogorarazpen bat sortu botikak hartzeko 9:00 etan", "reminder"),
    ("eu-ES", "sortu eguneroko alarma bat botikak hartzeko 9:00 etan", "alarm"),
])
def test_more_words_behind_a_daily_phrase(run, lang, utterance, kind):
    assert _create(run, lang, utterance, kind)[0] == set(EVERYDAY)


@pytest.mark.xfail(strict=True, reason="words for weekdays that are in no list (#651)")
@pytest.mark.parametrize("lang, utterance", [
    ("cs-CZ", "nastav denní budík v pracovní dny na 11:00"),
    ("da-DK", "sæt et dagligt vækkeur på arbejdsdage klokken 11:00"),
    ("es-ES", "pon una alarma diaria entre semana a las 11:00"),
    ("es-ES", "pon una alarma entre semana a las 11:00"),
    ("fr-FR", "mets une alarme quotidienne en semaine à 11:00"),
    ("it-IT", "imposta una sveglia giornaliera nei giorni lavorativi alle 11:00"),
    ("nb-NO", "sett den daglige alarmen på ukedagene klokken 11:00"),
    ("nl-NL", "zet een dagelijkse wekker doordeweeks om 11:00"),
    ("pl-PL", "ustaw codzienny alarm w dni robocze na 11:00"),
    ("pt-BR", "coloque um alarme diário em dias de trabalho às 11:00"),
    ("sv-SE", "ställ ett dagligt alarm på arbetsdagar klockan 11:00"),
])
def test_other_words_for_weekdays(run, lang, utterance):
    assert _create(run, lang, utterance)[0] == set(WEEKDAYS)


@pytest.mark.parametrize("lang, utterance, minutes", [
    ("ca-ES", "recorda'm en dues hores apagar l'alarma diària", 120),
    ("es-ES", "recuérdame en dos horas apagar la alarma diaria", 120),
    ("fr-FR", "rappelle-moi dans deux heures d'éteindre l'alarme quotidienne", 120),
    ("it-IT", "ricordami tra due ore di spegnere la sveglia giornaliera", 120),
    ("nl-NL", "herinner me over 20 minuten de dagelijkse wekker uit te zetten", 20),
    ("pt-BR", "me lembre em duas horas de desligar o alarme diário", 120),
    ("sv-SE", "påminn mig om 20 minuter att stänga av det dagliga larmet", 20),
])
def test_a_length_from_now_rings_once(run, lang, utterance, minutes):
    alert = _alert(run, lang, utterance, "reminder")
    now = dt.datetime.now(alert.expiration.tzinfo)
    assert not alert.has_repeat
    assert abs(alert.expiration - now - dt.timedelta(minutes=minutes)) < dt.timedelta(seconds=1)


@pytest.mark.xfail(strict=True, reason="\"es día laborable\" is read as each working day (#650)")
@pytest.mark.parametrize("lang, utterance", [
    ("es-ES", "recuérdame que mañana es día laborable a las 7:00"),
    ("es-CO", "recuérdame la reunión el próximo día laborable a las 7:00"),
])
def test_one_working_day_is_no_repeat(run, lang, utterance):
    assert _create(run, lang, utterance, "reminder")[0] == ONCE


ALARMS = {
    "ca-ES": ("posa una alarma diària", "de matí a les 7:00", "de la tarda a les 5:00",
              "del vespre a les 9:00"),
    "cs-CZ": ("nastav denní budík", "ráno v 7:00", "odpoledne v 5:00", "večer v 9:00"),
    "da-DK": ("sæt et dagligt vækkeur", "om morgenen klokken 7:00", "om eftermiddagen klokken 5:00",
              "om aftenen klokken 9:00"),
    "es-CO": ("pon una alarma diaria", "de la mañana a las 7:00", "de la tarde a las 5:00",
              "de la noche a las 9:00"),
    "es-ES": ("pon una alarma diaria", "por la mañana a las 7", "por la tarde a las 5",
              "por la noche a las 9"),
    "eu-ES": ("jarri eguneroko alarma", "goizeko 7:00etan", "arratsaldeko 5:00etan",
              "gaueko 9:00etan"),
    "fi-FI": ("aseta päivittäinen herätys", "aamulla kello 7:00", "iltapäivällä kello 5:00",
              "illalla kello 9:00"),
    "fr-FR": ("mets une alarme quotidienne", "à 7:00 du matin", "à 5:00 de l'après-midi",
              "à 9:00 du soir"),
    "gl-ES": ("pon unha alarma diaria", "da mañá ás 7:00", "da tarde ás 5:00", "da noite ás 9:00"),
    "it-IT": ("imposta una sveglia giornaliera", "alle 7:00 del mattino",
              "alle 5:00 del pomeriggio", "alle 9:00 di sera"),
    "nb-NO": ("sett den daglige alarmen", "klokken 7:00 om morgenen",
              "klokken 5:00 om ettermiddagen", "klokken 9:00 om kvelden"),
    "nl-NL": ("zet een dagelijkse wekker", "om 7:00 's ochtends", "om 5:00 's middags",
              "om 9:00 's avonds"),
    "pl-PL": ("ustaw codzienną pobudkę", "o 7:00 rano", "o 5:00 po południu", "o 9:00 wieczorem"),
    "pt-BR": ("coloque um alarme diário", "de manhã às 7", "da tarde às 5", "da noite às 9"),
    "pt-PT": ("cria uma notificação diária", "da manhã às 7", "da tarde às 5", "da noite às 9"),
    "ru-RU": ("поставь ежедневный будильник", "на 7:00 утра", "на 5:00 вечера", "на 9:00 вечера"),
    "sv-FI": ("ställ ett dagligt alarm", "på morgonen klockan 7", "på eftermiddagen klockan 5",
              "på kvällen klockan 9"),
    "sv-SE": ("ställ ett dagligt alarm", "på morgonen klockan 7", "på eftermiddagen klockan 5",
              "på kvällen klockan 9"),
}


@pytest.mark.parametrize("lang, utterance, hour", [
    (lang, f"{alarm} {part}", hour) for lang, (alarm, *parts) in ALARMS.items()
    for part, hour in zip(parts, (7, 17, 21))])
def test_a_daily_alarm_keeps_its_part_of_the_day(run, lang, utterance, hour):
    alert = _alert(run, lang, utterance)
    stored = dt.datetime.fromisoformat(alert.data["next_expiration_time"])
    assert set(alert.repeat_days or []) == set(EVERYDAY)
    assert (stored.hour, stored.minute) == (hour, 0)


@pytest.mark.xfail(strict=True, reason="\"gaueko\" does not set the half of the day (TigreGotico/chronologia#2073)")
def test_a_basque_evening_before_nine_in_the_morning(run):
    now = dt.datetime.now(get_default_tz())
    run.clock.move_to(now.replace(hour=8))
    try:
        alert = _alert(run, "eu-ES", "jarri eguneroko alarma gaueko 9:00etan")
    finally:
        run.clock.move_to(now)
    stored = dt.datetime.fromisoformat(alert.data["next_expiration_time"])
    assert set(alert.repeat_days or []) == set(EVERYDAY)
    assert (stored.hour, stored.minute) == (21, 0)


@pytest.mark.xfail(strict=True, reason="a repeat word anywhere in the request counts (#608)")
@pytest.mark.parametrize("lang, utterance, kind", [
    ("en-US", "set an alarm called daily standup at 7:00", "alarm"),
    ("pt-PT", "lembra-me de escrever no diário às 21:00", "reminder"),
    ("fr-FR", "rappelle-moi d'acheter le quotidien à 7:00", "reminder"),
    ("cs-CZ", "připomeň mi zítra v 7:00 vypnout každodenní budík", "reminder"),
    ("de-DE", "erinnere mich morgen um 7:00 Uhr daran, den täglichen Wecker auszuschalten",
     "reminder"),
    ("en-US", "remind me to turn off the daily alarm tomorrow at 7:00", "reminder"),
    ("hu-HU", "emlékeztess holnap 7:00-kor, hogy kapcsoljam ki a napi ébresztőt", "reminder"),
    ("pl-PL", "przypomnij mi wyłączyć codzienny alarm jutro o 7:00", "reminder"),
    ("pt-PT", "lembra-me de desligar o alarme diário amanhã às 7:00", "reminder"),
])
def test_a_word_of_the_name_that_is_read_as_a_repeat(run, lang, utterance, kind):
    assert _create(run, lang, utterance, kind)[0] == ONCE


@pytest.mark.parametrize("lang, utterance", [
    ("nb-NO", "minn meg på å legge til den daglige alarmen i morgen klokken 7:00"),
    ("sv-SE", "påminn mig om att lägga till det dagliga larmet i morgon klockan 7:00"),
])
def test_a_word_for_the_end_in_another_sense(run, lang, utterance):
    assert _create(run, lang, utterance, "reminder")[0] == ONCE


@pytest.mark.xfail(strict=True, reason="a weekly alarm rings once (#607)")
def test_a_weekly_alarm_repeats(run):
    assert _create(run, "en-US", "set a weekly alarm at 7:00")[0] != ONCE


@pytest.mark.parametrize("lang, daily, once, cancel", [
    pytest.param("en-US", "set a daily alarm at 7:00", "set an alarm at 9:00",
                 "cancel my daily alarm", marks=pytest.mark.xfail(
                     strict=True, reason="cancel does not compare the repeat days (#611)")),
    ("fr-FR", "mets une alarme quotidienne à 7:00", "mets une alarme à 9:00",
     "annule mon alarme quotidienne"),
    ("nl-NL", "zet een dagelijkse wekker om 7:00", "zet een wekker om 9:00",
     "annuleer mijn dagelijkse wekker"),
])
def test_the_daily_alarm_of_two_is_cancelled(run, lang, daily, once, cancel):
    with patch.multiple(run.skill, speak_dialog=Mock(), ask_for_prenotification=Mock(),
                        _display_alert=Mock(), _update_homescreen=Mock(),
                        ask_selection=Mock(return_value=None),
                        get_response=Mock(return_value=None)):
        for utterance in (daily, once):
            run.skill.handle_create_alarm(Message(
                "create_alarm.intent", {"utterance": utterance, "lang": lang}, {"lang": lang}))
        run.skill.handle_cancel_alert(Message(
            "cancel_alert.intent", {"utterance": cancel, "lang": lang}, {"lang": lang}))
    left = [set(alert.repeat_days or []) for alert in run.manager.pending_alerts.values()]
    for ident in list(run.manager.pending_alerts):
        run.manager.rm_alert(ident)
    assert left == [ONCE]


@pytest.mark.xfail(strict=True, reason="\"cada día\" is read before \"cada día laborable\" (#616)")
def test_each_working_day_is_not_each_day(run):
    days, _ = _create(run, "es-ES", "pon una alarma cada día laborable a las 7:00")
    assert days == set(WEEKDAYS)


# no word of everyday.voc: chronologia reads the daily rule. It is 10:00, so "at 7" is 19:00
@pytest.mark.parametrize("lang, utterance, kind, hour", [
    ("fr-FR", "mets une alarme chaque jour à 7h", "alarm", 7),
    ("fr-FR", "mets une alarme à 7h chaque jour", "alarm", 7),
    ("fr-FR", "mets une alarme chaque matin à 7h", "alarm", 7),
    ("fr-FR", "mets une alarme chaque soir à 11h", "alarm", 23),
    ("fr-FR", "mets une alarme chaque après-midi à 3h", "alarm", 15),
    ("pt-PT", "cria um alarme cada dia às 7h", "alarm", 7),
    ("pt-PT", "cria um alarme cada noite às 2", "alarm", 2),
    ("pt-PT", "cria um alarme cada noite às 11", "alarm", 23),
    ("nl-NL", "zet een wekker iedere dag om 7 uur", "alarm", 19),
    ("nl-NL", "zet een wekker iedere ochtend om 7 uur", "alarm", 7),
    ("nl-NL", "zet een wekker iedere nacht om 2 uur", "alarm", 2),
    ("nl-NL", "maak me iedere dag wakker om 7 uur", "alarm", 19),
    ("de-DE", "weck mich jede nacht um 2 uhr", "alarm", 2),
    ("es-ES", "pon una alarma todas las noches a las 11", "alarm", 23),
    ("en-US", "set an alarm each day at 7", "alarm", 19),
    ("en-US", "set an alarm at 7 each day", "alarm", 19),
    ("en-US", "set an alarm for each day at 7", "alarm", 19),
    ("en-US", "each day set an alarm at 7", "alarm", 19),
    ("en-US", "set an alarm at 2 each night", "alarm", 2),
    ("en-US", "wake me up each morning at 7", "alarm", 7),
])
def test_a_daily_rule_rings_each_day(run, lang, utterance, kind, hour):
    alert = _alert(run, lang, utterance, kind)
    assert set(alert.repeat_days or []) == set(EVERYDAY)
    day = 4 if hour >= 10 else 5
    assert alert.expiration.replace(tzinfo=None) == dt.datetime(2026, 3, day, hour)


@pytest.mark.parametrize("lang, utterance, hour", [
    ("de-DE", "weck mich jeden morgen um 7:00", 7),
    ("de-DE", "weck mich jede nacht um 2:00", 2),
    ("en-US", "set an alarm every morning at 7:00", 7),
    ("en-US", "set an alarm every night at 11:00", 23),
    ("en-US", "set an alarm each day at 20:00", 20),
    ("es-ES", "pon una alarma todas las noches a las 11:00", 23),
    ("fr-FR", "mets une alarme chaque soir à 8h00", 20),
    ("fr-FR", "mets une alarme chaque jour à 20:00", 20),
    ("it-IT", "metti una sveglia ogni sera alle 9:00", 21),
    ("nl-NL", "zet een wekker iedere ochtend om 7:00", 7),
    ("pt-BR", "defina um alarme toda manhã às 7:00", 7),
    ("pt-PT", "cria um alarme todas as noites às 11:00", 23),
])
@pytest.mark.parametrize("time", [dt.time(10), dt.time(13, 4)])
def test_a_whole_hour_in_digits_is_one_clock(run, lang, utterance, hour, time):
    now = dt.datetime.now(get_default_tz())
    said_at = dt.datetime.combine(now, time, now.tzinfo)
    run.clock.move_to(said_at)
    try:
        alert = _alert(run, lang, utterance)
    finally:
        run.clock.move_to(now)
    ring = dt.datetime(2026, 3, 4, hour)
    if ring.time() < time:
        ring += dt.timedelta(days=1)
    assert set(alert.repeat_days or []) == set(EVERYDAY)
    assert alert.expiration.replace(tzinfo=None) == ring


@pytest.mark.xfail(strict=True, raises=AssertionError,
                   reason="https://github.com/OpenVoiceOS/ovos-skill-alerts/issues/688")
@pytest.mark.parametrize("lang, utterance, kind, hour", [
    ("fr-FR", "rappelle-moi chaque jour à 8h de prendre ma pilule", "reminder", 8),
    ("pt-PT", "lembra-me cada dia às 8h de tomar a pílula", "reminder", 8),
    ("nl-NL", "herinner me iedere avond om 11 uur aan de pil", "reminder", 23),
    ("en-US", "set an alarm each day at 7 for my wife", "alarm", 19),
    ("en-US", "remind me to take my pill at 8 each day", "reminder", 20),
    ("en-US", "each day remind me to feed the cat at 9", "reminder", 21),
    ("en-US", "create an event each day at 9 for the standup", "event", 21),
    ("en-US", "set my alarm each day at 7", "alarm", 19),
    ("en-US", "alarm at 7 each day", "alarm", 19),
    ("en-US", "set an alarm each morning at ten to eight", "alarm", 7),
    ("en-US", "set an alarm each morning at 10 past 7", "alarm", 7),
    ("en-US", "set an alarm each night at midnight", "alarm", 0),
    ("fr-FR", "mets une alarme chaque matin à huit heures moins dix", "alarm", 7),
    ("nl-NL", "zet een wekker iedere ochtend om tien voor acht", "alarm", 7),
    ("nl-NL", "zet een wekker iedere dag om 7:00 uur", "alarm", 19),
    ("nl-NL", "wek me iedere dag om 7 uur", "alarm", 19),
    ("de-DE", "weck mich jeden morgen um zehn vor acht", "alarm", 7),
    ("de-DE", "weck mich jede nacht um 2:00 uhr", "alarm", 2),
    ("es-ES", "pon una alarma cada mañana a las ocho menos diez", "alarm", 7),
    ("it-IT", "metti una sveglia tutte le mattine alle 7", "alarm", 7),
    ("ca-ES", "posa una alarma tots els matins a les 7", "alarm", 7),
    ("en-US", "make an alarm each day at 7", "alarm", 19),
    ("en-US", "can you set an alarm each day at 7", "alarm", 19),
    ("fr-FR", "rappelle-moi de boire chaque jour à 7h", "reminder", 7),
    ("pt-PT", "lembra-me de beber água cada dia às 7h", "reminder", 7),
    ("nl-NL", "herinner me om 7 uur iedere dag aan de pil", "reminder", 19),
    ("de-DE", "stell einen wecker jede nacht um 2 uhr", "alarm", 2),
    ("en-US", "remind me to drink water each day at 7", "reminder", 19),
    ("en-US", "remind me each day to take my pill at 8", "reminder", 20),
    ("en-US", "set a reminder to walk the dog each day at 5 pm", "reminder", 17),
    ("en-US", "create an event for the standup each day at 9", "event", 21),
    ("en-US", "please wake me up at 7 each morning please", "alarm", 7),
])
def test_a_daily_rule_beside_the_task(run, lang, utterance, kind, hour):
    alert = _alert(run, lang, utterance, kind)
    assert (set(alert.repeat_days or []), alert.expiration.hour) == (set(EVERYDAY), hour)


@pytest.mark.parametrize("lang, utterance, hour", [
    ("nl-NL", "zet een wekker elke avond om 11 uur", 23),
    ("nl-NL", "zet een wekker elke nacht om 3 uur", 3),
    ("es-ES", "pon una alarma cada noche a las 11", 23),
    ("en-US", "set an alarm every morning at 7", 7),
    ("en-US", "set an alarm every day at 7", 19),
    ("en-US", "set a daily alarm at 7", 19),
])
def test_the_part_of_the_day_gives_the_half_of_the_clock(run, lang, utterance, hour):
    """At 10:00. "Every day" names no half, so the next "7" is the evening."""
    alert = _alert(run, lang, utterance)
    assert (set(alert.repeat_days), alert.expiration.hour) == (set(EVERYDAY), hour)


@pytest.mark.parametrize("lang, utterance, kind", [
    ("fr-FR", "rappelle-moi de prendre ma dose de chaque jour à 8h", "reminder"),
    ("fr-FR", "rappelle-moi à 8h que le bus part chaque jour à 9h", "reminder"),
    ("pt-PT", "lembra-me de tomar a dose de cada dia às 8h", "reminder"),
    ("nl-NL", "herinner me aan de pil van iedere dag om 8 uur", "reminder"),
    ("en-US", "remind me to make each day count at 8", "reminder"),
    ("en-US", "remind me at 8 each day is a gift", "reminder"),
    # a limit of the days
    ("fr-FR", "mets une alarme chaque jour férié à 7h", "alarm"),
    ("fr-FR", "mets une alarme à 7h chaque jour de travail", "alarm"),
    ("fr-FR", "mets une alarme chaque jour à 7h du lundi au vendredi", "alarm"),
    ("pt-PT", "cria um alarme cada dia que trabalho às 7h", "alarm"),
    ("nl-NL", "zet een wekker iedere dag van mijn vakantie om 9 uur", "alarm"),
    ("en-US", "set an alarm each day i work at 7", "alarm"),
    ("en-US", "set an alarm each day at 7 when i work", "alarm"),
    ("en-US", "set an alarm each day at 7 until my birthday", "alarm"),
    ("en-US", "set an alarm each day at 7 not on sunday", "alarm"),
    ("en-US", "set an alarm each day at 7 just once", "alarm"),
    # more than one clock time
    ("en-US", "set an alarm each day at 7 or 8", "alarm"),
    ("en-US", "set an alarm each morning at seven to eight", "alarm"),
    ("en-US", "set an alarm each day between 8 and 9", "alarm"),
    ("en-US", "set an alarm each day at 7-8", "alarm"),
    ("en-US", "set an alarm each day at 7-10", "alarm"),
    ("en-US", "set an alarm each day at 7 tonight", "alarm"),
])
def test_another_word_keeps_the_alert_single(run, lang, utterance, kind):
    alert = _alert(run, lang, utterance, kind)
    assert (alert.repeat_days or [], alert.repeat_frequency) == ([], None)


@pytest.mark.parametrize("utterance", [
    "set an alarm every morning at 7 and at night at 9",
    "set an alarm each morning at 7 and at night at 9",
])
def test_a_second_clock_time_is_not_lost(run, utterance):
    """The skill asks for the time, and no answer makes no alert."""
    with patch.multiple(run.skill, speak_dialog=Mock(), get_response=Mock(return_value=None)):
        run.skill.handle_create_alarm(Message(
            "create_alarm.intent", {"utterance": utterance, "lang": "en-US"}, {"lang": "en-US"}))
    assert not run.manager.pending_alerts


@pytest.mark.parametrize("utterance, days, interval", [
    ("set an alarm every 3 days at 7", ONCE, dt.timedelta(days=3)),
    ("set an alarm each weekday at 7", WEEKDAYS, None),
    # the alert cannot hold the whole rule
    ("set an alarm each day at 7 until june", ONCE, None),
    ("set an alarm each day at 7 except friday", ONCE, None),
    ("set an alarm each day in june at 7", ONCE, None),
])
def test_another_rule_than_each_day(run, utterance, days, interval):
    alert = _alert(run, "en-US", utterance)
    assert (set(alert.repeat_days or []), alert.repeat_frequency) == (set(days), interval)
