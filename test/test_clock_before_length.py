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
         "remind me {} to rest for half an hour", "remind me {} to fast for 2 days"],
        [("add an event {} for one hour", 60), ("schedule a meeting {} for 90 minutes", 90)],
        ["set an alarm {} for 20 minutes"]),
    "de-DE": (
        [("morgen um 9:00 Uhr", 4, 9, None), ("am Freitag um 7:00 Uhr", 6, 7, None),
         ("heute um 18:00 Uhr", 3, 18, None), ("jeden Montag um 8:00 Uhr", 9, 8, MON),
         ("jeden Freitag um 18:00 Uhr", 6, 18, FRI), ("jeden Tag um 7:00 Uhr", 4, 7, EVERYDAY)],
        ["erinnere mich {} für zehn Minuten zu lesen",
         "erinnere mich {} für eine Stunde zu laufen",
         "erinnere mich {} für eine halbe Stunde zu ruhen",
         "erinnere mich {} für 2 Tage zu fasten",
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
        ["recuérdame {} leer durante diez minutos", "recuérdame {} correr durante una hora",
         "recuérdame {} descansar durante media hora",
         "recuérdame {} ayunar durante 2 días"],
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
         "rappelle-moi {} de me reposer pendant une demi-heure",
         "rappelle-moi {} de jeûner pendant 2 jours"],
        [("ajoute un événement {} pendant une heure", 60),
         ("programme une réunion {} pendant 90 minutes", 90)],
        ["mets une alarme {} pendant 20 minutes"]),
    "nl-NL": (
        [("morgen om 9:00 in de ochtend", 4, 9, None),
         ("vrijdag om 7:00 in de ochtend", 6, 7, None),
         ("vandaag om 18:00", 3, 18, None), ("elke maandag om 8:00 in de ochtend", 9, 8, MON),
         ("elke vrijdag om 18:00", 6, 18, FRI),
         ("elke dag om 7:00 in de ochtend", 4, 7, EVERYDAY)],
        ["herinner me {} gedurende tien minuten te lezen",
         "herinner me {} gedurende 2 uur te lopen",
         "herinner me {} gedurende een half uur te rusten",
         "herinner me {} gedurende 2 dagen te vasten"],
        [("maak een afspraak {} gedurende 2 uur", 120),
         ("plan een vergadering {} gedurende 90 minuten", 90)],
        ["zet een wekker {} voor 20 minuten"]),
    "pt-PT": (
        [("amanhã às 9:00 da manhã", 4, 9, None), ("na sexta-feira às 7:00 da manhã", 6, 7, None),
         ("hoje às 18:00", 3, 18, None), ("nos dias úteis às 8:00 da manhã", 4, 8, WEEKDAYS),
         ("nos fins de semana às 18:00", 7, 18, WEEKENDS),
         ("todos os dias às 7:00 da manhã", 4, 7, EVERYDAY)],
        ["lembra-me {} de ler durante dez minutos", "lembra-me {} de correr durante uma hora",
         "lembra-me {} de descansar durante meia hora",
         "lembra-me {} de jejuar durante 2 dias"],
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


@pytest.mark.xfail(strict=True, reason="a length in an alarm hides the clock (#646)")
@pytest.mark.parametrize("lang, utterance, due, repeat, _", _cases(2))
def test_an_alarm(run, lang, utterance, due, repeat, _):
    assert _due(_create(run, AFTER, utterance, lang)) == (due, repeat)


@pytest.mark.parametrize("lang, utterance, name", [
    ("en-US", "remind me at 6 pm to read for ten minutes", "10 minutes"),
    ("de-DE", "erinnere mich um 18:00 Uhr für zehn Minuten zu lesen", "10 minuten"),
    ("es-ES", "recuérdame a las 18:00 leer durante diez minutos", "10 minutos"),
    ("fr-FR", "rappelle-moi à 18:00 de lire pendant dix minutes", "dix minutes"),
    ("nl-NL", "herinner me om 18:00 gedurende tien minuten te lezen", "tien minuten"),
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

# a "for" that is that of the alert, or of another word
FOR_NEAR_A_LENGTH_FROM_NOW = [
    ("en-US", "alarm", "set an alarm for 20 minutes from now called 5 pm call", 20),
    ("en-US", "alarm", "set an alarm for an hour from now for the 5 pm call", 60),
    ("en-US", "alarm", "set an alarm for 45 minutes for the 3 pm train", 45),
    ("en-US", "alarm", "set my 9 am meeting alarm for 30 minutes", 30),
    ("en-US", "reminder", "set a reminder for 20 minutes from now about the 5 pm call", 20),
    ("en-US", "reminder", "set a reminder for 20 minutes for the 5 pm call", 20),
    ("en-US", "reminder", "remind me about the 5 pm call for work in 20 minutes", 20),
    ("en-US", "reminder", "remind me to book the 7 pm table for us in about 20 minutes", 20),
    ("en-US", "event", "add an event for 30 minutes from now called 5 pm prep", 30),
    ("de-DE", "alarm", "stelle einen Wecker für 45 Minuten für den Zug um 15 Uhr", 45),
    ("de-DE", "reminder", "erinnere mich an den Anruf um 17 Uhr für Bob in 20 Minuten", 20),
    ("de-DE", "reminder", "erstelle eine Erinnerung für 20 Minuten für den Anruf um 17 Uhr", 20),
    ("es-ES", "alarm", "pon una alarma para 45 minutos para el tren de las 15:00", 45),
    ("es-ES", "reminder", "recuérdame la llamada de las 17:00 por trabajo en 20 minutos", 20),
    ("fr-FR", "alarm", "mets une alarme pour 45 minutes pour le train de 15h", 45),
    ("fr-FR", "reminder", "rappelle-moi l'appel de 17h pour le travail dans 20 minutes", 20),
    ("fr-FR", "reminder", "mets un rappel pour 20 minutes pour l'appel de 17h", 20),
    ("it-IT", "alarm", "imposta una sveglia per 45 minuti per il treno delle 15", 45),
    ("it-IT", "reminder", "imposta un promemoria per 20 minuti per la chiamata delle 17", 20),
    ("nl-NL", "alarm", "zet een wekker voor over 20 minuten voor het telefoontje van 17:00", 20),
    ("nl-NL", "reminder", "herinner me aan de tafel van 19:00 voor twee over 20 minuten", 20),
    ("nl-NL", "reminder", "maak een herinnering voor 20 minuten voor het telefoontje van 17:00", 20),
    ("pt-PT", "alarm", "cria um alarme para 20 minutos para a chamada das 17h", 20),
    ("pt-PT", "reminder", "lembra-me da chamada das 17h por causa do João daqui a 20 minutos", 20),
    ("sv-SE", "reminder", "påminn mig om samtalet klockan 17 i skolan om 20 minuter", 20),
    ("sv-SE", "reminder", "påminn mig om mötet klockan 17 i Lund om 20 minuter", 20),
    # with the noun, the length can say when the reminder is due
    ("en-US", "reminder", "set a reminder about the 5 pm call for 20 minutes", 20),
    ("en-US", "reminder", "set a reminder for the 5 pm call for 20 minutes", 20),
    ("en-US", "reminder", "set an alert about the 5 pm call for 20 minutes", 20),
    ("en-US", "reminder", "set me a reminder about my 3 pm train for 45 minutes", 45),
    ("en-US", "reminder", "set a reminder in my calendar for 20 minutes about the 5 pm call", 20),
    ("en-US", "reminder", "set a reminder please for 20 minutes about the 5 pm call", 20),
    ("en-US", "reminder", "set a reminder about the 5 pm call for 20 minutes' time", 20),
    ("en-US", "reminder", "make a reminder to pick up the friday paper for 20 minutes", 20),
    ("en-US", "reminder", "remind me about the 5 pm call for 20 minutes' time", 20),
    ("de-DE", "reminder",
     "stelle mir bitte für 20 Minuten eine Erinnerung an den Anruf um 17 Uhr", 20),
    ("es-ES", "reminder", "pon un recordatorio de la llamada de las 17:00 por 20 minutos", 20),
    ("fr-FR", "reminder",
     "mets-moi un rappel s'il te plaît pour 20 minutes, l'appel de 17:00", 20),
    ("it-IT", "reminder", "imposta un promemoria della chiamata delle 17 per 20 minuti", 20),
    ("nl-NL", "reminder",
     "maak een herinnering aan het telefoontje van 17:00 voor 20 minuten", 20),
    ("pt-PT", "reminder", "cria um lembrete da chamada das 17h por 20 minutos", 20),
]

# the same words, with the length of the thing
OF_THE_THING_BESIDE_THE_NOUN = [
    ("en-US", "set a reminder for the meeting at 5 pm for 45 minutes"),
    ("en-US", "set a reminder at 5 pm to run for an hour"),
    ("de-DE", "stelle eine Erinnerung um 17:00 Uhr für eine Stunde zu laufen"),
    ("es-ES", "pon un recordatorio a las 17:00 para correr durante una hora"),
    ("fr-FR", "mets un rappel à 17:00 pour courir pendant une heure"),
]


# a clock time or a day in front of the length names the thing, not the time of the alert
BEHIND_ANOTHER_TIME = [
    ("en-US", "reminder", "remind me about the 5 pm call in 20 minutes", 20),
    ("en-US", "reminder", "remind me to leave for the 3 pm train in 45 minutes", 45),
    ("en-US", "reminder", "remind me that dinner is at 8 in 10 minutes", 10),
    ("en-US", "reminder", "remind me about the meeting at 3 in 90 minutes", 90),
    ("en-US", "alarm", "set an alarm called 9 am meeting in 30 minutes", 30),
    ("en-US", "reminder", "remind me about the friday party in an hour", 60),
    ("en-US", "reminder", "remind me to check the monday report in 10 minutes", 10),
    ("en-US", "event", "add an event called monday review in 2 hours", 120),
    ("en-US", "reminder", "remind me about the friday party in 2 days", 2 * 24 * 60),
    ("de-DE", "reminder", "erinnere mich an den Anruf um 17 Uhr in 20 Minuten", 20),
    ("de-DE", "reminder", "erinnere mich an den Zug um 15 Uhr in 45 Minuten", 45),
    ("de-DE", "reminder", "erinnere mich an die Party am Freitag in einer Stunde", 60),
    ("de-DE", "reminder", "erinnere mich an den Bericht vom Montag in 10 Minuten", 10),
    ("de-DE", "alarm", "stelle einen Alarm namens 9 Uhr Treffen in 30 Minuten", 30),
    ("es-ES", "reminder", "recuérdame la llamada de las 17:00 en 20 minutos", 20),
    ("es-ES", "reminder", "recuérdame la llamada de las 5 de la tarde dentro de 20 minutos", 20),
    ("es-ES", "reminder", "recuérdame el tren de las 15:00 en 45 minutos", 45),
    ("es-ES", "reminder", "recuérdame la fiesta del viernes en una hora", 60),
    ("es-ES", "reminder", "recuérdame revisar el informe del lunes en 10 minutos", 10),
    ("fr-FR", "reminder", "rappelle-moi l'appel de 17h dans 20 minutes", 20),
    ("fr-FR", "reminder", "rappelle-moi le train de 15h dans 45 minutes", 45),
    ("fr-FR", "reminder", "rappelle-moi la fête de vendredi dans une heure", 60),
    ("fr-FR", "reminder", "rappelle-moi de lire le rapport de lundi dans 10 minutes", 10),
    ("nl-NL", "reminder", "herinner me aan het telefoontje van 17:00 over 20 minuten", 20),
    pytest.param("nl-NL", "reminder", "herinner me aan het telefoontje van 17 uur over 20 minuten", 20,
                 marks=pytest.mark.xfail(strict=True, reason="TigreGotico/chronologia#2641")),
    ("nl-NL", "reminder", "herinner me aan de trein van 15:00 over 45 minuten", 45),
    ("nl-NL", "reminder", "herinner me aan het feest van vrijdag over een uur", 60),
    ("nl-NL", "reminder", "herinner me aan het rapport van maandag over 10 minuten", 10),
    ("pt-PT", "reminder", "lembra-me da chamada das 5 da tarde em 20 minutos", 20),
    ("pt-PT", "reminder", "lembra-me da chamada das 17h daqui a 20 minutos", 20),
    ("pt-PT", "reminder", "lembra-me do comboio das 15h daqui a 45 minutos", 45),
    ("pt-PT", "reminder", "lembra-me da festa de sexta daqui a uma hora", 60),
    ("pt-PT", "reminder", "lembra-me de ver o relatório de segunda-feira daqui a 10 minutos", 10),
    ("it-IT", "reminder", "ricordami della chiamata delle 17 tra 20 minuti", 20),
    ("it-IT", "reminder", "ricordami del treno delle 15 tra 45 minuti", 45),
    ("it-IT", "reminder", "ricordami della festa di venerdì tra un'ora", 60),
    ("it-IT", "reminder", "ricordami del rapporto di lunedì tra 10 minuti", 10),
    ("sv-SE", "reminder", "påminn mig om samtalet klockan 17 om 20 minuter", 20),
    ("sv-SE", "reminder", "påminn mig om tåget klockan 15 om 45 minuter", 45),
    ("sv-SE", "reminder", "påminn mig om festen på fredag om en timme", 60),
    ("sv-SE", "reminder", "påminn mig om rapporten på måndag om 10 minuter", 10),
]


# A word inside or behind the length. For each language: sentences about a clock time and
# about a day, lengths of 20 and of 90 minutes from the request, a sentence with a clock
# time, and lengths of the thing.
WORDS_AROUND_THE_LENGTH = {
    "en-US": (
        ["remind me about the 5 pm call {}", "remind me {} about the friday party"],
        ["in about 20 minutes", "in exactly 20 minutes", "in roughly 20 minutes",
         "in another 20 minutes", "20 minutes later", "20 minutes from now",
         "about 20 minutes from now"],
        ["in an hour and a half", "in about an hour and a half"],
        "remind me at 6 pm to run {}",
        ["for about an hour", "for exactly an hour", "for roughly an hour",
         "for an hour and a half"]),
    "de-DE": (
        ["erinnere mich an den Anruf um 17 Uhr {}", "erinnere mich {} an die Party am Freitag"],
        ["in etwa 20 Minuten", "in genau 20 Minuten", "in ungefähr 20 Minuten",
         "in weiteren 20 Minuten", "20 Minuten später"],
        ["in anderthalb Stunden", "in eineinhalb Stunden"],
        "erinnere mich um 18:00 Uhr {} zu laufen",
        ["für etwa eine Stunde", "für genau eine Stunde", "für ungefähr eine Stunde",
         "für anderthalb Stunden"]),
    "es-ES": (
        ["recuérdame la llamada de las 17:00 {}", "recuérdame {} la fiesta del viernes"],
        ["en unos 20 minutos", "en exactamente 20 minutos", "en aproximadamente 20 minutos",
         "en otros 20 minutos", "dentro de unos 20 minutos", "de aquí a 20 minutos",
         "20 minutos después", "20 minutos más tarde"],
        ["en una hora y media", "dentro de una hora y media"],
        "recuérdame a las 18:00 correr {}",
        ["durante exactamente una hora", "durante aproximadamente una hora",
         "durante una hora y media"]),
    "fr-FR": (
        ["rappelle-moi l'appel de 17h {}", "rappelle-moi {} la fête de vendredi"],
        ["dans environ 20 minutes", "dans exactement 20 minutes", "dans à peu près 20 minutes",
         "dans encore 20 minutes", "d'ici 20 minutes"],
        ["dans une heure et demie"],
        "rappelle-moi à 18:00 de courir {}",
        ["pendant environ une heure", "pendant exactement une heure",
         "pendant une heure et demie"]),
    "nl-NL": (
        ["herinner me aan het telefoontje van 17:00 {}",
         "herinner me {} aan het feest van vrijdag"],
        ["over ongeveer 20 minuten", "over precies 20 minuten", "over zo'n 20 minuten",
         "over nog 20 minuten", "20 minuten later"],
        ["over anderhalf uur"],
        "herinner me om 18:00 {} te lopen",
        ["gedurende ongeveer 20 minuten", "gedurende precies 20 minuten",
         "gedurende anderhalf uur"]),
    "pt-PT": (
        ["lembra-me da chamada das 17h {}", "lembra-me {} da festa de sexta"],
        ["daqui a cerca de 20 minutos", "daqui a exatamente 20 minutos",
         "daqui a mais ou menos 20 minutos", "daqui a uns 20 minutos",
         "daqui a outros 20 minutos"],
        ["em uma hora e meia"],
        "lembra-me às 18:00 de correr {}",
        ["durante cerca de uma hora", "durante exatamente uma hora",
         "durante uma hora e meia"]),
    "it-IT": (
        ["ricordami della chiamata delle 17 {}", "ricordami {} della festa di venerdì"],
        ["tra circa 20 minuti", "tra esattamente 20 minuti", "tra più o meno 20 minuti",
         "tra altri 20 minuti", "20 minuti dopo", "20 minuti più tardi"],
        ["tra un'ora e mezza"],
        "ricordami alle 18:00 di correre {}",
        ["per circa un'ora", "per esattamente un'ora", "per un'ora e mezza"]),
    "sv-SE": (
        ["påminn mig om samtalet klockan 17 {}", "påminn mig {} om festen på fredag"],
        ["om ungefär 20 minuter", "om exakt 20 minuter", "om cirka 20 minuter",
         "om ytterligare 20 minuter", "20 minuter senare"],
        ["om en och en halv timme"],
        "påminn mig klockan 18:00 att springa {}",
        ["i ungefär en timme", "i exakt en timme", "i cirka en timme",
         "i ytterligare en timme", "i en och en halv timme"]),
}


@pytest.mark.parametrize("lang, utterance, minutes", [
    (lang, sentence.format(words), minutes)
    for lang, (sentences, short, long, *_) in WORDS_AROUND_THE_LENGTH.items()
    for sentence in sentences
    for minutes, lengths in ((20, short), (90, long)) for words in lengths])
def test_a_word_around_a_length_from_now(run, lang, utterance, minutes):
    alert = _create(run, AFTER, utterance, lang, "reminder")
    assert _due(alert) == (AFTER + dt.timedelta(minutes=minutes), None)


@pytest.mark.parametrize("lang, utterance", [
    (lang, sentence.format(words))
    for lang, (*_, sentence, lengths) in WORDS_AROUND_THE_LENGTH.items() for words in lengths] + [
    ("en-US", "remind me at 6 pm to run for more or less an hour"),
    ("de-DE", "erinnere mich um 18:00 Uhr für mehr oder weniger eine Stunde zu laufen"),
    ("en-US", "remind me at 6 pm to go out and run with the dog for an hour"),
    ("en-US", "remind me to go out and run with the dog for an hour at 6 pm"),
    ("de-DE", "erinnere mich um 18:00 Uhr mit dem Hund in den Park zu gehen für eine Stunde"),
    ("es-ES", "recuérdame a las 18:00 salir a correr con el perro durante una hora"),
    ("fr-FR", "rappelle-moi à 18:00 de sortir courir avec le chien pendant une heure"),
    ("nl-NL", "herinner me om 18:00 met de hond in het park te lopen gedurende een half uur"),
    ("pt-PT", "lembra-me às 18:00 de sair e correr com o cão durante uma hora"),
    ("it-IT", "ricordami alle 18:00 di uscire a correre con il cane per un'ora"),
    ("sv-SE", "påminn mig klockan 18:00 att gå ut och springa med hunden i en timme"),
])
def test_a_word_around_the_length_of_the_thing(run, lang, utterance):
    assert _due(_create(run, AFTER, utterance, lang, "reminder")) == (_march(3, 18), None)


# no word says that the length is that of the thing, or other words stand between
UNDECIDED = [
    ("en-US", "remind me at 6 pm to take the 8 hour pill", 8 * 60),
    ("en-US", "remind me at 6 pm to do a 20 minute workout", 20),
    ("en-US", "remind me at 6 pm to send the 24 hour report", 24 * 60),
    ("en-US", "remind me at 6 pm to take a minute for myself", 1),
    ("en-US", "remind me at 6 pm to run with the dog for not much more than an hour", 60),
    ("de-DE", "erinnere mich um 18 Uhr eine Stunde zu laufen", 60),
    ("de-DE", "erinnere mich um 18:00 Uhr zehn Minuten zu lesen", 10),
    ("de-DE", "erinnere mich um 18:00 Uhr eine Minute zu atmen", 1),
    ("nl-NL", "herinner me om 18:00 een half uur te rusten", 30),
    ("nl-NL", "herinner me om 18:00 tien minuten te lezen", 10),
    ("es-ES", "recuérdame a las 18:00 correr una hora", 60),
    ("es-ES", "recuérdame a las 18:00 correr durante un poco más de una hora", 60),
    ("fr-FR", "rappelle-moi à 18:00 de courir une heure", 60),
    ("fr-FR", "rappelle-moi à 18:00 de courir pendant un peu plus d'une heure", 60),
    ("pt-PT", "lembra-me às 18:00 de descansar meia hora", 30),
    ("it-IT", "ricordami alle 18:00 di correre un'ora", 60),
    ("sv-SE", "påminn mig klockan 18:00 att springa en timme", 60),
]


@pytest.mark.parametrize("lang, utterance, minutes", UNDECIDED)
def test_an_undecided_length_counts_from_now(run, lang, utterance, minutes):
    """Never a third time, such as ten past six for "18:00 Uhr zehn Minuten"."""
    alert = _create(run, AFTER, utterance, lang, "reminder")
    assert _due(alert) == (AFTER + dt.timedelta(minutes=minutes), None)


@pytest.mark.xfail(strict=True, reason="a length without a \"for\" hides the clock (#646)")
@pytest.mark.parametrize("lang, utterance, _", UNDECIDED)
def test_an_undecided_length_keeps_the_clock_time(run, lang, utterance, _):
    assert _due(_create(run, AFTER, utterance, lang, "reminder")) == (_march(3, 18), None)


@pytest.mark.xfail(strict=True, reason="a length beside the noun \"reminder\" hides the clock (#646)")
@pytest.mark.parametrize("lang, utterance", OF_THE_THING_BESIDE_THE_NOUN)
def test_a_reminder_noun_with_the_length_of_the_thing(run, lang, utterance):
    assert _due(_create(run, AFTER, utterance, lang, "reminder")) == (_march(3, 17), None)


@pytest.mark.parametrize("lang, kind, utterance, minutes", FROM_NOW + BEHIND_ANOTHER_TIME + FOR_NEAR_A_LENGTH_FROM_NOW)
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


@pytest.mark.parametrize("utterance, due", [
    ("remind me in 3 days at 9 am to pay", _march(6, 9)),
    ("remind me in two weeks at 9 am to pay", _march(17, 9)),
    ("remind me an hour before 5 pm to leave", _march(3, 16)),
    ("remind me one hour after 5 pm to leave", _march(3, 18)),
    ("remind me 2 days before friday to pay", _march(4, 0)),
])
def test_a_length_and_a_clock_that_are_one_time(run, utterance, due):
    assert _create(run, AFTER, utterance, kind="reminder").expiration == due


def test_the_seconds_of_the_clock(run):
    now = AFTER.replace(second=27, microsecond=345678)
    alert = _create(run, now, "remind me about the 5 pm call in 20 minutes", kind="reminder")
    assert abs(alert.expiration - now - dt.timedelta(minutes=20)) < dt.timedelta(seconds=1)


@pytest.mark.parametrize("lang, utterance, length", [
    ("en-US", "add an event on friday at 9 am for 3 days", "3 days"),
    ("en-US", "add an event on friday at 9 am for 36 hours", "36 hours"),
    ("en-US", "add an event on friday at 9 am for 24 hours", "24 hours"),
    ("de-DE", "erstelle einen Termin am Freitag um 9:00 Uhr für 3 Tage", "3 tage"),
    ("es-ES", "añade un evento el viernes a las 9:00 de la mañana durante 3 días", "3 días"),
    ("fr-FR", "ajoute un événement vendredi à 9:00 du matin pendant 3 jours", "3 jours"),
    ("nl-NL", "maak een afspraak vrijdag om 9:00 in de ochtend gedurende 3 dagen", "3 dagen"),
    ("pt-PT", "adiciona um evento na sexta-feira às 9:00 da manhã durante 3 dias", "3 dias"),
])
def test_an_event_of_some_days_has_no_end(run, lang, utterance, length):
    """With an end, the skill would ring on each day until then."""
    alert = _create(run, AFTER, utterance, lang, "event")
    assert (alert.expiration, alert.until) == (_march(6, 9), None)
    assert length in alert.alert_name.lower()


def test_an_event_from_now(run):
    alert = _create(run, AFTER, "add an event in 2 hours for one hour", kind="event")
    assert alert.expiration == _march(3, 15, 4) and "1 hour" in alert.alert_name


def test_an_event_in_some_days_keeps_its_length(run):
    alert = _create(run, AFTER, "add an event in 2 days at 9 am for one hour", kind="event")
    assert (alert.expiration, alert.until) == (_march(5, 9), _march(5, 10))


@pytest.mark.parametrize("kind, answer, due", [
    ("reminder", "tomorrow at 9 am for one hour", _march(4, 9)),
    ("reminder", "in 2 hours", _march(3, 15, 4)),
    ("alarm", "in 2 hours", _march(3, 15, 4)),
    ("alarm", "for 2 hours from now", _march(3, 15, 4)),
])
def test_the_answer_to_what_time(run, kind, answer, due):
    assert _create(run, AFTER, f"set an {kind}", kind=kind, answer=answer).expiration == due


@pytest.mark.parametrize("lang, utterance, due", [
    ("en-US", "wake me up tomorrow and every weekday at 7 am", _march(4, 7)),
    ("en-US", "set an alarm tomorrow and every weekday at 7 pm", _march(4, 19)),
    ("en-US", "set an alarm on friday and every weekend at 9:30 am", _march(6, 9, 30)),
    ("en-US", "set an alarm tomorrow and every weekday at noon", _march(4, 12)),
    ("de-DE", "weck mich morgen und jeden tag um 7 uhr", _march(4, 7)),
    ("es-ES", "despiértame mañana y todos los días a las 7", _march(4, 7)),
    ("fr-FR", "réveille-moi demain et tous les jours à 7h", _march(4, 7)),
    ("nl-NL", "maak me morgen en elke dag om 7 uur wakker", _march(4, 7)),
    ("sv-SE", "väck mig imorgon och varje vardag klockan 7", _march(4, 7)),
])
def test_a_first_day_before_the_repeat(run, lang, utterance, due):
    assert _create(run, AFTER, utterance, lang).expiration == due


def test_a_number_that_is_no_clock_time_behind_the_repeat(run):
    assert _create(run, AFTER, "remind me tomorrow and every weekday to water 3 plants",
                   kind="reminder").expiration == _march(4, 0)


@pytest.mark.xfail(strict=True, reason="OpenVoiceOS/ovos-skill-alerts#702")
@pytest.mark.parametrize("utterance, due", [
    ("remind me every day until friday at 7 pm to call mum", _march(3, 19)),
    ("remind me tomorrow and every day until friday at 7 pm to call mum", _march(4, 19)),
    ("remind me every day from tomorrow until friday at 7 am", _march(4, 7)),
])
def test_the_clock_time_behind_the_end_day(run, utterance, due):
    assert _create(run, AFTER, utterance, kind="reminder").expiration == due


@pytest.mark.xfail(strict=True, reason="OpenVoiceOS/ovos-skill-alerts#703")
def test_the_week_in_each_day_of_the_week_is_no_length(run):
    alert = _create(run, AFTER, "réveille-moi tous les jours de la semaine à 7h", "fr-FR")
    assert alert.expiration == _march(4, 7)


@pytest.mark.xfail(strict=True, reason="OpenVoiceOS/ovos-skill-alerts#616")
def test_all_working_days_are_not_all_days(run):
    alert = _create(run, AFTER, "despiértame todos los días laborables a las 7", "es-ES")
    assert alert.repeat_days == WEEKDAYS


@pytest.mark.xfail(strict=True, reason="OpenVoiceOS/ovos-skill-alerts#705")
@pytest.mark.parametrize("lang, utterance, answer", [
    ("de-DE", "weck mich jeden Werktag um 7 Uhr", "um 9 Uhr"),
    ("de-DE", "weck mich morgen und jeden Werktag um 7 Uhr", None),
    ("nl-NL", "maak me elke werkdag om 7 uur wakker", "om 9 uur"),
    ("nl-NL", "maak me morgen en elke werkdag om 7 uur wakker", None),
])
def test_each_working_day_keeps_the_clock_time(run, lang, utterance, answer):
    """The answer is for a question that the skill must not ask."""
    alert = _create(run, AFTER, utterance, lang, answer=answer)
    assert (alert.repeat_days, alert.expiration) == (WEEKDAYS, _march(4, 7))


@pytest.mark.xfail(strict=True, reason="OpenVoiceOS/ovos-skill-alerts#706")
def test_a_part_of_the_day_before_the_repeat(run):
    alert = _create(run, AFTER, "set an alarm tomorrow morning and every weekday at 7")
    assert alert.expiration == _march(4, 7)


@pytest.mark.parametrize("lang, utterance", [
    pytest.param("de-DE", "stelle einen Wecker jeden Montagmorgen um 7 Uhr",
                 marks=pytest.mark.xfail(strict=True, reason="a weekday and a part of the day "
                                                             "in one word (#639)")),
    ("nl-NL", "zet een wekker elke maandagochtend om 7 uur"),
])
def test_a_weekday_with_a_part_of_the_day_in_one_word(run, lang, utterance):
    assert _due(_create(run, AFTER, utterance, lang)) == (_march(9, 7), MON)


@pytest.mark.parametrize("lang, utterance, answer", [
    ("en-US", "remind me every monday to run for an hour", "at 6 pm"),
    pytest.param("nl-NL", "herinner me elke maandag een uur te lopen", "om 18:00",
                 marks=pytest.mark.xfail(strict=True, reason="\"een uur\" is read as one o'clock "
                                                             "(TigreGotico/chronologia#2639)")),
])
def test_a_repeat_and_a_length_ask_for_the_time(run, lang, utterance, answer):
    assert _due(_create(run, AFTER, utterance, lang, "reminder", answer)) == (_march(9, 18), MON)


@pytest.mark.parametrize("answer, hour", [("6 pm", 18), ("in 2 hours", 15)])
def test_the_end_follows_the_answer(run, answer, hour):
    """At 13:04 the start at noon is over, so the skill asks for the time."""
    alert = _create(run, AFTER, "add an event today at 12 for 3 hours", kind="event", answer=answer)
    assert alert.expiration.hour == hour
    assert alert.until - alert.expiration == dt.timedelta(hours=3)
