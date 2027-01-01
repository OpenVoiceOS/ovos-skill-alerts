"""A clock time or a day of the request is the time of the alert, and a length is not.

"Remind me at 6 pm to run for an hour" is due at 6 pm. The real handlers and the
real alert storage run on Tuesday 3 March 2026 at 13:04. The expected days and hours
come from the calendar.
"""
import datetime as dt

import pytest
from test_first_ring_of_a_repeat import AFTER, _create, _march, module_run, run  # noqa: F401

from ovos_skill_alerts.util import EVERYDAY, WEEKDAYS, WEEKENDS, Weekdays

MON, FRI = {Weekdays.MON}, {Weekdays.FRI}

# For each language: the times as (words, day of March, hour, repeat days), then the
# sentences of a reminder, of an event with its length in minutes, and of an alarm.
SENTENCES = {
    "en-US": (
        [("tomorrow at 9 am", 4, 9, None), ("on friday at 7 am", 6, 7, None),
         ("today at 6 pm", 3, 18, None), ("every monday at 8 am", 9, 8, MON),
         ("every friday at 6 pm", 6, 18, FRI), ("every day at 7 am", 4, 7, EVERYDAY)],
        ["remind me {} to read for ten minutes", "remind me {} to run for an hour",
         "remind me {} to send the 24 hour report", "remind me {} to take a minute for myself",
         "remind me {} to rest for half an hour", "remind me {} to fast for 2 days",
         "remind me {} to check the 48 hour backup"],
        [("add an event {} for one hour", 60), ("schedule a meeting {} for 90 minutes", 90)],
        ["set an alarm {} for 20 minutes"]),
    "de-DE": (
        [("morgen um 9:00 Uhr", 4, 9, None), ("am Freitag um 7:00 Uhr", 6, 7, None),
         ("heute um 18:00 Uhr", 3, 18, None), ("jeden Montag um 8:00 Uhr", 9, 8, MON),
         ("jeden Freitag um 18:00 Uhr", 6, 18, FRI), ("jeden Tag um 7:00 Uhr", 4, 7, EVERYDAY)],
        ["erinnere mich {} zehn Minuten zu lesen", "erinnere mich {} eine Stunde zu laufen",
         "erinnere mich {} an den 24 Stunden Bericht", "erinnere mich {} eine Minute zu atmen",
         "erinnere mich {} eine halbe Stunde zu ruhen", "erinnere mich {} 2 Tage zu fasten",
         "erinnere mich {} für 15 Minuten zu lüften"],
        [("erstelle einen Termin {} für eine Stunde", 60),
         ("plane ein Treffen {} für 90 Minuten", 90)],
        ["stelle einen Alarm {} für 20 Minuten"]),
    "es-ES": (
        [("mañana a las 9:00 de la mañana", 4, 9, None),
         ("el viernes a las 7:00 de la mañana", 6, 7, None),
         ("hoy a las 18:00", 3, 18, None), ("cada lunes a las 8:00 de la mañana", 9, 8, MON),
         ("cada viernes a las 18:00", 6, 18, FRI),
         ("todos los días a las 7:00 de la mañana", 4, 7, EVERYDAY)],
        ["recuérdame {} leer durante diez minutos", "recuérdame {} correr una hora",
         "recuérdame {} enviar el informe de 24 horas", "recuérdame {} respirar un minuto",
         "recuérdame {} descansar media hora", "recuérdame {} ayunar durante 2 días",
         "recuérdame {} revisar la copia de 48 horas"],
        [("añade un evento {} durante una hora", 60),
         ("programa una reunión {} durante 90 minutos", 90)],
        ["pon una alarma {} durante 20 minutos"]),
    "fr-FR": (
        [("demain à 9:00 du matin", 4, 9, None), ("vendredi à 7:00 du matin", 6, 7, None),
         ("aujourd'hui à 18:00", 3, 18, None), ("tous les lundi à 8:00 du matin", 9, 8, MON),
         ("tous les vendredi à 18:00", 6, 18, FRI),
         ("tous les jours à 7:00 du matin", 4, 7, EVERYDAY)],
        ["rappelle-moi {} de lire pendant dix minutes",
         "rappelle-moi {} de courir pendant une heure",
         "rappelle-moi {} d'envoyer le rapport de 24 heures",
         "rappelle-moi {} de respirer une minute",
         "rappelle-moi {} de me reposer une demi-heure",
         "rappelle-moi {} de jeûner pendant 2 jours",
         "rappelle-moi {} de vérifier la copie de 48 heures"],
        [("ajoute un événement {} pendant une heure", 60),
         ("programme une réunion {} pendant 90 minutes", 90)],
        ["mets une alarme {} pendant 20 minutes"]),
    "nl-NL": (
        [("morgen om 9:00 in de ochtend", 4, 9, None),
         ("vrijdag om 7:00 in de ochtend", 6, 7, None),
         ("vandaag om 18:00", 3, 18, None), ("elke maandag om 8:00 in de ochtend", 9, 8, MON),
         ("elke vrijdag om 18:00", 6, 18, FRI),
         ("elke dag om 7:00 in de ochtend", 4, 7, EVERYDAY)],
        ["herinner me {} tien minuten te lezen", "herinner me {} 2 uur te lopen",
         "herinner me {} aan het 24 uur rapport", "herinner me {} een minuut te ademen",
         "herinner me {} een half uur te rusten", "herinner me {} 2 dagen te vasten",
         "herinner me {} aan de 48 uur kopie"],
        [("maak een afspraak {} gedurende 2 uur", 120),
         ("plan een vergadering {} gedurende 90 minuten", 90)],
        ["zet een wekker {} voor 20 minuten"]),
    "pt-PT": (
        [("amanhã às 9:00 da manhã", 4, 9, None), ("na sexta-feira às 7:00 da manhã", 6, 7, None),
         ("hoje às 18:00", 3, 18, None), ("nos dias úteis às 8:00 da manhã", 4, 8, WEEKDAYS),
         ("nos fins de semana às 18:00", 7, 18, WEEKENDS),
         ("todos os dias às 7:00 da manhã", 4, 7, EVERYDAY)],
        ["lembra-me {} de ler durante dez minutos", "lembra-me {} de correr uma hora",
         "lembra-me {} de enviar o relatório de 24 horas", "lembra-me {} de respirar um minuto",
         "lembra-me {} de descansar meia hora", "lembra-me {} de jejuar durante 2 dias",
         "lembra-me {} de ver a cópia de 48 horas"],
        [("adiciona um evento {} durante uma hora", 60),
         ("agenda uma reunião {} durante 90 minutos", 90)],
        ["cria um alarme {} durante 20 minutos"]),
}


def _cases(index):
    for lang, (times, *groups) in SENTENCES.items():
        for sentence in groups[index]:
            for words, day, hour, repeat in times:
                text, minutes = sentence if index == 1 else (sentence, None)
                yield lang, text.format(words), _march(day, hour), repeat, minutes


def _due(alert):
    return alert.expiration, alert.repeat_days or None


@pytest.mark.parametrize("lang, utterance, due, repeat, _", _cases(0))
def test_a_reminder(run, lang, utterance, due, repeat, _):
    assert _due(_create(run, AFTER, utterance, lang, "reminder")) == (due, repeat)


@pytest.mark.parametrize("lang, utterance, due, repeat, minutes", _cases(1))
def test_an_event_keeps_its_length(run, lang, utterance, due, repeat, minutes):
    """The end of an alert that repeats is the end of the series, so it gets none."""
    alert = _create(run, AFTER, utterance, lang, "event")
    assert _due(alert) == (due, repeat)
    assert alert.until == (None if repeat else due + dt.timedelta(minutes=minutes))


@pytest.mark.parametrize("lang, utterance, due, repeat, _", _cases(2))
def test_an_alarm(run, lang, utterance, due, repeat, _):
    assert _due(_create(run, AFTER, utterance, lang)) == (due, repeat)


@pytest.mark.parametrize("lang, utterance, name", [
    ("en-US", "remind me at 6 pm to read for ten minutes", "10 minutes"),
    ("de-DE", "erinnere mich um 18:00 Uhr zehn Minuten zu lesen", "10 minuten"),
    ("es-ES", "recuérdame a las 18:00 leer durante diez minutos", "10 minutos"),
    ("fr-FR", "rappelle-moi à 18:00 de lire pendant dix minutes", "dix minutes"),
    ("nl-NL", "herinner me om 18:00 tien minuten te lezen", "tien minuten"),
    ("pt-PT", "lembra-me às 18:00 de ler durante dez minutos", "10 minutos"),
])
def test_the_length_stays_in_the_name(run, lang, utterance, name):
    assert name in _create(run, AFTER, utterance, lang, "reminder").alert_name


FROM_NOW = [
    ("en-US", "reminder", "remind me in 2 hours", 120),
    ("en-US", "reminder", "remind me 2 hours from now", 120),
    ("en-US", "reminder", "remind me in 2 hours to leave at 5 pm", 120),
    ("en-US", "reminder", "remind me in half an hour to read for ten minutes", 30),
    ("en-US", "reminder", "remind me in 3 days to call bob", 3 * 24 * 60),
    ("en-US", "alarm", "alarm in 30 minutes called 9 am meeting", 30),
    ("en-US", "alarm", "set an alarm for 5 minutes from now", 5),
    ("en-US", "alarm", "wake me up in an hour and a half", 90),
    ("en-US", "reminder", "remind me to read for ten minutes", 10),
    ("de-DE", "reminder", "erinnere mich in 2 Stunden", 120),
    ("de-DE", "reminder", "erinnere mich in 3 Tagen an den Arzt", 3 * 24 * 60),
    ("de-DE", "alarm", "stelle einen Alarm in 30 Minuten", 30),
    ("es-ES", "reminder", "recuérdame en 2 horas llamar a Juan", 120),
    ("es-ES", "reminder", "recuérdame dentro de 3 días pagar", 3 * 24 * 60),
    ("es-ES", "alarm", "pon una alarma en 30 minutos", 30),
    ("fr-FR", "reminder", "rappelle-moi dans 2 heures d'appeler Jean", 120),
    ("fr-FR", "reminder", "rappelle-moi dans 3 jours de payer", 3 * 24 * 60),
    ("fr-FR", "alarm", "mets une alarme dans 30 minutes", 30),
    ("nl-NL", "reminder", "herinner me over 2 uur", 120),
    ("nl-NL", "reminder", "herinner me over 3 dagen te betalen", 3 * 24 * 60),
    ("nl-NL", "alarm", "zet een wekker over 30 minuten", 30),
    ("pt-PT", "reminder", "lembra-me daqui a 2 horas de ligar ao João", 120),
    ("pt-PT", "reminder", "lembra-me dentro de 3 dias de pagar", 3 * 24 * 60),
    ("pt-PT", "alarm", "cria um alarme daqui a 30 minutos", 30),
]


@pytest.mark.parametrize("lang, kind, utterance, minutes", FROM_NOW)
def test_a_length_that_counts_from_now(run, lang, kind, utterance, minutes):
    alert = _create(run, AFTER, utterance, lang, kind)
    assert _due(alert) == (AFTER + dt.timedelta(minutes=minutes), None)


@pytest.mark.parametrize("lang, utterance, minutes", [
    ("en-US", "set a timer for 10 minutes", 10),
    ("en-US", "start a 45 minute timer", 45),
    ("en-US", "set a timer for an hour and a half", 90),
    ("en-US", "set a 9 am meeting timer for 20 minutes", 20),
    ("de-DE", "stelle einen Timer auf 10 Minuten", 10),
    ("de-DE", "stelle einen Timer für anderthalb Stunden", 90),
    ("es-ES", "pon un temporizador de 10 minutos", 10),
    ("es-ES", "pon un temporizador de una hora y media", 90),
    ("fr-FR", "mets un minuteur de 10 minutes", 10),
    ("fr-FR", "mets un minuteur d'une heure et demie", 90),
    ("nl-NL", "zet een timer voor 10 minuten", 10),
    ("nl-NL", "zet een timer op een uur", 60),
    ("pt-PT", "cria um temporizador de 10 minutos", 10),
    ("pt-PT", "põe um temporizador de meia hora", 30),
])
def test_a_timer_is_a_length(run, lang, utterance, minutes):
    alert = _create(run, AFTER, utterance, lang, "timer")
    assert alert.expiration == AFTER + dt.timedelta(minutes=minutes)


def test_an_event_from_now(run):
    alert = _create(run, AFTER, "add an event in 2 hours for one hour", kind="event")
    assert alert.expiration == _march(3, 15, 4) and "1 hour" in alert.alert_name


@pytest.mark.parametrize("answer, due", [
    ("tomorrow at 9 am for one hour", _march(4, 9)),
    ("in 2 hours", _march(3, 15, 4)),
])
def test_the_answer_to_what_time(run, answer, due):
    assert _create(run, AFTER, "set an alarm", answer=answer).expiration == due


@pytest.mark.xfail(strict=True, reason="the day before the repeat hides the clock behind it (#638)")
def test_a_first_day_before_the_repeat(run):
    alert = _create(run, AFTER, "wake me up tomorrow and every weekday at 7 am")
    assert alert.expiration == _march(4, 7)


@pytest.mark.xfail(strict=True, reason="a weekday and a part of the day in one word (#639)")
@pytest.mark.parametrize("lang, utterance", [
    ("de-DE", "stelle einen Wecker jeden Montagmorgen um 7 Uhr"),
    ("nl-NL", "zet een wekker elke maandagochtend om 7 uur"),
])
def test_a_weekday_with_a_part_of_the_day_in_one_word(run, lang, utterance):
    assert _due(_create(run, AFTER, utterance, lang)) == (_march(9, 7), MON)
