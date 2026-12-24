"""The alarm asks the OCP pipeline for media, and the pipeline asks every source."""
import pytest
from ovos_bus_client.message import Message
from ovos_utils.fakebus import FakeBus

from ovos_skill_alerts.util.media import ocp_query

BEST = {"title": "Orion", "uri": "http://music.example/orion.mp3"}


def _search(best, **data):
    """The result of a search, and the search message that the pipeline got."""
    bus, seen = FakeBus(), []

    def pipeline(message):
        seen.append(message)
        bus.emit(message.response({"results": [best] if best else [], "best": best}))

    bus.on("ovos.common_play.search", pipeline)
    request = Message("create_alarm.intent", {"lang": "pt-PT", **data}, {"lang": "pt-PT"})
    return ocp_query("metallica", request, bus), seen[0].data


@pytest.mark.parametrize("best", [BEST, None])
def test_the_best_result_of_the_pipeline_is_used(best):
    assert _search(best)[0] == best


@pytest.mark.parametrize("mediakind, utterance", [
    ("música", "música metallica"),
    ("jazz às sete", "metallica"),
])
def test_the_pipeline_gets_the_phrase_the_language_and_the_kind(mediakind, utterance):
    assert _search(BEST, mediakind=mediakind)[1] == {
        "query": "metallica", "utterance": utterance, "lang": "pt-PT"}
