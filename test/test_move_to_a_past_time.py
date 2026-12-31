"""An alert that is moved to a time that is over.

The real handler, the real alert manager and the real scheduler run together.
A move that leaves no ring ahead changes nothing: the alert rings at its old
time. The clock stands at Wednesday 4 March 2026, 22:00.
"""
import datetime as dt
import time
from unittest.mock import Mock, patch

import pytest
import time_machine
from dateutil.tz import gettz
from ovos_bus_client.message import Message
from ovos_bus_client.util.scheduled_events import ScheduledEventService
from ovos_config.locale import get_default_tz
from ovos_utils.fakebus import FakeBus

from ovos_skill_alerts import AlertSkill
from ovos_skill_alerts.util import AlertType
from ovos_skill_alerts.util.alert import Alert

TZ = get_default_tz()
DAILY = {"repeat_frequency": dt.timedelta(days=1)}


def _march(day, hour, minute=0, second=0):
    return dt.datetime(2026, 3, day, hour, minute, second, tzinfo=TZ)


class Run:
    """The skill and its scheduler on one bus, at a clock that the test moves."""

    def __init__(self, home, clock):
        self.clock = clock
        self.bus = FakeBus()
        # the skill asks for a GUI at its start, and waits 3 seconds for an answer
        self.bus.on("gui.status.request", lambda message: self.bus.emit(
            message.response({"connected": False})))
        self.service = ScheduledEventService(
            self.bus, store_path=str(home / "schedule.json"), autostart=False)
        self.service.replay()
        self.skill = AlertSkill(bus=self.bus, skill_id="ovos-skill-alerts",
                                alerts_path=str(home / "alerts"))
        self.manager = self.skill.alert_manager
        self.rang = []
        self.manager._callback_expiration = self.rang.append

    def schedules(self, count):
        """The instants of the alert schedules, when ``count`` of them stand."""
        idents = set(self.manager.pending_alerts)
        deadline = time.monotonic() + 10
        while True:
            found = [s.record for s in self.service.all_schedules()
                     if s.record["id"] in idents]
            if len(found) == count or time.monotonic() > deadline:
                assert len(found) == count
                return found
            time.sleep(0.02)

    def add(self, when, kind=AlertType.ALARM, **kwargs):
        ident = self.manager.add_alert(Alert.create(
            expiration=when, alert_name="gym", alert_type=kind, **kwargs))
        self.schedules(1)
        return ident

    def ask(self, utterance, lang="en-US", every_ring="yes", **data):
        speak = Mock()
        with patch.multiple(self.skill, speak_dialog=speak, _display_alert=Mock(),
                            ask_yesno=Mock(return_value=every_ring)):
            self.skill.handle_reschedule_alert(Message(
                "reschedule_alert.intent",
                {"utterance": utterance, "lang": lang, **data}, {"lang": lang}))
        speak.assert_called_once()
        return speak.call_args[0]

    def rings_by(self, when):
        self.clock.move_to(when)
        self.service.tick()
        # a ring puts its next schedule on the sending thread of the skill
        self.skill._scheduler_requests_sent()
        return len(self.rang)


@pytest.fixture
def run(tmp_path):
    with time_machine.travel(_march(4, 22), tick=False) as clock:
        run = Run(tmp_path, clock)
        yield run
        run.skill.shutdown()


@pytest.mark.parametrize("kind, noun", [
    (AlertType.ALARM, "alarm"), (AlertType.TIMER, "timer"),
    (AlertType.REMINDER, "reminder"), (AlertType.EVENT, "event")])
@pytest.mark.parametrize("old, words", [
    (_march(4, 23, 30), "move my gym {} to tonight at 8"),
    (_march(6, 23, 30), "move my gym {} to tonight at 8"),
    (_march(4, 23, 30), "move my gym {} two hours earlier"),
])
def test_a_move_into_the_past_leaves_the_alert_as_it_is(run, kind, noun, old, words):
    ident = run.add(old, kind)
    before = run.manager.pending_alerts[ident].serialize
    schedule = run.schedules(1)

    assert run.ask(words.format(noun))[0] == "alert_expiration_past"

    assert run.manager.pending_alerts[ident].serialize == before
    assert run.schedules(1) == schedule
    assert run.rings_by(old - dt.timedelta(seconds=1)) == 0
    assert run.rings_by(old + dt.timedelta(seconds=1)) == 1


def test_a_refused_move_keeps_an_all_day_event_all_day(run):
    ident = run.add(_march(6, 9), AlertType.EVENT)
    run.manager._pending_alerts[ident].is_all_day = True
    assert run.ask("move my gym event to tonight at 8")[0] == "alert_expiration_past"
    assert run.ask("move my gym event")[0] == "error_no_time"
    assert run.manager.pending_alerts[ident].is_all_day


def test_an_event_of_some_days_does_not_ring_on_its_second_day(run):
    ident = run.add(_march(6, 9), AlertType.EVENT, until=_march(9, 9))
    assert run.ask("move my gym event to tonight at 8")[0] == "alert_expiration_past"
    assert run.manager.pending_alerts[ident].expiration == _march(6, 9)


@pytest.mark.parametrize("words, new", [
    ("move my gym alarm to tonight at 11", _march(4, 23)),
    ("move my gym alarm half an hour earlier", _march(4, 23)),
    ("move my gym alarm to tomorrow at 8 pm", _march(5, 20)),
])
def test_a_time_ahead_moves_the_alarm(run, words, new):
    run.add(_march(4, 23, 30))
    assert run.ask(words)[0] == "alert_rescheduled"
    assert run.rings_by(new - dt.timedelta(seconds=1)) == 0
    assert run.rings_by(new + dt.timedelta(seconds=1)) == 1


@pytest.mark.parametrize("seconds, dialog", [
    (0, "alert_expiration_past"), (3, "alert_rescheduled")])
def test_the_limit_is_the_limit_of_a_new_alarm(run, seconds, dialog):
    """At 22:59:57 an alarm for 23:00 rings; at 23:00:00 it is over."""
    run.add(_march(4, 23, 30))
    run.clock.move_to(_march(4, 23) - dt.timedelta(seconds=seconds))
    new_alarm = Alert.create(expiration=_march(4, 23), alert_name="new",
                             alert_type=AlertType.ALARM)
    assert (new_alarm.expiration is None) == (seconds == 0)
    assert run.ask("move my gym alarm half an hour earlier")[0] == dialog


@pytest.mark.xfail(strict=True, raises=AttributeError,
                   reason="OpenVoiceOS/ovos-skill-alerts#573")
def test_an_event_of_today_can_become_all_day(run):
    run.add(_march(4, 23, 30), AlertType.EVENT)
    assert run.ask("make my gym event all day", all_day=True)[0] == \
        "alert_rescheduled_all_day"


@pytest.mark.parametrize("lang, words, day", [
    ("en-US", "move my gym alarm to tonight at 8",
     "Thursday, March fifth"),
    ("pt-PT", "muda o alarme gym para hoje às 20 horas", "amanhã"),
])
def test_a_daily_alarm_names_the_day_of_its_next_ring(run, lang, words, day):
    run.add(_march(4, 23, 30), **DAILY)
    with patch.object(AlertSkill, "lang", lang):
        dialog, data = run.ask(words, lang)
    assert dialog == "confirm_alert_recurring"
    assert data["begin"].startswith(day)
    assert data["repeat"]
    assert run.rings_by(_march(4, 23, 31)) == 0
    assert run.rings_by(_march(5, 20, 0, 1)) == 1


def test_one_ring_of_a_daily_alarm_does_not_move_into_the_past(run):
    run.add(_march(4, 23, 30), **DAILY)
    assert run.ask("move my gym alarm to tonight at 8", every_ring="no")[0] == \
        "alert_expiration_past"
    assert run.rings_by(_march(4, 23, 30, 1)) == 1


def test_a_daily_alarm_whose_end_comes_before_the_next_ring_stays(run):
    run.add(_march(4, 23, 30), until=_march(5, 12), **DAILY)
    assert run.ask("move my gym alarm to tonight at 8")[0] == "alert_expiration_past"
    assert run.rings_by(_march(4, 23, 30, 1)) == 1


CHICAGO = gettz("America/Chicago")


@pytest.fixture
def night(tmp_path, request):
    """A run in Chicago at 22:00 on the day that the test names."""
    with patch("ovos_skill_alerts.util.parse_utils.get_default_tz",
               return_value=CHICAGO), \
            time_machine.travel(dt.datetime(*request.param, 22, tzinfo=CHICAGO),
                                tick=False) as clock:
        run = Run(tmp_path, clock)
        yield run
        run.skill.shutdown()


def _utc(*when):
    return dt.datetime(*when, second=1, tzinfo=dt.timezone.utc)


@pytest.mark.parametrize("night", [(2026, 3, 7)], indirect=True)
@pytest.mark.parametrize("words", [
    "move my gym alarm to tomorrow at 2:30 am", "move my gym alarm three hours later"])
def test_a_move_into_the_hour_that_the_clock_skips(night, words):
    """On 8 March the clock goes from 02:00 to 03:00, so 02:30 does not exist."""
    night.add(dt.datetime(2026, 3, 7, 23, 30, tzinfo=CHICAGO))
    dialog, data = night.ask(words)
    assert dialog == "alert_rescheduled"
    assert "Sunday, March eighth" in data["begin"]
    for minute in range(20, 60, 10):
        night.rings_by(_utc(2026, 3, 8, 7, minute))
    assert night.rings_by(_utc(2026, 3, 8, 8, 30)) == 1


@pytest.mark.xfail(strict=True, reason="OpenVoiceOS/ovos-skill-alerts#575")
@pytest.mark.parametrize("night", [(2026, 3, 7)], indirect=True)
def test_the_skipped_hour_rings_after_the_gap(night):
    """03:30 is 08:30 UTC."""
    night.add(dt.datetime(2026, 3, 7, 23, 30, tzinfo=CHICAGO))
    night.ask("move my gym alarm to tomorrow at 2:30 am")
    assert night.rings_by(_utc(2026, 3, 8, 7, 30)) == 0
    assert night.rings_by(_utc(2026, 3, 8, 8, 30)) == 1


@pytest.mark.parametrize("night", [(2026, 10, 31)], indirect=True)
def test_a_move_into_the_hour_that_comes_twice(night):
    """An alarm stored in the zone of Tokyo. On 1 November, 01:30 comes twice
    in Chicago; the first one is at 06:30 UTC."""
    night.add(dt.datetime(2026, 10, 31, 23, 30, tzinfo=CHICAGO)
              .astimezone(gettz("Asia/Tokyo")))
    dialog, data = night.ask("move my gym alarm to tomorrow at 1:30 am")
    assert dialog == "alert_rescheduled"
    assert "half past one" in data["begin"]
    assert night.rings_by(_utc(2026, 11, 1, 6, 29)) == 0
    assert night.rings_by(_utc(2026, 11, 1, 6, 30)) == 1
    assert night.rings_by(_utc(2026, 11, 1, 7, 30)) == 1
