from threading import Event
from typing import Optional

from ovos_utils.log import LOG
from ovos_utils.ocp import PlayerState, TrackState
from ovos_bus_client import Message, MessageBusClient
from ovos_bus_client.apis.ocp import OCPInterface
from ovos_bus_client.util import get_message_lang

from ovos_skill_alerts.util.alert import Alert
from ovos_skill_alerts.util.locale import locale_voc_match, voc_match


# OCP media types with a media_<type>.voc, the most specific first: an
# audiobook is spoken as "livro de áudio", which also holds the audio word.
MEDIA_TYPES = ("audiobook", "podcast", "music", "radio", "news", "video",
               "audio")


# A search with no answer takes the OCP pipeline 15 s, and 18 s more for its
# fallback search.
SEARCH_TIMEOUT = 45
PLAY_TIMEOUT = 10

# What a player reports when a track starts.
PLAYING = {
    "ovos.common_play.player.state": {PlayerState.PLAYING},
    "ovos.common_play.track.state": {
        TrackState.PLAYING_SKILL, TrackState.PLAYING_AUDIOSERVICE,
        TrackState.PLAYING_VIDEO, TrackState.PLAYING_AUDIO,
        TrackState.PLAYING_MPRIS, TrackState.PLAYING_WEBVIEW},
}


def ocp_query(phrase: str, message: Message,
              bus: MessageBusClient) -> Optional[dict]:
    """The best media for the phrase, or None.

    The OCP pipeline does the search: only it reaches the MediaProvider
    plugins as well as the OCP skills.
    """
    utterance = phrase
    if get_ocp_media_type(message) != "generic":
        # the pipeline reads the kind of media from the utterance
        kind = message.data.get("mediakind") or message.data["media"]
        utterance = f"{kind} {phrase}"
    response = bus.wait_for_response(
        message.forward("ovos.common_play.search",
                        {"query": phrase, "utterance": utterance,
                         "lang": get_message_lang(message)}),
        timeout=SEARCH_TIMEOUT)
    return response.data["best"] if response else None


def ocp_request(alert: Alert, bus: MessageBusClient) -> bool:
    """Play the media of the alert; True when the player starts it."""
    started = Event()

    def on_state(message: Message):
        if message.data.get("state") in PLAYING[message.msg_type]:
            started.set()

    for topic in PLAYING:
        bus.on(topic, on_state)
    try:
        OCPInterface(bus).play([alert.ocp_request])
        success = started.wait(PLAY_TIMEOUT)
    finally:
        for topic in PLAYING:
            bus.remove(topic, on_state)
    LOG.debug(f"OCP request success: {success}")
    return success


def get_ocp_media_type(message: Message) -> str:
    """The OCP media type the user named, or "generic".

    The intents fill the ``{mediakind}`` slot; ``media`` is the older key.
    """
    lang = get_message_lang(message)
    spoken = message.data.get("mediakind") or message.data.get("media")
    for type_ in MEDIA_TYPES:
        if locale_voc_match(spoken, f"media_{type_}", lang):
            return type_
    return "generic"


def get_media_source_from_intent(message: Message):
    """Where the requested sound comes from: "file", "ocp" or None.

    The ``file`` and ``ocp`` keys come from the intent. A ``{mediakind}`` slot
    holding a media kind ("the radio") is an OCP search, and one holding a
    recording word ("a recording") names a file. With no slot the utterance
    decides in the same way. A phrasing that names neither has no source.
    """
    if message.data.get("file"):
        return "file"
    if message.data.get("ocp"):
        return "ocp"
    lang = get_message_lang(message)
    spoken = message.data.get("mediakind") or message.data.get("utterance")
    if any(locale_voc_match(spoken, f"media_{type_}", lang)
           for type_ in MEDIA_TYPES if type_ != "audio"):
        return "ocp"
    if locale_voc_match(spoken, "playable", lang):
        return "file"
    return "ocp" if message.data.get("mediakind") else None


def validate_ocp_response(response):
    if voc_match(response, "cancel"):
        return None
    
