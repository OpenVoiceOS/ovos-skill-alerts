from ovos_number_parser import pronounce_number
from ovos_skill_alerts.util.locale import spoken_number


def test_language_without_numtag_writer_uses_the_number_parser():
    assert spoken_number(3, "fa-IR") == "سه"


def test_form_without_numtag_writer_uses_the_number_parser():
    # numtag writes no Aragonese ordinal and raises UnsupportedFormError
    assert spoken_number(3, "an", ordinal=True) == pronounce_number(3, lang="an", ordinals=True)


def test_numtag_writes_occitan_ordinals():
    # IEA, Gramatica occitana, §36, pp. 36-37: lists "tèrç | tresen" and recommends the suffix -en
    assert spoken_number(3, "oc-FR", ordinal=True) == "tresen"
