"""A request to change the sound of an alarm named by its priority is a media request.

Portuguese ships no `prioridade` line in `change_media_properties.blacklist`.
en-US blacklists `priority` there. The difference is deliberate: the word would
exclude the requests below.
"""
import pytest

from test_known_intent_ties import LOCALES, _lines, build_container


@pytest.fixture(scope="module", params=["pt-PT", "pt-BR"])
def lang_and_container(request):
    container = build_container(request.param)
    for path in (LOCALES / request.param / "blacklist").glob("*.blacklist"):
        container.exclude_keywords(path.stem, _lines(path))
    return request.param, container


UTTERANCES = {
    "pt-PT": "muda o som do meu alarme de prioridade alta para música",
    "pt-BR": "mude o som do meu alarme de prioridade alta para música",
}


def test_media_request_for_a_priority_alarm(lang_and_container):
    lang, container = lang_and_container
    assert container.calc_intent(UTTERANCES[lang])["name"] == "change_media_properties"
