from ovos_skill_alerts.util.locale import spoken_number


def test_language_without_numtag_writer_uses_the_number_parser():
    assert spoken_number(3, "fa-IR") == "سه"


def test_form_without_numtag_writer_uses_the_number_parser():
    # numtag 0.60.0a4 writes Occitan cardinals only, and raises a plain ValueError
    assert spoken_number(3, "oc-FR", ordinal=True) == "tresen"
