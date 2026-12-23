"""The Timer page belongs to the session that asked for it.

A thread refreshes the page and closes it. Each GUI Message of that thread
must carry the session of the request, or a satellite keeps an open page.
"""
import datetime as dt
import shutil
import tempfile
import time
import unittest
from unittest.mock import Mock

from ovos_bus_client.message import Message
from ovos_bus_client.session import Session
from ovos_config.locale import get_default_tz
from ovos_utils.messagebus import FakeBus

from ovos_skill_alerts import AlertSkill
from ovos_skill_alerts.util import AlertType
from ovos_skill_alerts.util.alert import Alert

SHOW, VALUES, CLOSE = GUI_TYPES = ("gui.page.show", "gui.value.set",
                                   "mycroft.gui.screen.close")


def request(session_id: str) -> Message:
    return Message("ovos.gui.show.active.timers",
                   context={"session": Session(session_id).serialize()})


class TestTimerPageSession(unittest.TestCase):
    def setUp(self):
        alerts_path = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, alerts_path, ignore_errors=True)
        self.bus = FakeBus()
        self.skill = AlertSkill(bus=self.bus, skill_id="alerts.test",
                                alerts_path=alerts_path)
        self.skill.initialize()
        self.skill.speak_dialog = Mock()
        self.addCleanup(self.cancel_timers)
        self.sent = []  # (message type, session id, data)
        for msg_type in GUI_TYPES:
            self.bus.on(msg_type, self.record)

    def record(self, message: Message):
        session_id = message.context.get("session", {}).get("session_id",
                                                            "default")
        self.sent.append((message.msg_type, session_id, message.data))

    def count(self, msg_type: str, session_id: str) -> int:
        return sum(1 for sent_type, sent_session, _ in list(self.sent)
                   if (sent_type, sent_session) == (msg_type, session_id))

    def wait_for(self, msg_type: str, session_id: str, n: int):
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            if self.count(msg_type, session_id) >= n:
                return
            time.sleep(0.02)
        self.fail(f"{session_id} got {self.count(msg_type, session_id)} of "
                  f"{n} {msg_type}: {[s[:2] for s in self.sent]}")

    def start_timer(self, message: Message, seconds: int = 600) -> Alert:
        now = dt.datetime.now(get_default_tz())
        timer = Alert.create(expiration=now + dt.timedelta(seconds=seconds),
                             alert_type=AlertType.TIMER,
                             context={"start_time": now})
        self.skill._display_alert(timer)
        return timer

    def cancel_timers(self):
        manager = self.skill.alert_manager
        for timer in manager.active_gui_timers:
            manager.dismiss_alert_from_gui(timer.ident)

    def test_the_page_closes_in_the_session_of_the_request(self):
        self.start_timer(request("kitchen"))
        self.wait_for(VALUES, "kitchen", 2)
        self.cancel_timers()
        self.wait_for(CLOSE, "kitchen", 1)
        self.assertEqual({"kitchen"}, {session for _, session, _ in self.sent})

    def test_the_next_timer_shows_the_page_again(self):
        self.start_timer(request("kitchen"))
        self.cancel_timers()
        self.wait_for(CLOSE, "kitchen", 1)
        self.start_timer(request("kitchen"))
        self.assertEqual(2, self.count(SHOW, "kitchen"))

    def test_a_second_timer_does_not_open_the_page_twice(self):
        self.start_timer(request("kitchen"))
        self.start_timer(request("kitchen"))
        self.assertEqual(1, self.count(SHOW, "kitchen"))

    def test_two_sessions_each_show_refresh_and_close_the_page(self):
        self.start_timer(request("kitchen"))
        self.start_timer(request("bedroom"))
        for session_id in ("kitchen", "bedroom"):
            with self.subTest(session_id):
                self.assertEqual(1, self.count(SHOW, session_id))
                self.wait_for(VALUES, session_id, 3)
        self.cancel_timers()
        for session_id in ("kitchen", "bedroom"):
            with self.subTest(session_id):
                self.wait_for(CLOSE, session_id, 1)

    def test_a_timer_without_a_message_uses_the_device_session(self):
        self.start_timer(None)
        self.assertEqual(1, self.count(SHOW, "default"))
        self.cancel_timers()
        self.wait_for(CLOSE, "default", 1)


if __name__ == "__main__":
    unittest.main()
