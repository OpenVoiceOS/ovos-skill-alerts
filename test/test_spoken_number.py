from ovos_skill_alerts.util.locale import spoken_number


def test_persian_numbers():
    assert spoken_number(3, "fa-IR") == "سه"


def test_occitan_ordinals():
    # IEA, Gramatica occitana, §36, pp. 36-37: lists "tèrç | tresen" and recommends the suffix -en
    assert spoken_number(3, "oc-FR", ordinal=True) == "tresen"
