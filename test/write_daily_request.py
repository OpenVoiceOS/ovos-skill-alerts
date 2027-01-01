"""Writes daily_request.voc: the words that may stand in front of a "daily alarm".

Most words come from the create intents of the locale: what stands there in front of
the alarm, the reminder or the timer. Run it after a change of these intents or of OWN:

    python test/write_daily_request.py
"""
import re
from pathlib import Path

from ovos_spec_tools.expansion import expand

LOCALE = Path(__file__).parent.parent / "locale"
HEADER = "# Written by test/write_daily_request.py. Do not edit\n"
# the words for the alert that each intent creates
CREATED = {"create_alarm": ("everyday_alert", "alarm"),
           "create_reminder": ("everyday_alert", "reminder", "alert"),
           "create_timer": ("timer",)}
# A verb of these intents that reminds: da "husk at slette den daglige alarm"
REMINDS = {"husk"}
# Words that no create intent has in this place.
# First line: in another file of the locale, or an article.
# Second line: "my" and "new".
# Third line: a form with a source in SOURCES.
OWN = {
    "ca-ES": ("el, la, l', vull, necessito",
              "meva, meu",
              "posa'm"),
    "cs-CZ": ("naplánuj, prosím",
              "můj, moje"),
    "da-DK": ("den, det, kan du, vil have",
              "mit, nyt"),
    "es-CO": ("ponga, programe, agende, necesito, la, nueva, puedes, podrías",
              "mi",
              "ponme"),
    "es-ES": ("el, la, nueva, puedes, podrías",
              "mi",
              "ponme"),
    "eu-ES": ("bat, jarri",
              "nire"),
    "fi-FI": ("haluan, tarvitsen",
              "minun"),
    "fr-FR": ("moi, le, la, l', je, veux, règle, peux-tu, pourrais-tu, mettre",
              "mon, ma, nouvel"),
    "gl-ES": ("o, a, nova",
              "meu, miña",
              "ponme"),
    "it-IT": ("il, la, l', metti, nuova, voglio, impostare",
              "mio, mia"),
    "nb-NO": ("legg til, vil ha, et, den, det, klokken, kan du",
              "min, mitt, mi, nytt"),
    "nl-NL": ("plan, me, de, het, stel",
              "mijn",
              "zet om"),
    "pl-PL": ("zaplanuj, proszę",
              "mój, moje"),
    "pt-BR": ("nova, põe, bota",
              "minha"),
    "pt-PT": ("marca, quero, uma, o, a, nova",
              "meu, minha"),
    "ru-RU": ("запланируй, пожалуйста, установи",
              "мой, моё"),
    "sv-FI": ("skapa, boka, vill ha, den, det, kan du, ställa",
              "min, mitt"),
    "sv-SE": ("planera, boka, vill ha, den, det, kan du",
              "min, mitt"),
}
SOURCES = {
    "ponme, es": "https://www.udep.edu.pe/castellanoactual/duda-resuelta-pronombres-encliticos/",
    "ponme, gl": "https://revistas.uned.es/index.php/RLLCGV/article/download/5913/5640/9494",
    "posa'm": "https://ca.wikipedia.org/wiki/Pronom_feble",
    "zet om (9:00 een wekker)": "https://inburgering.org/nl/grammar/direct-object-placement",
    "my, ca": "https://ca.wikipedia.org/wiki/Possessiu",
    "my, cs": "https://cs.wikipedia.org/wiki/Zájmeno",
    "my, da": "https://da.wikipedia.org/wiki/Ejestedord",
    "my, es": "https://es.wikipedia.org/wiki/Posesivo",
    "my, eu": "https://eu.wikipedia.org/wiki/Euskal_gramatika",
    "my, fi": "https://fi.wikipedia.org/wiki/Possessiivisuffiksi",
    "my, fr": "https://fr.wikipedia.org/wiki/Déterminant_possessif_en_français",
    "my, it": "https://it.wikipedia.org/wiki/Aggettivo_possessivo",
    "my, nb": "https://no.wikipedia.org/wiki/Determinativ",
    "my, nl": "https://nl.wikipedia.org/wiki/Bezittelijk_voornaamwoord",
    "my, pl": "https://pl.wikipedia.org/wiki/Zaimek",
    "my, pt": "https://pt.wikipedia.org/wiki/Pronome_possessivo",
    "my, ru": "https://ru.wikipedia.org/wiki/Местоимение",
    "my, sv": "https://sv.wikipedia.org/wiki/Pronomen",
}


def lines(path: Path) -> list:
    """The entries of a locale file."""
    text = path.read_text(encoding="utf-8").lower().splitlines() if path.exists() else []
    return [line.strip() for line in text if line.strip() and not line.startswith("#")]


def words_of_the_intents(folder: Path) -> set:
    """The words in front of the alert in the create intents of a locale."""
    words = set()
    for intent, resources in CREATED.items():
        names = [name for resource in resources for name in lines(folder / f"vocab/{resource}.voc")]
        names = "|".join(re.escape(name) for name in sorted(names, key=len, reverse=True))
        for template in lines(folder / f"intent/{intent}.intent"):
            for sentence in expand(template):
                front = re.split(rf"(?<!\w)(?:{names})(?!\w)", sentence, maxsplit=1)
                if len(front) > 1 and "{" not in front[0]:
                    words.update(re.findall(r"[^\s,]+", front[0]))
    return words


def daily_request(lang: str) -> str:
    """The text of daily_request.voc."""
    own = [word.strip() for line in OWN[lang] for word in line.split(",") if word.strip()]
    return HEADER + "\n".join(sorted((words_of_the_intents(LOCALE / lang) | set(own)) - REMINDS)) + "\n"


if __name__ == "__main__":
    for lang in OWN:
        (LOCALE / lang / "vocab/daily_request.voc").write_text(daily_request(lang), encoding="utf-8")
