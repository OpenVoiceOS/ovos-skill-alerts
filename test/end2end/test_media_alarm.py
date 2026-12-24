"""An alarm that plays media, from the request to the player.

The OCP pipeline and its search are the real ones. A stand-in plays the part of
the media player.
"""
import datetime as dt
import time
from copy import deepcopy
from threading import Event, Thread, Timer
from unittest import TestCase
from unittest.mock import Mock, patch

from ovos_bus_client.message import Message
from ovos_bus_client.session import Session
from ovos_config.locale import get_default_tz
from ovos_utils.ocp import MediaState, MediaType, PlaybackType, PlayerState, TrackState
from ovos_workshop.decorators.ocp import ocp_search
from ovos_workshop.skills.common_play import OVOSCommonPlaybackSkill
from ovoscope import LEAN_DEFAULT_PIPELINE, get_minicroft

from ._wait_trained import wait_for_minicroft_ready

SKILL_ID = "ovos-skill-alerts.openvoiceos"
MUSIC_ID = "music.test"
LANG = "en-US"
MEDIA = {"title": "Gone", "uri": "http://music.example/gone.mp3"}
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

    @classmethod
    def tearDownClass(cls):
        cls.croft.stop()

    def setUp(self):
        # what happened, in order: play, stop, sound, card
        self.log, self.played = [], []
        self.player_answers = True
        self.reports = [(0, "player", PlayerState.PLAYING)]
        self._on("ovos.common_play.ping", self._pong)
        self._on("ovos.common_play.play", self._play)
        self._on("ovos.common_play.stop", lambda m: self.log.append("stop"))
        self._patch("ovos_skill_alerts.play_audio", side_effect=self._sound)
        self._patch("ovos_skill_alerts.util.media.PLAY_TIMEOUT", 3)
        show = self.skill._display_expiration
        self._patch("ovos_skill_alerts.AlertSkill._display_expiration",
                    side_effect=lambda alert: (self.log.append("card"), show(alert)))
        self.addCleanup(self._remove_alarms)

    def _patch(self, target, *args, **kwargs):
        patcher = patch(target, *args, **kwargs)
        self.addCleanup(patcher.stop)
        return patcher.start()

    def _sound(self, path):
        self.log.append("sound")
        return Mock()

    def _pong(self, message):
        if self.player_answers:
            self.bus.emit(message.reply("ovos.common_play.pong"))

    def _on(self, topic, handler):
        self.bus.on(topic, handler)
        self.addCleanup(self.bus.remove, topic, handler)

    def _play(self, message):
        self.log.append("play")
        self.played.append(message.data["media"]["uri"])
        for delay, kind, state in self.reports:
            if not delay:  # the player reports from inside the play call
                self._report(kind, state)
                continue
            timer = Timer(delay, self._report, (kind, state))
            timer.daemon = True
            timer.start()

    def _report(self, kind, state):
        self.bus.emit(Message(f"ovos.common_play.{kind}.state", {"state": state}))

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

    def _request(self):
        """Ask for a music alarm, and return what the skill says."""
        session = Session("media-alarm", lang=LANG)
        session.pipeline = PIPELINE
        said, done = [], Event()
        self._on("ovos.utterance.speak", lambda m: said.append(m.data["meta"].get("dialog")))
        self._on("ovos.utterance.handled", lambda m: done.set())
        self.bus.emit(Message(
            "recognizer_loop:utterance",
            {"utterances": ["set an alarm that plays music at 6 am"], "lang": LANG},
            {"session": session.serialize()}))
        self.assertTrue(done.wait(60))
        return said

    def _ask(self, *answers):
        """Ask for a music alarm; ``answers`` are the replies to the questions."""
        with patch.object(self.skill, "get_response", side_effect=answers):
            said = self._request()
        alarms = self._alarms()
        self.assertEqual([a.expiration.hour for a in alarms], [6])
        return alarms[0], said

    def _ring(self, media=MEDIA):
        plays = len(self.played)
        from ovos_skill_alerts.util import AlertType
        from ovos_skill_alerts.util.alert import Alert
        alarm = Alert.create(
            expiration=dt.datetime.now(get_default_tz()) + dt.timedelta(seconds=2),
            alert_name="wake up", alert_type=AlertType.ALARM, lang=LANG)
        alarm.ocp_request = media
        self.skill.alert_manager.add_alert(alarm)
        if media:
            self.assertTrue(self._wait(lambda: len(self.played) > plays))
        return alarm

    def test_the_alarm_gets_the_best_result_and_plays_it(self):
        alarm, _ = self._ask("metallica")
        self.assertEqual((alarm.ocp_request["title"], alarm.ocp_request["uri"]),
                         ("Orion", "http://music.example/Orion.mp3"))
        ringing = self._ring(alarm.ocp_request)
        time.sleep(5)
        self.assertEqual(self.played, ["http://music.example/Orion.mp3"])
        self.assertEqual(self.log, ["play", "card"])
        self.skill._dismiss_alert(ringing.ident)
        time.sleep(3)
        self.assertEqual(self.log, ["play", "card", "stop"])

    def test_a_search_with_no_result_asks_again(self):
        alarm, _ = self._ask("nothing that exists", "metallica")
        self.assertEqual(alarm.ocp_request["title"], "Orion")

    # An alarm exists, whatever happens to its media.

    def test_nothing_found_leaves_a_normal_alarm(self):
        alarm, said = self._ask("nothing that exists", None)
        self.assertIsNone(alarm.media_type)
        self.assertIn("confirm_alert_set", said)
        self.assertNotIn("ocp_breaking_up", said)

    def test_no_pipeline_leaves_a_normal_alarm(self):
        self._patch("ovos_skill_alerts.util.media.SEARCH_TIMEOUT", 1)
        self._patch("ocp_pipeline.opm.OCPPipelineMatcher._search", side_effect=RuntimeError)
        alarm, said = self._ask("metallica", None)
        self.assertIsNone(alarm.media_type)
        self.assertIn("confirm_alert_set", said)

    def test_no_player_leaves_a_normal_alarm(self):
        self.player_answers = False
        alarm, said = self._ask()
        self.assertIsNone(alarm.media_type)
        self.assertIn("confirm_alert_set", said)
        self.assertIn("ocp_missing", said)

    # An alarm that is due makes a sound, whatever happens to its media.

    def _assert_the_sound_replaces_the_media(self):
        self.assertTrue(self._wait(lambda: self.log.count("sound") > 1, 40), self.log)
        self.assertEqual([x for x in self.log if x != "card"][:3], ["play", "stop", "sound"])
        self.assertEqual(self.log.count("card"), 1)
        self.assertEqual(len(self.played), 1)

    def test_a_player_that_never_starts(self):
        self.reports = []
        self._ring()
        self._assert_the_sound_replaces_the_media()

    def test_a_dead_address_that_the_player_accepts_first(self):
        self.reports = [(0, "player", PlayerState.PLAYING),
                        (1, "media", MediaState.INVALID_MEDIA),
                        (1.1, "player", PlayerState.STOPPED)]
        self._ring()
        self._assert_the_sound_replaces_the_media()

    def test_an_error_before_the_player_says_that_it_plays(self):
        self.reports = [(0, "media", MediaState.INVALID_MEDIA),
                        (0, "player", PlayerState.PLAYING),
                        (0.5, "player", PlayerState.STOPPED)]
        self._ring()
        self._assert_the_sound_replaces_the_media()

    def test_an_error_with_no_other_report(self):
        """A stream that fails the validation: the player never says PLAYING."""
        self.reports = [(0, "media", MediaState.INVALID_MEDIA)]
        self._patch("ovos_skill_alerts.util.media.PLAY_TIMEOUT", 60)
        self._ring()
        self._assert_the_sound_replaces_the_media()

    def test_a_track_that_ends_before_the_alarm_is_dismissed(self):
        self.reports = [(0, "track", TrackState.PLAYING_AUDIO),
                        (4, "media", MediaState.END_OF_MEDIA),
                        (4.1, "player", PlayerState.STOPPED)]
        self._ring()
        self._assert_the_sound_replaces_the_media()

    def test_an_error_after_the_alarm_timeout(self):
        self._patch("ovos_skill_alerts.AlertSkill.alert_timeout_seconds", 2)
        self.reports = [(0, "player", PlayerState.PLAYING),
                        (6, "media", MediaState.INVALID_MEDIA)]
        self._ring()
        self._wait(lambda: "sound" in self.log, 30)
        self.assertEqual(self.log[:4], ["play", "card", "stop", "sound"])

    def test_a_player_that_dies(self):
        self._ring()
        self.player_answers = False
        self._assert_the_sound_replaces_the_media()

    def test_the_next_track_of_a_playlist_is_no_end(self):
        self.reports = [(0, "track", TrackState.PLAYING_AUDIO),
                        (2, "media", MediaState.END_OF_MEDIA),
                        (3, "track", TrackState.PLAYING_AUDIO)]
        self._ring()
        time.sleep(8)
        self.assertEqual(self.log, ["play", "card"])

    def test_a_player_that_cannot_be_asked(self):
        self._patch("ovos_skill_alerts.util.media.OCPInterface.play",
                    side_effect=lambda *args, **kwargs: self.played.append("") or 1 / 0)
        self._ring()
        self.assertTrue(self._wait(lambda: self.log.count("sound") > 1, 40), self.log)

    # A person who uses the player is awake.

    def _assert_silence(self, alarm):
        from ovos_skill_alerts.util import AlertState
        time.sleep(8)
        self.assertNotIn("sound", self.log)
        self.assertEqual(self.skill.alert_manager.get_alert_status(alarm.ident),
                         AlertState.REMOVED)

    def _watches(self):
        return len(self.bus.ee.listeners("ovos.common_play.media.state"))

    def _stop_player(self):
        self.bus.emit(Message("ovos.common_play.stop"))
        self._report("media", MediaState.END_OF_MEDIA)
        self._report("player", PlayerState.STOPPED)

    def test_stop_music_dismisses_the_alarm(self):
        alarm = self._ring()
        self.assertTrue(self._wait(lambda: "card" in self.log))
        self._stop_player()
        self._assert_silence(alarm)

    def test_a_stop_while_the_media_loads_dismisses_the_alarm(self):
        self.reports = []
        alarm = self._ring()
        self._stop_player()
        self._assert_silence(alarm)

    def test_other_music_dismisses_the_alarm_and_plays_on(self):
        alarm = self._ring()
        self.assertTrue(self._wait(lambda: "card" in self.log))
        self.bus.emit(Message("ovos.common_play.play", {"media": MEDIA, "utterance": "play jazz"}))
        self._assert_silence(alarm)
        self.assertNotIn("stop", self.log)

    def test_a_satellite_does_not_dismiss_the_alarm(self):
        alarm = self._ring()
        self.assertTrue(self._wait(lambda: "card" in self.log))
        context = {"session": Session("another room").serialize()}
        self.bus.emit(Message("ovos.common_play.stop", {}, context))
        self.bus.emit(Message("ovos.common_play.play", {"media": MEDIA, "utterance": "play jazz"}, context))
        time.sleep(3)
        self.assertIn(alarm.ident, self.skill.alert_manager.active_alerts)

    def test_a_snooze_ends_the_ringing(self):
        for media in (MEDIA, None):
            with self.subTest(media=media), patch("ovos_skill_alerts.LOG.exception") as error:
                self.log.clear()
                before = self._watches()
                alarm = self._ring(media)
                self.assertTrue(self._wait(lambda: "card" in self.log))
                self.skill._snooze_alert(self.skill.alert_manager.get_alert(alarm.ident))
                self.assertTrue(self._wait(lambda: self._watches() == before))
                time.sleep(2)
                sounds = self.log.count("sound")
                time.sleep(3)
                self.assertEqual(self.log.count("sound"), sounds)
                error.assert_not_called()

    def test_the_dismissal_of_one_music_alarm_keeps_the_other(self):
        first, second = self._ring(), self._ring({**MEDIA, "title": "Second"})
        self.skill._dismiss_alert(second.ident)
        self._report("player", PlayerState.STOPPED)
        self.assertTrue(self._wait(lambda: self.log.count("sound") > 1, 40), self.log)
        self.assertIn(first.ident, self.skill.alert_manager.active_alerts)

    def test_an_alarm_that_goes_off_again_has_one_watch(self):
        before = self._watches()
        alarm = self._ring()
        for _ in range(2):
            again = deepcopy(self.skill.alert_manager.get_alert(alarm.ident))
            self.skill.alert_manager._active_alerts[alarm.ident] = again
            handler = Thread(target=self.skill._alert_expired, args=(again,), daemon=True)
            handler.start()
            handler.join(5)
            self.assertFalse(handler.is_alive())
        self.assertTrue(self._wait(lambda: len(self.played) == 3))
        self.assertTrue(self._wait(lambda: self._watches() == before + 1), self._watches())
        time.sleep(3)
        self.assertNotIn("stop", self.log)
        self.assertNotIn("sound", self.log)

    def test_cancel_at_the_question_leaves_no_alarm(self):
        def cancel(message):
            self.bus.emit(message.forward(f"{SKILL_ID}.converse.get_response",
                                          {"utterances": ["cancel"]}))

        self._on(f"{SKILL_ID}.get_response.waiting", cancel)
        self.assertIn("confirm_dismiss_alert", self._request())
        self.assertEqual(self._alarms(), [])

    def test_a_stop_before_the_media_starts(self):
        self.reports = []
        alarm = self._ring()
        self.skill._dismiss_alert(alarm.ident)
        time.sleep(5)
        self.assertNotIn("card", self.log)
        self.assertNotIn("sound", self.log)
        self.assertIn("stop", self.log)
