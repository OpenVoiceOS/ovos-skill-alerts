import time
from typing import Callable, Optional

from ovos_utils.log import LOG
from ovos_utils.ocp import MediaState, PlayerState, TrackState
from ovos_bus_client import Message, MessageBusClient
from ovos_bus_client.apis.ocp import OCPInterface
from ovos_bus_client.session import SessionManager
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

PLAYING_TRACK = {
    TrackState.PLAYING_SKILL, TrackState.PLAYING_AUDIOSERVICE,
    TrackState.PLAYING_VIDEO, TrackState.PLAYING_AUDIO,
    TrackState.PLAYING_MPRIS, TrackState.PLAYING_WEBVIEW}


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


# in the context of what this skill asks of the player, to tell it from a person
OWN_REQUEST = {"alert_media": True}


def stop_media(bus: MessageBusClient):
    """Stop the player for this skill, not for a person."""
    bus.emit(Message("ovos.common_play.stop", {}, dict(OWN_REQUEST)))


def _is_local(message: Message) -> bool:
    """Whether the message is from this device, not from a satellite."""
    return SessionManager.get(message).session_id == "default"


class MediaPlayback:
    """The media of an alert, from the play request to its end."""

    def __init__(self, media: dict, bus: MessageBusClient):
        self.bus = bus
        self.playing = False
        self.failed = False
        self.ended_by_user = False
        self.player_answers = True
        self._handlers = {
            "ovos.common_play.player.state": self._on_player_state,
            "ovos.common_play.track.state": self._on_track_state,
            "ovos.common_play.media.state": self._on_media_state,
            "ovos.common_play.stop": self._on_stop,
            "ovos.common_play.play": self._on_play,
        }
        for topic, handler in self._handlers.items():
            bus.on(topic, handler)
        try:
            OCPInterface(bus).play([media], source_message=Message("", {}, dict(OWN_REQUEST)))
        except Exception:
            LOG.exception("The media of the alert cannot be sent to the player")
            self.failed = True

    # the player also obeys the default session only

    def _on_stop(self, message: Message):
        if not message.context.get("alert_media") and _is_local(message):
            self.ended_by_user = True

    def _on_play(self, message: Message):
        # a skill that streams its own track also sends this, with no utterance
        if message.data.get("utterance") and _is_local(message):
            self.ended_by_user = True

    def _on_player_state(self, message: Message):
        state = message.data.get("state")
        if state == PlayerState.PLAYING:
            self.playing = not self.failed
        elif state == PlayerState.STOPPED:
            self.playing = False

    def _on_track_state(self, message: Message):
        if message.data.get("state") in PLAYING_TRACK:
            self.playing = not self.failed

    def _on_media_state(self, message: Message):
        # A player can say PLAYING before or after it finds a dead address, so
        # an error is final.
        state = message.data.get("state")
        if state == MediaState.INVALID_MEDIA:
            self.failed = True
        if state in (MediaState.INVALID_MEDIA, MediaState.END_OF_MEDIA):
            self.playing = False

    def wait_for_start(self, is_wanted: Callable[[], bool]):
        """Wait until the media plays, fails or is not wanted any more."""
        end = time.monotonic() + PLAY_TIMEOUT
        while is_wanted() \
                and not (self.playing or self.failed or self.ended_by_user) \
                and time.monotonic() < end:
            time.sleep(0.1)

    def check_player(self):
        """A player that died sends no state, so ask it."""
        self.player_answers = self.bus.wait_for_response(
            Message("ovos.common_play.ping"), "ovos.common_play.pong") is not None

    @property
    def is_silent(self) -> bool:
        return not (self.playing and self.player_answers)

    def close(self):
        """Stop listening to the player; the media plays on."""
        for topic, handler in self._handlers.items():
            self.bus.remove(topic, handler)

    def stop(self):
        """Stop the media, or keep it from starting late."""
        self.close()
        stop_media(self.bus)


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
    
