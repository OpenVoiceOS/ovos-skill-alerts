"""End-to-end checks that alert timing is owned by the scheduled-events service.

Every test wires a real ``ScheduledEventService`` to a ``FakeBus`` with a real
store on disk and drives a real ``AlertManager`` through a real skill, so what
is under test is the round trip a running assistant makes: the skill asks for a
schedule with the scheduling methods every skill has, the service persists it,
a later process picks the store back up and the skill hears the alert ring.

Nothing here reaches for the scheduler client. The skill's own
``schedule_event``, ``schedule_repeating_event`` and ``cancel_scheduled_event``
are the whole of the interface between the two sides, which is the point: the
alert domain stays in the skill and the timing lives in the service.

The service's clock is faked so that a restart, a stretch of downtime and a
daylight-saving transition can happen between two statements. The alerts keep
the real clock, so their expirations are set relative to it and the fake clock
starts there too.
"""

import datetime as dt
import json
import os
import time
from unittest.mock import Mock, patch
from zoneinfo import ZoneInfo

import pytest
import time_machine
from ovos_bus_client.message import Message
from ovos_bus_client.util.scheduled_events import ScheduledEventService
from ovos_utils.fakebus import FakeBus
from ovos_workshop.skills.ovos import OVOSSkill

from ovos_skill_alerts import AlertSkill
from ovos_skill_alerts.util import AlertState, AlertType, Weekdays
from ovos_skill_alerts.util.alert import Alert
from ovos_skill_alerts.util.alert_manager import AlertManager, SCHEDULER_MISSED

SKILL_ID = "ovos-skill-alerts"
LISBON = ZoneInfo("Europe/Lisbon")

# Europe/Lisbon springs forward on the 30th of March 2031 and falls back on the
# 26th of October, both Sundays, so a weekday alarm straddles each one.
BEFORE_GAP = dt.datetime(2031, 3, 26, 6, 0, tzinfo=dt.timezone.utc)
BEFORE_OVERLAP = dt.datetime(2031, 10, 22, 6, 0, tzinfo=dt.timezone.utc)


class Clock:
    """The wall clock the service reads, under the test's control."""

    def __init__(self, start: dt.datetime):
        self.now = start

    def advance(self, **delta):
        self.now += dt.timedelta(**delta)


class Assistant:
    """One run of the skill: a bus, the service, a skill and its alerts.

    Building a second one on the same home is a restart of everything, which
    is the situation almost every one of these tests is about.
    """

    def __init__(self, home: str, clock: Clock):
        self.home = home
        self.clock = clock
        self.bus = FakeBus()
        self.expired = []
        self.prenotified = []
        self.missed_reports = []
        self.scheduled = set()
        self.bus.on(SCHEDULER_MISSED, self.missed_reports.append)
        self.bus.on("ovos.scheduler.schedule.response",
                    lambda message: self.scheduled.add(message.data["id"]))
        self.service = ScheduledEventService(
            self.bus, store_path=os.path.join(home, "schedule.json"),
            autostart=False)
        self.skill = OVOSSkill(skill_id=SKILL_ID, bus=self.bus)
        self.manager = AlertManager(
            home, self.skill, (self.prenotified.append, self.expired.append))

    def start(self):
        """Replay the store, the way the service does when it comes up."""
        self.service.replay()
        return self

    def stop(self):
        self.skill.default_shutdown()

    def run_until(self, moment: dt.datetime):
        self.clock.now = moment
        self.service.tick()

    def schedule_ids(self):
        return sorted(schedule.record["id"]
                      for schedule in self.service.all_schedules())

    def await_schedules(self, *ids):
        """Wait for the skill's requests to reach the service.

        A skill's scheduling call does not block it and does not report back,
        so a test that means to look at the result waits for it to be there.
        """
        expected = sorted(ids)
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline and self.schedule_ids() != expected:
            time.sleep(0.05)
        assert self.schedule_ids() == expected

    def await_requests_sent(self, *ids):
        """Wait for this run's own scheduling requests to be answered.

        ``await_schedules`` cannot tell a run's requests from the schedules a
        previous run left in the store, so after a restart it returns at once.
        The skill subscribes to an occurrence before it asks for the schedule,
        and a replay that starts earlier fires into nothing.
        """
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline and not set(ids) <= self.scheduled:
            time.sleep(0.05)
        assert set(ids) <= self.scheduled

    def await_next_occurrence(self, ident):
        """Wait until the schedule agrees with the alert's next occurrence."""
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            if self.next_occurrence(ident) == \
                    self.manager.pending_alerts[ident].expiration:
                return
            time.sleep(0.05)
        assert self.next_occurrence(ident) == \
            self.manager.pending_alerts[ident].expiration

    def await_missed(self, *idents):
        """Wait for the missed-alert reports to reach the bus handler and for
        the manager's own subscriber to have filed them as missed.

        A single tick can report an occurrence missed with nothing in its
        ``missed`` list yet, the way a live scheduler's own housekeeping tick
        would; the manager correctly ignores that one and waits for a later
        tick to settle it, so the wait here keeps ticking the service instead
        of just watching for a report that may never repeat on its own.
        """
        expected = set(idents)
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline and (
                {report.data["id"] for report in self.missed_reports} != expected
                or set(self.manager.missed_alerts) != expected):
            self.service.tick()
            time.sleep(0.05)
        assert {report.data["id"]
                for report in self.missed_reports} == expected
        assert set(self.manager.missed_alerts) == expected

    def next_occurrence(self, ident):
        for schedule in self.service.all_schedules():
            if schedule.record["id"] == ident:
                return dt.datetime.fromisoformat(
                    schedule.record["every"]["start"])
        return None


@pytest.fixture
def clock():
    return Clock(dt.datetime.now(dt.timezone.utc))


@pytest.fixture
def assistant(tmp_path, clock):
    """A factory for successive runs of the skill against one store."""
    home = str(tmp_path)
    runs = []

    def run():
        runs.append(Assistant(home, clock))
        return runs[-1]

    with patch.object(ScheduledEventService, "now",
                      staticmethod(lambda: clock.now)):
        yield run
    for assistant in runs:
        assistant.stop()


def alarm(when: dt.datetime, name: str = "wake up", **kwargs) -> Alert:
    return Alert.create(expiration=when, alert_name=name,
                        alert_type=AlertType.ALARM, **kwargs)


def test_alarm_survives_a_restart_and_fires_exactly_once(assistant, clock):
    first = assistant().start()
    ident = first.manager.add_alert(alarm(clock.now + dt.timedelta(minutes=2)))
    first.await_schedules(ident)
    first.stop()

    second = assistant()
    second.await_requests_sent(ident)
    second.start()
    assert second.expired == [], "an alarm not yet due must not ring on load"

    second.run_until(clock.now + dt.timedelta(minutes=2, seconds=30))
    second.service.tick()

    assert [alert.ident for alert in second.expired] == [ident]
    assert second.schedule_ids() == [], \
        "a one-shot is spent once it has rung"


def test_alarm_due_during_downtime_is_reported_missed(assistant, clock):
    first = assistant().start()
    ident = first.manager.add_alert(alarm(clock.now + dt.timedelta(minutes=2)))
    first.await_schedules(ident)
    first.stop()

    clock.advance(minutes=30)
    second = assistant()
    second.await_requests_sent(ident)
    second.start()
    second.service.tick()
    second.await_missed(ident)

    assert second.expired == [], \
        "an alarm half an hour late must not ring out of the blue"
    assert {report.data["id"] for report in second.missed_reports} == {ident}
    assert ident in second.manager.missed_alerts
    assert ident not in second.manager.pending_alerts


@pytest.mark.parametrize("start, first_alarm, expected", [
    # the spring-forward: Thursday and Friday at UTC+0, then Monday at UTC+1
    (BEFORE_GAP, dt.datetime(2031, 3, 27, 7, 30, tzinfo=LISBON),
     [("2031-03-27 07:30", dt.timedelta(0)),
      ("2031-03-28 07:30", dt.timedelta(0)),
      ("2031-03-31 07:30", dt.timedelta(hours=1))]),
    # the fall-back: Thursday and Friday at UTC+1, then Monday at UTC+0
    (BEFORE_OVERLAP, dt.datetime(2031, 10, 23, 7, 30, tzinfo=LISBON),
     [("2031-10-23 07:30", dt.timedelta(hours=1)),
      ("2031-10-24 07:30", dt.timedelta(hours=1)),
      ("2031-10-27 07:30", dt.timedelta(0))]),
])
def test_weekday_alarm_keeps_its_wall_clock_across_dst(assistant, clock, start,
                                                       first_alarm, expected):
    clock.now = start
    run = assistant().start()
    ident = run.manager.add_alert(alarm(
        first_alarm, timezone="Europe/Lisbon",
        repeat_days={Weekdays.MON, Weekdays.TUE, Weekdays.WED,
                     Weekdays.THU, Weekdays.FRI}))
    run.await_next_occurrence(ident)

    for wall_clock, _ in expected:
        run.run_until(dt.datetime.strptime(wall_clock, "%Y-%m-%d %H:%M")
                      .replace(tzinfo=LISBON) + dt.timedelta(seconds=5))
        run.await_next_occurrence(ident)

    rang_at = [alert.expiration.astimezone(LISBON) for alert in run.expired]
    assert [(when.strftime("%Y-%m-%d %H:%M"), when.utcoffset())
            for when in rang_at] == expected


def test_dav_sync_survives_a_restart_and_keeps_its_period(assistant, clock,
                                                          tmp_path):
    credentials = {"nextcloud": {"url": "https://dav.example.org/",
                                 "username": "user", "password": "secret",
                                 "ssl_verify_cert": ""}}
    (tmp_path / "dav_credentials.json").write_text(json.dumps(credentials))

    first = assistant().start()
    with patch("ovos_skill_alerts.util.alert_manager.caldav.DAVClient", Mock()):
        first.manager.init_dav_clients(["nextcloud"], frequency=10,
                                       test_connectivity=False)
    first.await_schedules("alerts.sync_dav")
    first.stop()

    clock.advance(minutes=3)
    second = assistant().start()
    assert second.schedule_ids() == ["alerts.sync_dav"], \
        "housekeeping must outlive the process that asked for it"

    fired = []
    second.bus.on(f"{SKILL_ID}.alerts.sync_dav", fired.append)
    with patch("ovos_skill_alerts.util.alert_manager.caldav.DAVClient", Mock()):
        second.manager.init_dav_clients(["nextcloud"], frequency=10,
                                        test_connectivity=False)
    second.await_schedules("alerts.sync_dav")

    second.run_until(clock.now + dt.timedelta(minutes=11))
    assert len(fired) == 1, "one period, one sync"
    assert second.schedule_ids() == ["alerts.sync_dav"]


def test_cancel_reaches_a_schedule_no_handler_is_attached_to(assistant, clock):
    first = assistant().start()
    ident = first.manager.add_alert(alarm(clock.now + dt.timedelta(hours=3)))
    first.await_schedules(ident)
    first.stop()

    second = assistant().start()
    second.await_schedules(ident)
    # a process that knows the alert but is not subscribed to its fired event
    second.skill.event_scheduler.events.clear()

    second.manager.rm_alert(ident)
    second.await_schedules()
    second.stop()

    assert assistant().start().schedule_ids() == [], \
        "a cancelled alert must not come back with the store"


def test_adding_the_same_alert_twice_leaves_one_schedule(assistant, clock):
    first = assistant().start()
    pending = alarm(clock.now + dt.timedelta(minutes=5))
    ident = first.manager.add_alert(pending)
    first.await_schedules(ident)
    first.stop()

    # the skill restarts between writing its cache and finishing the add, so
    # the same alert is offered to the scheduler a second time
    second = assistant()
    second.await_requests_sent(ident)
    second.start()
    # the offer made on load has been answered; wait for the second one too
    second.scheduled.clear()
    assert second.manager.add_alert(Alert.deserialize(pending.serialize)) == ident
    second.await_requests_sent(ident)
    second.await_schedules(ident)

    second.run_until(clock.now + dt.timedelta(minutes=5, seconds=30))
    second.service.tick()
    assert [alert.ident for alert in second.expired] == [ident]


def test_reoffering_a_pending_alert_on_load_keeps_its_message_context(
        assistant, clock):
    """A restart must not strip a satellite's routing identity.

    ``reschedule_pending_alerts`` runs at ``AlertManager`` construction with
    no message in flight, so if the alert does not carry its own creating
    context forward the scheduler's stored record loses whatever session and
    source it was made with — every alarm from a satellite would answer as
    the local default after every skill restart.
    """
    satellite_context = {
        "session": {"session_id": "abc123:def456", "site_id": "satA"},
        "source": "satA::1::satA::ec9df8c0",
        "destination": "HiveMind",
    }
    def find_record(run):
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            for schedule in run.service.all_schedules():
                if schedule.record["id"].endswith(ident):
                    return schedule.record
            time.sleep(0.05)
        raise AssertionError(f"no schedule for {ident} showed up")

    first = assistant().start()
    ident = first.manager.add_alert(alarm(
        clock.now + dt.timedelta(minutes=5),
        message_context=dict(satellite_context)))
    find_record(first)
    first.stop()

    second = assistant().start()
    record = find_record(second)

    assert record["context"].get("session", {}).get("session_id") == \
        "abc123:def456"
    assert record["context"].get("source") == satellite_context["source"]


def test_dav_import_schedules_with_an_empty_context(assistant, clock):
    """A CalDAV-imported alert must not inherit a stray session.

    It is never created from a bus message, so unlike a spoken alarm it has
    no routing identity of its own to hand back on re-offer. ``dig_for_message``
    walks the call stack for a ``Message`` argument, and a DAV sync typically
    runs inline inside the intent handler that configured the calendar, so
    without an explicit empty context the alert would be scheduled with
    that handler's own session instead of a neutral one.
    """
    from ovos_bus_client.message import Message
    from ovos_skill_alerts.util.alert import Alert

    def configure_calendar(message: Message):
        # runs in the same call stack as the intent handler, the way a
        # DAV sync triggered by "connect my calendar" would
        ical_vevent = [
            ("BEGIN", b"VEVENT"),
            ("SUMMARY", "dav alert"),
            ("DTSTART", (clock.now + dt.timedelta(minutes=5)).astimezone()),
            ("DTSTAMP", clock.now.astimezone()),
            ("UID", "dav-ident"),
            ("DAV_CALENDAR", "testcalendar"),
            ("DAV_SERVICE", "testservice"),
        ]
        alert = Alert.from_ical(ical_vevent)
        assert alert.message_context == {}
        return run.manager.add_alert(alert)

    run = assistant().start()
    configuring_message = Message(
        "configure_dav_calendar",
        context={"session": {"session_id": "dav-configurer-session"},
                 "source": "the-configurer"})
    ident = configure_calendar(configuring_message)

    def find_record():
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            for schedule in run.service.all_schedules():
                if schedule.record["id"].endswith(ident):
                    return schedule.record
            time.sleep(0.05)
        raise AssertionError(f"no schedule for {ident} showed up")

    record = find_record()
    assert record["context"].get("session", {}).get("session_id") != \
        "dav-configurer-session"
    assert record["context"].get("source") != "the-configurer"


def test_build_alert_from_intent_captures_the_message_context():
    """The alert must hold the creating message's context verbatim.

    The rest of the fix has nothing to persist if the alert was never handed
    the routing identity of the message that created it.
    """
    from ovos_bus_client.message import Message
    from ovos_skill_alerts.util.parse_utils import build_alert_from_intent

    satellite_context = {
        "session": {"session_id": "abc123:def456", "site_id": "satA"},
        "source": "satA::1::satA::ec9df8c0",
    }
    message = Message(
        "recognizer_loop:utterance",
        data={"utterance": "set an alarm for 5 minutes from now",
              "utterances": ["set an alarm for 5 minutes from now"],
              "lang": "en-us"},
        context=satellite_context)

    alert = build_alert_from_intent(message)

    assert alert is not None
    assert alert.message_context.get("session", {}).get("session_id") == \
        "abc123:def456"
    assert alert.message_context.get("source") == satellite_context["source"]


# A repeating alert keeps its ident, so its ringing copy, its missed copy and
# its next occurrence share one. These tests run the ringing code of the skill,
# and move the clock of the alerts together with the clock of the service.

SUNDAY = dt.datetime(2026, 11, 1, 20, tzinfo=dt.timezone.utc)
SEVEN = dt.datetime(2026, 11, 2, 7, tzinfo=dt.timezone.utc)
DAY = dt.timedelta(days=1)
REPEATS = {"daily": {"repeat_frequency": DAY},
           "weekdays": {"repeat_days": {Weekdays(day) for day in range(5)}}}
every_repeat = pytest.mark.parametrize("repeat", REPEATS.values(), ids=REPEATS)


class RingingAssistant(Assistant):
    """An assistant that rings its alarms until somebody dismisses them."""

    BOUND = ("_play_notify_expired", "_speak_notify_expired", "_dismiss_alert",
             "_cancel_alert", "_snooze_alert", "_get_alerts_list")
    MOCKED = ("speak_dialog", "deactivate", "_activate", "_display_expiration",
              "_create_homescreen_notification", "_delete_homescreen_notification",
              "_release_gui_alarm", "_update_homescreen")

    def __init__(self, home, traveller):
        super().__init__(home, Clock(SUNDAY))
        self.traveller = traveller
        self.rang = 0
        self.on_sound = self.on_prenotification = lambda: None
        skill = self.skill
        skill.alert_manager = self.manager
        skill.alarm_sound_file = "beep.mp3"
        skill.play_volume, skill.alert_timeout_seconds = 0.9, 1
        skill.speak_alarm = skill.speak_timer = False
        skill.snooze_duration = dt.timedelta(minutes=10)
        skill.original_volume = 0.3
        for name in self.MOCKED:
            setattr(skill, name, Mock())
        for name in filter(lambda name: hasattr(AlertSkill, name), self.BOUND):
            setattr(skill, name, getattr(AlertSkill, name).__get__(skill))
        self.manager._callback_prenotify = self._prenotify
        self.manager._callback_expiration = \
            lambda alert: AlertSkill._alert_expired(skill, alert)
        self.bus.on("mycroft.volume.get", lambda message:
                    self.bus.emit(message.response({"percent": 0.3})))

    def _prenotify(self, alert):
        self.on_prenotification()
        AlertSkill._alert_prenotification(self.skill, alert)

    def _play(self, sound):
        self.rang += 1
        self.on_sound()
        return Mock()

    def run_until(self, moment):
        self.traveller.move_to(moment)
        with patch("ovos_skill_alerts.play_audio", side_effect=self._play):
            super().run_until(moment)
        # the requests of the skill to the scheduler are sent from threads
        time.sleep(0.5)

    def rings_at(self, moment):
        """Whether the alarm sound plays when this moment comes."""
        before = self.rang
        self.run_until(moment + dt.timedelta(seconds=5))
        return self.rang > before

    def add(self, **kwargs):
        ident = self.manager.add_alert(alarm(SEVEN, **kwargs))
        self.await_requests_sent(ident)
        return ident


@pytest.fixture
def ringing(tmp_path):
    """A factory for successive runs of the skill that rings, on one store."""
    runs = []
    with time_machine.travel(SUNDAY) as traveller:
        def run(moment=None):
            if moment:
                traveller.move_to(moment)
            runs.append(RingingAssistant(str(tmp_path), traveller))
            return runs[-1]

        yield run
        for assistant in runs:
            assistant.stop()


@every_repeat
def test_a_missed_alarm_rings_the_next_day(ringing, repeat):
    run = ringing().start()
    ident = run.add(**repeat)
    for day in range(3):
        assert run.rings_at(SEVEN + day * DAY), f"day {day + 1}"
        assert list(run.manager.missed_alerts) == [ident]


def test_a_weekday_alarm_rings_on_monday_after_a_missed_friday(ringing):
    run = ringing().start()
    run.add(**REPEATS["weekdays"])
    assert [day for day in range(8) if run.rings_at(SEVEN + day * DAY)] == [0, 1, 2, 3, 4, 7]


@every_repeat
def test_a_dismissed_alarm_rings_the_next_days(ringing, repeat):
    run = ringing().start()
    ident = run.add(**repeat)
    run.on_sound = lambda: run.skill._dismiss_alert(ident)
    for day in range(3):
        assert run.rings_at(SEVEN + day * DAY), f"day {day + 1}"
        assert run.manager.missed_alerts == run.manager.active_alerts == {}


@every_repeat
def test_an_alarm_rings_after_a_question_for_missed_alerts(ringing, repeat):
    run = ringing().start()
    ident = run.add(**repeat)
    assert run.rings_at(SEVEN)
    AlertSkill.handle_missed_alerts(run.skill, None)
    assert run.manager.missed_alerts == {}
    assert run.rings_at(SEVEN + DAY)
    assert list(run.manager.pending_alerts) == [ident]


@every_repeat
def test_an_alarm_rings_after_its_notification_is_dismissed(ringing, repeat):
    run = ringing().start()
    ident = run.add(**repeat)
    assert run.rings_at(SEVEN)
    missed = run.manager.missed_alerts[ident]
    AlertSkill._gui_dismiss_notification(run.skill, Message("", {"alert": missed.data}))
    assert run.manager.missed_alerts == {}
    assert run.rings_at(SEVEN + DAY)


@every_repeat
def test_a_snoozed_alarm_rings_again_and_the_next_day(ringing, repeat):
    run = ringing().start()
    ident = run.add(**repeat)
    run.on_sound = lambda: run.skill._snooze_alert(run.manager.get_alert(ident))
    assert run.rings_at(SEVEN)
    run.on_sound = lambda: None
    assert run.rings_at(SEVEN + dt.timedelta(minutes=10, seconds=10))
    assert run.rings_at(SEVEN + DAY)
    assert run.rings_at(SEVEN + 2 * DAY)


@every_repeat
def test_a_missed_alarm_rings_after_a_restart(ringing, repeat):
    first = ringing().start()
    ident = first.add(**repeat)
    assert first.rings_at(SEVEN)
    first.stop()

    second = ringing()
    second.await_requests_sent(ident)
    second.start()
    assert second.rings_at(SEVEN + DAY)


@pytest.mark.parametrize("repeat", [{}, *REPEATS.values()], ids=["once", *REPEATS])
@pytest.mark.parametrize("dismissed", [False, True])
def test_an_alarm_rings_after_its_prenotification(ringing, repeat, dismissed):
    run = ringing().start()
    ident = run.add(prenotification=-3600, **repeat)
    run.await_requests_sent(f"{ident}.pre")
    if dismissed:
        run.on_prenotification = lambda: run.skill._dismiss_alert(ident)
    assert not run.rings_at(SEVEN - dt.timedelta(hours=1))
    assert list(run.manager.missed_alerts) == ([] if dismissed else [ident])
    assert run.rings_at(SEVEN)


def test_a_missed_single_alarm_stays_missed(ringing):
    run = ringing().start()
    ident = run.add()
    daily = run.add(**REPEATS["daily"])
    assert run.rings_at(SEVEN)
    assert run.rings_at(SEVEN + DAY)
    assert set(run.manager.missed_alerts) == {ident, daily}
    assert list(run.manager.pending_alerts) == [daily]


def _cancel_by_voice(run, ident):
    with patch("ovos_skill_alerts.get_alert_type_from_intent",
               return_value=(AlertType.ALARM, "alarm")), \
            patch("ovos_skill_alerts.parse_timeframe_from_message",
                  return_value=(None, None)):
        AlertSkill.handle_cancel_alert(run.skill, Message(""))


def _cancel_by_another_skill(run, ident):
    answers = []
    run.bus.on("ovos.alerts.cancel.response", lambda message: answers.append(message.data))
    AlertSkill._event_cancel_alert(run.skill, Message("ovos.alerts.cancel", {"ident": ident}))
    assert answers == [{"ok": True, "ident": ident}]


@every_repeat
@pytest.mark.parametrize("when", ["ringing", "missed"])
@pytest.mark.parametrize("cancel", [_cancel_by_voice, _cancel_by_another_skill])
def test_a_cancelled_alarm_never_rings_again(ringing, repeat, when, cancel):
    run = ringing().start()
    ident = run.add(**repeat)
    if when == "ringing":
        run.on_sound = lambda: cancel(run, ident)
    assert run.rings_at(SEVEN)
    if when == "missed":
        cancel(run, ident)
    assert run.manager.get_alert_status(ident) == AlertState.REMOVED
    run.await_schedules()
    assert not run.rings_at(SEVEN + DAY)


def test_two_alarms_at_the_same_time_both_ring(ringing):
    """The first one lists the alerts while the second one is due."""
    run = ringing().start()
    idents = {run.add(**REPEATS["daily"]), run.add(**REPEATS["weekdays"])}
    run.on_sound = run.manager.get_alerts
    for day in range(2):
        run.run_until(SEVEN + day * DAY + dt.timedelta(seconds=5))
        missed = run.manager.missed_alerts
        assert set(missed) == idents, f"day {day + 1}"
        assert {alert.expiration or dt.datetime.fromisoformat(alert.data["next_expiration_time"])
                for alert in missed.values()} == {SEVEN + day * DAY}
        for ident in idents:
            run.manager.rm_alert(ident, AlertState.MISSED)


@pytest.mark.parametrize("listed", [False, True])
def test_the_daily_carrier_does_not_ring_on_a_weekend(ringing, listed):
    """The schedule of a weekday alarm comes every day when the request that
    moves it to the next weekday gets lost."""
    run = ringing().start()
    ident = run.add(**REPEATS["weekdays"])
    for day in range(4):
        assert run.rings_at(SEVEN + day * DAY)
    with patch.object(run.manager, "_reschedule"):
        assert run.rings_at(SEVEN + 4 * DAY)
    if listed:
        run.manager.get_alerts()
    assert not run.rings_at(SEVEN + 5 * DAY)
    run.await_next_occurrence(ident)
    assert run.next_occurrence(ident) == SEVEN + 7 * DAY
    assert run.rings_at(SEVEN + 7 * DAY)


def test_alarms_ring_on_the_real_clock(tmp_path):
    """No clock is moved or replaced here."""
    due = dt.datetime.now(dt.timezone.utc) + dt.timedelta(seconds=3)
    today = Weekdays(due.weekday())
    tomorrow = Weekdays((due + DAY).weekday())
    alarms = {"one time": {}, "daily": {"repeat_frequency": DAY},
              "every two minutes": {"repeat_frequency": dt.timedelta(minutes=2)},
              "weekday": {"repeat_days": {today, tomorrow}}}
    run = Assistant(str(tmp_path), Clock(due)).start()
    try:
        for name, repeat in alarms.items():
            run.manager.add_alert(alarm(due, name, timezone="UTC", **repeat))
        # the daily call of an alarm for tomorrow comes today
        other = run.manager.add_alert(alarm(due + DAY, "another weekday", timezone="UTC",
                                            repeat_days={tomorrow}))
        run.await_requests_sent(*run.manager.pending_ids)
        run.scheduled.clear()
        # a name that already repeats is not scheduled again
        run.skill.cancel_scheduled_event(other)
        run.skill.schedule_repeating_event(
            run.manager._handle_alert_expiration, due, DAY.total_seconds(),
            {"alert_reason": "expiration"}, name=other)
        run.await_requests_sent(other)
        while dt.datetime.now(dt.timezone.utc) < due + dt.timedelta(seconds=3):
            run.service.tick()
            time.sleep(0.1)
        assert sorted(alert.alert_name for alert in run.expired) == \
            sorted(alarms)
        assert other in run.manager.pending_alerts
    finally:
        run.stop()


def test_a_first_time_outside_the_list_of_weekdays(ringing):
    """"Wake me tomorrow at 7 and every weekday", said on a Friday."""
    run = ringing().start()
    ident = run.manager.add_alert(alarm(SEVEN + 5 * DAY, **REPEATS["weekdays"]))  # Saturday
    run.await_requests_sent(ident)
    assert [day for day in range(9) if run.rings_at(SEVEN + day * DAY)] == [5, 7, 8]


@pytest.mark.parametrize("rang_before", [False, True])
def test_a_series_that_is_moved_to_a_saturday(ringing, rang_before):
    """"Move my alarm to Saturday at 9", and yes to the question about the series."""
    run = ringing().start()
    ident = run.add(**REPEATS["weekdays"])
    if rang_before:
        assert run.rings_at(SEVEN)
    run.scheduled.clear()
    nine = SEVEN + dt.timedelta(hours=2)
    run.manager.reschedule_alert(run.manager._pending_alerts[ident], nine + 5 * DAY)
    run.await_requests_sent(ident)
    rings = [moment for day in range(1, 9) for moment in (SEVEN + day * DAY, nine + day * DAY)
             if run.rings_at(moment)]
    assert rings == [nine + day * DAY for day in (5, 7, 8)]


# The alarm time passes while the device is off. Each store in test/stores is
# the alerts.json that the version wrote on SUNDAY: alarms at SEVEN, once,
# daily, on weekdays and every two hours, with their name as ident.

STORES = os.path.join(os.path.dirname(__file__), "stores")
AFTER = {"once": None, "daily": DAY, "weekdays": DAY, "two-hourly": dt.timedelta(hours=2)}


@pytest.mark.parametrize("version", ["0.1.28", "0.6.3a1", "this version"])
@pytest.mark.parametrize("name", AFTER)
def test_an_alarm_that_passed_while_the_device_was_off(ringing, tmp_path, version, name):
    if version == "this version":
        first = ringing().start()
        repeat = {"two-hourly": {"repeat_frequency": AFTER["two-hourly"]}, **REPEATS}
        first.manager.add_alert(alarm(SEVEN, name, context={"ident": name}, **repeat.get(name, {})))
        first.await_requests_sent(name)
        first.stop()
    else:
        with open(os.path.join(STORES, f"{version}.json")) as store:
            alerts = json.load(store)
        alerts = {state: {ident: alert for ident, alert in idents.items() if ident == name}
                  for state, idents in alerts.items()}
        (tmp_path / "alerts.json").write_text(json.dumps(alerts))

    first_run = SEVEN + dt.timedelta(minutes=30)
    run = ringing(first_run)
    if AFTER[name]:
        run.await_requests_sent(name)
    run.start()
    run.run_until(first_run)
    assert run.rang == 0, "an alarm half an hour late does not ring"
    missed = run.manager.missed_alerts
    assert list(missed) == [name]
    assert dt.datetime.fromisoformat(missed[name].data["next_expiration_time"]) == SEVEN
    if not AFTER[name]:
        assert run.manager.pending_alerts == {}
        return
    assert run.manager.pending_alerts[name].expiration == SEVEN + AFTER[name]
    AlertSkill.handle_missed_alerts(run.skill, None)
    assert run.manager.missed_alerts == {}
    for occurrence in (1, 2):
        assert run.rings_at(SEVEN + occurrence * AFTER[name])


def test_a_series_that_ended_while_the_device_was_off(ringing):
    first = ringing().start()
    ident = first.add(until=SEVEN + dt.timedelta(hours=1), **REPEATS["daily"])
    first.stop()
    run = ringing(SEVEN + dt.timedelta(hours=3))
    run.start()
    run.run_until(SEVEN + dt.timedelta(hours=3))
    assert list(run.manager.missed_alerts) == [ident]
    assert run.manager.pending_alerts == {}
    assert not run.rings_at(SEVEN + DAY)


@every_repeat
def test_an_alarm_during_a_short_restart(ringing, repeat):
    first = ringing().start()
    ident = first.add(**repeat)
    first.stop()
    run = ringing(SEVEN + dt.timedelta(seconds=10))
    run.await_requests_sent(ident)
    run.start()
    assert list(run.manager.missed_alerts) == [ident]
    assert run.rings_at(SEVEN + DAY)


@every_repeat
def test_the_device_is_off_after_a_day_that_rang(ringing, repeat):
    first = ringing().start()
    ident = first.add(**repeat)
    first.on_sound = lambda: first.skill._dismiss_alert(ident)
    assert first.rings_at(SEVEN)
    first.stop()
    nine = SEVEN + DAY + dt.timedelta(hours=2)
    run = ringing(nine)
    run.await_requests_sent(ident)
    run.start()
    run.run_until(nine)
    assert run.rang == 0
    assert list(run.manager.missed_alerts) == list(run.manager.pending_alerts) == [ident]
    assert run.rings_at(SEVEN + 2 * DAY)


@every_repeat
def test_a_restart_after_a_list_of_alerts_that_are_due(ringing, repeat):
    """The list moves the alert to the next day, and the skill stops before
    the scheduler calls."""
    first = ringing().start()
    ident = first.add(**repeat)
    first.traveller.move_to(SEVEN + dt.timedelta(seconds=1))
    first.manager.get_alerts()
    first.stop()
    later = SEVEN + dt.timedelta(minutes=10)
    run = ringing(later)
    run.await_requests_sent(ident)
    run.start()
    run.run_until(later)
    assert run.rings_at(SEVEN + DAY)
    assert run.rings_at(SEVEN + 2 * DAY)


@every_repeat
def test_a_list_of_alerts_before_and_during_the_ring(ringing, repeat):
    run = ringing().start()
    run.add(**repeat)
    run.on_sound = run.manager.get_alerts
    for day in range(3):
        run.traveller.move_to(SEVEN + day * DAY + dt.timedelta(seconds=1))
        run.manager.get_alerts()
        assert run.rings_at(SEVEN + day * DAY), f"day {day + 1}"


@every_repeat
def test_a_series_that_is_moved_to_eight(ringing, repeat):
    run = ringing().start()
    ident = run.add(**repeat)
    run.on_sound = lambda: run.skill._dismiss_alert(ident)
    assert run.rings_at(SEVEN)
    eight = SEVEN + dt.timedelta(hours=1)
    run.scheduled.clear()
    run.manager.reschedule_alert(run.manager._pending_alerts[ident], eight + DAY)
    run.await_requests_sent(ident)
    rings = [moment for day in range(1, 4) for moment in (SEVEN + day * DAY, eight + day * DAY)
             if run.rings_at(moment)]
    assert rings == [eight + day * DAY for day in range(1, 4)]


@pytest.mark.parametrize("friday", [dt.datetime(2027, 3, 26, 7, 30), dt.datetime(2026, 10, 23, 7, 30)],
                         ids=["spring", "autumn"])
def test_a_weekday_alarm_rings_after_the_clock_change(ringing, friday):
    start = friday.replace(tzinfo=LISBON)
    evening = start - dt.timedelta(hours=10)
    run = ringing(evening)
    run.clock.now = evening
    run.start()
    ident = run.manager.add_alert(alarm(start, timezone="Europe/Lisbon", **REPEATS["weekdays"]))
    run.await_requests_sent(ident)
    rings = []
    for day in range(5):
        wall = (start + day * DAY).astimezone(dt.timezone.utc)
        for moment in (wall - dt.timedelta(minutes=59), wall):
            if run.rings_at(moment):
                rings.append(moment.astimezone(LISBON).strftime("%a %H:%M"))
    assert rings == ["Fri 07:30", "Mon 07:30", "Tue 07:30"]


@every_repeat
def test_a_new_time_in_the_calendar_replaces_the_old_one(ringing, repeat):
    """The calendar has a new time for the series while a missed copy exists."""
    run = ringing().start()
    ident = run.add(**repeat)
    run.manager.mark_alert_synchron(run.manager._pending_alerts[ident])
    assert run.rings_at(SEVEN)
    assert list(run.manager.missed_alerts) == [ident]
    eight = SEVEN + dt.timedelta(hours=1)
    edited = alarm(eight + DAY, context={"ident": ident}, **repeat)
    with patch.object(AlertManager, "dav_active", True), \
            patch.object(run.manager, "get_dav_calendars", return_value=[Mock()]), \
            patch("ovos_skill_alerts.util.alert_manager.get_dav_items", return_value=[edited]):
        run.manager.sync_dav()
    run.await_next_occurrence(ident)
    assert list(run.manager.missed_alerts) == [ident]
    assert not run.rings_at(SEVEN + DAY)
    assert run.rings_at(eight + DAY)
