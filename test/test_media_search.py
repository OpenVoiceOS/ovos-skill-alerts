"""The alarm asks the OCP pipeline for media, and the pipeline asks every source."""
import pytest
from ovos_bus_client.message import Message
from ovos_utils.fakebus import FakeBus
from ovos_utils.ocp import PlayerState, TrackState

from ovos_skill_alerts.util import AlertType
from ovos_skill_alerts.util.alert import Alert
from ovos_skill_alerts.util.media import ocp_query, ocp_request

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


@pytest.mark.parametrize("topic, state, started", [
    ("ovos.common_play.player.state", PlayerState.PLAYING, True),
    ("ovos.common_play.track.state", TrackState.PLAYING_AUDIO, True),
    ("ovos.common_play.track.state", TrackState.QUEUED_AUDIO, False),
    ("ovos.common_play.player.state", PlayerState.STOPPED, False),
])
def test_playback_is_a_success_when_the_player_says_so(monkeypatch, topic, state, started):
    monkeypatch.setattr("ovos_skill_alerts.util.media.PLAY_TIMEOUT", 0.2)
    bus, played = FakeBus(), []

    def player(message):
        played.append(message.data["media"]["uri"])
        bus.emit(message.forward(topic, {"state": state}))

    bus.on("ovos.common_play.play", player)
    alarm = Alert.create(alert_name="alarm", alert_type=AlertType.ALARM)
    alarm.ocp_request = dict(BEST)
    assert ocp_request(alarm, bus) is started
    assert played == [BEST["uri"]]
