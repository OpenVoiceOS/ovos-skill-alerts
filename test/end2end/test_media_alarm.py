"""An alarm that plays media, from the request to the player.

The OCP pipeline and its search are the real ones. A stand-in plays the part of
the media player.
"""
import datetime as dt
import time
from unittest import TestCase
from unittest.mock import patch

from ovos_bus_client.message import Message
from ovos_bus_client.session import Session
from ovos_config.locale import get_default_tz
from ovos_utils.ocp import MediaType, PlaybackType, PlayerState
from ovos_workshop.decorators.ocp import ocp_search
from ovos_workshop.skills.common_play import OVOSCommonPlaybackSkill
from ovoscope import LEAN_DEFAULT_PIPELINE, get_minicroft

from ._wait_trained import wait_for_minicroft_ready

SKILL_ID = "ovos-skill-alerts.openvoiceos"
MUSIC_ID = "music.test"
LANG = "en-US"
PIPELINE = [stage for stage in LEAN_DEFAULT_PIPELINE
            if "padatious" not in stage] + [
    "ovos-padacioso-pipeline-plugin-low",
    "ovos-ocp-pipeline-plugin-low",
]


class MusicSkill(OVOSCommonPlaybackSkill):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, supported_media=[MediaType.MUSIC], **kwargs)

    @ocp_search()
    def search(self, phrase, media_type=MediaType.GENERIC):
        for title, confidence in (("Fade to Black", 60), ("Orion", 90)):
            if "metallica" in phrase:
                yield {"title": title, "artist": "Metallica",
                       "uri": f"http://music.example/{title}.mp3",
                       "match_confidence": confidence,
                       "media_type": MediaType.MUSIC,
                       "playback": PlaybackType.AUDIO,
                       "skill_id": self.skill_id}


class TestMediaAlarm(TestCase):

    @classmethod
    def setUpClass(cls):
        cls.croft = get_minicroft([SKILL_ID], default_pipeline=PIPELINE,
                                  extra_skills={MUSIC_ID: MusicSkill},
                                  enable_event_scheduler=True,
                                  wait_for_trained=False)
        wait_for_minicroft_ready(cls.croft)
        cls.skill = cls.croft.plugin_skills[SKILL_ID].instance
        cls.bus = cls.croft.bus
        cls.bus.on("ovos.common_play.ping",
                   lambda m: cls.bus.emit(m.reply("ovos.common_play.pong")))

    @classmethod
    def tearDownClass(cls):
        cls.croft.stop()

    def setUp(self):
        self.played, self.stopped = [], []
        self.player_works = True
        self._on("ovos.common_play.play", self._play)
        self._on("ovos.common_play.stop", self.stopped.append)
        self.addCleanup(self._remove_alarms)

    def _on(self, topic, handler):
        self.bus.on(topic, handler)
        self.addCleanup(self.bus.remove, topic, handler)

    def _play(self, message):
        self.played.append(message.data)
        if self.player_works:
            self.bus.emit(message.forward("ovos.common_play.player.state",
                                          {"state": PlayerState.PLAYING}))

    def _alarms(self):
        from ovos_skill_alerts.util import AlertType
        return self.skill._get_alerts_list(AlertType.ALARM)

    def _remove_alarms(self):
        manager = self.skill.alert_manager
        for alarm in [*self._alarms(), *manager.active_alerts.values()]:
            self.skill._dismiss_alert(alarm.ident)

    def _wait(self, condition, seconds=20):
        end = time.time() + seconds
        while not condition() and time.time() < end:
            time.sleep(0.1)
        return condition()

    def _ask(self, *answers):
        """Ask for a music alarm; ``answers`` are the replies to the questions."""
        session = Session("media-alarm", lang=LANG)
        session.pipeline = PIPELINE
        with patch.object(self.skill, "get_response", side_effect=answers):
            self.bus.emit(Message(
                "recognizer_loop:utterance",
                {"utterances": ["set an alarm that plays music at 6 am"], "lang": LANG},
                {"session": session.serialize()}))
            self._wait(self._alarms)
        return self._alarms()

    def _ring(self, media):
        from ovos_skill_alerts.util import AlertType
        from ovos_skill_alerts.util.alert import Alert
        alarm = Alert.create(
            expiration=dt.datetime.now(get_default_tz()) + dt.timedelta(seconds=2),
            alert_name="wake up", alert_type=AlertType.ALARM, lang=LANG)
        alarm.ocp_request = media
        self.skill.alert_manager.add_alert(alarm)
        return alarm

    def test_the_alarm_gets_the_best_result_and_plays_it(self):
        alarms = self._ask("metallica")
        self.assertEqual([a.expiration.hour for a in alarms], [6])
        self.assertEqual(alarms[0].ocp_request["title"], "Orion")
        self.assertEqual(alarms[0].ocp_request["uri"], "http://music.example/Orion.mp3")

        with patch("ovos_skill_alerts.play_audio") as alarm_sound:
            alarm = self._ring(alarms[0].ocp_request)
            self.assertTrue(self._wait(lambda: self.played))
            time.sleep(3)
            self.assertEqual(self.played[0]["media"]["uri"],
                             "http://music.example/Orion.mp3")
            alarm_sound.assert_not_called()
            self.skill._dismiss_alert(alarm.ident)
        self.assertEqual(len(self.stopped), 1)

    def test_a_search_with_no_result_asks_again(self):
        alarms = self._ask("nothing that exists", "metallica")
        self.assertEqual(alarms[0].ocp_request["title"], "Orion")

    def test_the_alarm_sound_rings_when_the_media_does_not_play(self):
        self.player_works = False
        with patch("ovos_skill_alerts.play_audio") as alarm_sound:
            self._ring({"title": "Gone", "uri": "http://music.example/gone.mp3"})
            self.assertTrue(self._wait(lambda: alarm_sound.called, 40))
        self.assertEqual(len(self.played), 1)
