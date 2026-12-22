from ovos_number_parser import pronounce_number
from ovos_skill_alerts.util.locale import spoken_number


def test_numtag_writes_persian():
    assert spoken_number(3, "fa-IR") == "سه"


def test_an_ordinals_use_the_number_parser():
    # numtag writes no Aragonese ordinal and raises UnsupportedFormError
    assert spoken_number(3, "an", ordinal=True) == pronounce_number(3, lang="an", ordinals=True)


def test_numtag_writes_occitan_ordinals():
    # numtag #883: Alibèrt/IEAA principis §36 p.37; Carrera p.12
    assert spoken_number(3, "oc-FR", ordinal=True) == "tresen"
