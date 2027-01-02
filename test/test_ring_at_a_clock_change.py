"""An alert rings at the right instant when the clock of its zone changes.

Each instant is computed by hand from the offset of the zone, in UTC.
Chicago is UTC-6 in winter and UTC-5 in summer. It skips 02:00 to 03:00 on 8
March 2026, at 08:00 UTC, and repeats 01:00 to 02:00 on 1 November, at 07:00 UTC.
"""
import datetime as dt
import time
from unittest.mock import Mock, patch

import icalendar
import pytest
import time_machine
from dateutil.tz import gettz
from ovos_bus_client.message import Message
from test_move_to_a_past_time import Run

from ovos_skill_alerts.util import EVERYDAY, AlertType
from ovos_skill_alerts.util.alert import Alert
from ovos_skill_alerts.util.alert_manager import sort_alerts_list

CHICAGO, LISBON = gettz("America/Chicago"), gettz("Europe/Lisbon")
PHOENIX, SANTIAGO = gettz("America/Phoenix"), gettz("America/Santiago")
#: 22:00 in Chicago on the evening before the change
MARCH_7, OCTOBER_31 = (2026, 3, 8, 4), (2026, 11, 1, 3)


def _utc(*when):
    return dt.datetime(*when, tzinfo=dt.timezone.utc)


def _in_utc(when):
    """Python calls a time in an hour that comes twice unequal to the same instant in UTC."""
    return when.astimezone(dt.timezone.utc)


@pytest.fixture
def start(tmp_path, monkeypatch):
    """``start(now)`` gives the skill at that UTC time. A second call is a restart."""
    # a handler on the bus stores the settings, and every skill with this id reads them
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    runs = []

    def stop():
        run, clock = runs.pop()
        run.skill.shutdown()
        run.skill.default_shutdown()
        run.service.shutdown()
        clock.stop()

    def _start(*now):
        if runs:
            stop()
        clock = time_machine.travel(_utc(*now), tick=False)
        runs.append((Run(tmp_path, clock.start()), clock))
        return runs[-1][0]

    yield _start
    stop()


def _rings_at(run, *instants):
    """One ring at each instant, and none in the time before it."""
    for count, instant in enumerate(instants):
        now, step = dt.datetime.now(dt.timezone.utc), dt.timedelta(minutes=30)
        while now + step < instant:
            now += step
            assert run.rings_by(now) == count, f"a ring at or before {now}"
        assert run.rings_by(instant - dt.timedelta(seconds=1)) == count
        assert run.rings_by(instant) == count + 1


@pytest.mark.parametrize("zone, now, alarm, ring", [
    (CHICAGO, MARCH_7, (2026, 3, 8, 1, 59), (2026, 3, 8, 7, 59)),
    (CHICAGO, MARCH_7, (2026, 3, 8, 3, 0), (2026, 3, 8, 8, 0)),
    # a skipped time is after the gap: 03:30 in Chicago, 02:30 in Lisbon
    (CHICAGO, MARCH_7, (2026, 3, 8, 2, 30), (2026, 3, 8, 8, 30)),
    (LISBON, (2026, 3, 28, 22), (2026, 3, 29, 1, 30), (2026, 3, 29, 1, 30)),
    # a time that comes twice is the first one
    (CHICAGO, OCTOBER_31, (2026, 11, 1, 1, 30), (2026, 11, 1, 6, 30)),
    (LISBON, (2026, 10, 24, 21), (2026, 10, 25, 1, 30), (2026, 10, 25, 0, 30)),
    # no change, UTC-7
    (PHOENIX, MARCH_7, (2026, 3, 8, 2, 30), (2026, 3, 8, 9, 30)),
    (PHOENIX, OCTOBER_31, (2026, 11, 1, 1, 30), (2026, 11, 1, 8, 30)),
])
def test_an_alarm_rings_once(start, zone, now, alarm, ring):
    run = start(*now)
    run.add(dt.datetime(*alarm, tzinfo=zone))
    _rings_at(run, _utc(*ring))
    assert run.rings_by(_utc(*ring) + dt.timedelta(hours=1)) == 1


def test_a_daily_alarm_rings_once_in_the_hour_that_comes_twice(start):
    run = start(*OCTOBER_31)
    run.add(dt.datetime(2026, 11, 1, 1, 30, tzinfo=CHICAGO), repeat_days=set(EVERYDAY))
    _rings_at(run, _utc(2026, 11, 1, 6, 30), _utc(2026, 11, 2, 7, 30))


CHANGES = [
    (CHICAGO, (2026, 3, 8, 7, 50)),     # 01:50, ten minutes before the change
    (CHICAGO, (2026, 11, 1, 6, 50)),    # the first 01:50
    (CHICAGO, (2026, 11, 1, 7, 30)),    # the second 01:30
    (LISBON, (2026, 3, 29, 0, 50)),
    (LISBON, (2026, 10, 25, 0, 50)),
    # midnight is skipped on 6 September and 23:00 comes twice on 4 April
    (SANTIAGO, (2026, 9, 6, 3, 50)),
    (SANTIAGO, (2026, 4, 5, 2, 50)),
    (PHOENIX, (2026, 3, 8, 7, 50)),
]


def _timer(run, now, zone, wait):
    run.add((now + wait).astimezone(zone), kind=AlertType.TIMER)


def _snooze(run, now, zone, wait):
    run.manager._active_alerts["gym"] = Alert.create(
        expiration=now.astimezone(zone), alert_name="gym",
        alert_type=AlertType.ALARM, context={"ident": "gym"})
    run.manager.snooze_alert("gym", wait)
    run.schedules(1)


def _create(run, zone, **data):
    """The answer to ``ovos.alerts.create`` from another skill."""
    answers = []
    run.bus.on("ovos.alerts.create.response", answers.append)
    with patch("ovos_skill_alerts.get_session_tz", return_value=zone), \
            patch.object(run.skill, "_update_homescreen"):
        run.bus.emit(Message("ovos.alerts.create", {"name": "gym", "lang": "en-US", **data}))
    return answers[-1].data


def _bus_timer(run, now, zone, wait):
    answer = _create(run, zone, alert_type="timer", duration=wait.total_seconds())
    assert answer["ok"], answer
    run.schedules(1)


@pytest.mark.parametrize("minutes", [20, 90])
@pytest.mark.parametrize("zone, now", CHANGES)
@pytest.mark.parametrize("begin", [_timer, _snooze, _bus_timer])
def test_minutes_are_real_minutes(start, begin, zone, now, minutes):
    run, wait = start(*now), dt.timedelta(minutes=minutes)
    begin(run, _utc(*now), zone, wait)
    _rings_at(run, _utc(*now) + wait)


@pytest.mark.parametrize("when", ["2026-11-01T06:49:00+00:00", "2026-11-01T01:49:00"])
def test_a_time_that_is_over_is_refused_on_the_bus(start, when):
    run = start(2026, 11, 1, 6, 50)     # the first 01:50
    assert _create(run, CHICAGO, alert_type="alarm", expiration=when) == {
        "ok": False, "error": "expiration is in the past"}


@pytest.mark.parametrize("begin", [_timer, _snooze, _bus_timer])
def test_a_restart_in_the_hour_that_comes_twice(start, begin):
    """90 minutes from the first 01:50. The restart is at the second 01:20."""
    run = start(2026, 11, 1, 6, 50)
    begin(run, _utc(2026, 11, 1, 6, 50), CHICAGO, dt.timedelta(minutes=90))
    _rings_at(start(2026, 11, 1, 7, 20), _utc(2026, 11, 1, 8, 20))


@pytest.mark.parametrize("handler, utterance", [
    ("handle_create_alarm", "set an alarm"),
    ("handle_create_reminder", "remind me to call mum")])
@pytest.mark.parametrize("now", [MARCH_7, OCTOBER_31])
def test_eight_hours_in_the_answer_to_when(start, now, handler, utterance):
    run = start(*now)
    with patch.multiple(run.skill, speak_dialog=Mock(), _display_alert=Mock(),
                        _update_homescreen=Mock(), ask_for_prenotification=Mock(),
                        get_response=Mock(return_value=dt.timedelta(hours=8))), \
            patch("ovos_skill_alerts.util.parse_utils.get_session_tz", return_value=CHICAGO), \
            patch("ovos_skill_alerts.util.alert.get_default_tz", return_value=CHICAGO), \
            patch("ovos_skill_alerts.util.alert.TZID", "America/Chicago"):
        getattr(run.skill, handler)(Message(
            "", {"utterance": utterance, "lang": "en-US"}, {"lang": "en-US"}))
    run.schedules(1)
    _rings_at(run, _utc(*now) + dt.timedelta(hours=8))


def test_the_next_alert_is_the_one_that_rings_first(start):
    start(2026, 11, 1, 6, 0)
    first, second = (
        Alert.create(expiration=_utc(2026, 11, 1, *clock).astimezone(CHICAGO))
        for clock in ((6, 50), (7, 10)))    # 01:50, and then the second 01:10
    assert sort_alerts_list([second, first]) == [first, second]


def test_every_eight_hours_is_said_as_eight_hours(start):
    run, speak = start(*OCTOBER_31), Mock()
    alert = Alert.create(
        expiration=dt.datetime(2026, 10, 31, 23, tzinfo=CHICAGO), alert_name="pills",
        alert_type=AlertType.REMINDER, repeat_frequency=8 * 3600)
    with patch.multiple(run.skill, speak_dialog=speak, _display_alert=Mock(),
                        _update_homescreen=Mock(), ask_for_prenotification=Mock()):
        run.skill.confirm_alert(alert, Message(
            "", {"utterance": "", "lang": "en-US"}, {"lang": "en-US"}))
    assert speak.call_args[0][1]["repeat"] == "eight hours"


def test_a_stopwatch_counts_real_time(start):
    run = start(2026, 11, 1, 6, 50)
    watch = Alert.create(expiration=_utc(2026, 11, 1, 6, 50).astimezone(CHICAGO))
    run.clock.move_to(_utc(2026, 11, 1, 7, 20))
    assert watch.stopwatch == dt.timedelta(minutes=30)


@pytest.mark.xfail(strict=True, reason="OpenVoiceOS/ovos-skill-alerts#579")
def test_eight_hours_later_is_eight_hours(start):
    """From 22:30 on 31 October, 03:30 UTC."""
    run = start(*OCTOBER_31)
    run.add(dt.datetime(2026, 10, 31, 22, 30, tzinfo=CHICAGO))
    run.ask("move my gym alarm eight hours later")
    run.schedules(1)
    _rings_at(run, _utc(2026, 11, 1, 11, 30))


@pytest.mark.xfail(strict=True, reason="OpenVoiceOS/ovos-skill-alerts#579")
def test_a_notice_eight_hours_before_is_eight_hours_before(start):
    """08:00 on 1 November is 14:00 UTC."""
    start(*OCTOBER_31)
    event = Alert.create(expiration=dt.datetime(2026, 11, 1, 8, tzinfo=CHICAGO),
                         prenotification=-8 * 3600)
    assert event.prenotification.timestamp() == _utc(2026, 11, 1, 6).timestamp()


def test_a_daily_alarm_goes_back_to_its_own_time(start):
    """Set on 6 March at 22:00 for 02:30. A restart comes after the late ring."""
    run = start(2026, 3, 7, 4)
    run.add(dt.datetime(2026, 3, 7, 2, 30, tzinfo=CHICAGO), repeat_days=set(EVERYDAY))
    _rings_at(run, _utc(2026, 3, 7, 8, 30), _utc(2026, 3, 8, 8, 30))
    _rings_at(start(2026, 3, 8, 9), _utc(2026, 3, 9, 7, 30), _utc(2026, 3, 10, 7, 30))


def test_a_daily_alarm_that_starts_in_the_skipped_hour(start):
    """A restart comes in the last hour before the ring."""
    run = start(*MARCH_7)
    run.add(dt.datetime(2026, 3, 8, 2, 30, tzinfo=CHICAGO), repeat_days=set(EVERYDAY))
    assert run.rings_by(_utc(2026, 3, 8, 7, 30)) == 0
    _rings_at(start(2026, 3, 8, 7, 45), _utc(2026, 3, 8, 8, 30), _utc(2026, 3, 9, 7, 30),
              _utc(2026, 3, 10, 7, 30))


def test_every_day_at_half_past_two_for_a_year(start):
    start(2026, 1, 1, 12)
    alarm = Alert.create(expiration=dt.datetime(2026, 1, 2, 2, 30, tzinfo=CHICAGO),
                         repeat_days=set(EVERYDAY))
    rings = [alarm.expiration] + [alarm.advance() for _ in range(364)]
    assert [ring.date() for ring in rings] == [
        dt.date(2026, 1, 2) + dt.timedelta(days=n) for n in range(365)]
    assert {ring.date(): ring.time() for ring in rings if ring.time() != dt.time(2, 30)} \
        == {dt.date(2026, 3, 8): dt.time(3, 30)}


def test_a_daily_alarm_is_moved_into_the_skipped_hour(start):
    run = start(*MARCH_7)
    run.add(dt.datetime(2026, 3, 7, 23, 30, tzinfo=CHICAGO), repeat_days=set(EVERYDAY))
    dialog, data = run.ask("move my gym alarm to tomorrow at 2:30 am")
    run.schedules(1)
    assert dialog == "confirm_alert_recurring"
    assert "half past three" in data["begin"]
    _rings_at(run, _utc(2026, 3, 8, 8, 30), _utc(2026, 3, 9, 7, 30))


def test_the_answer_names_the_time_of_the_ring(start):
    run, speak = start(*MARCH_7), Mock()
    with patch.multiple(run.skill, speak_dialog=speak, _display_alert=Mock(),
                        _update_homescreen=Mock()), \
            patch("ovos_skill_alerts.util.parse_utils.get_session_tz", return_value=CHICAGO):
        run.skill.handle_create_alarm(Message(
            "", {"utterance": "set an alarm for tomorrow at 2:30 am", "lang": "en-US"},
            {"lang": "en-US"}))
    run.schedules(1)
    assert "half past three" in speak.call_args[0][1]["begin"]
    assert speak.call_args[0][1]["remaining"] == "four hours thirty minutes"
    _rings_at(run, _utc(2026, 3, 8, 8, 30))


@pytest.mark.parametrize("later", [False, True])
def test_an_all_day_event_starts_on_its_day(start, later):
    """In Santiago, 6 September starts at 01:00, which is 04:00 UTC."""
    run = start(2026, 9, 5, 16)
    run.add(dt.datetime(2026, 9, 6, 20, tzinfo=SANTIAGO) if later else dt.date(2026, 9, 6),
            kind=AlertType.EVENT, timezone=SANTIAGO)
    event, = run.manager.pending_alerts.values()
    event.is_all_day = True
    assert event.expiration.isoformat() == "2026-09-06T01:00:00-03:00"


def test_the_end_goes_over_the_gap_too(start):
    start(*MARCH_7)
    event = Alert.create(expiration=dt.datetime(2026, 3, 8, 2, 15, tzinfo=CHICAGO),
                         until=dt.datetime(2026, 3, 8, 2, 45, tzinfo=CHICAGO))
    assert (event.expiration, event.until) == (_utc(2026, 3, 8, 8, 15), _utc(2026, 3, 8, 8, 45))
    event.until = dt.datetime(2026, 3, 8, 2, 50, tzinfo=CHICAGO)
    assert event.until == _utc(2026, 3, 8, 8, 50)


def test_a_daily_alarm_until_a_skipped_time_rings_that_day(start):
    run = start(2026, 3, 7, 4)
    end = dt.datetime(2026, 3, 8, 2, 30, tzinfo=CHICAGO)
    run.add(end - dt.timedelta(days=1), repeat_days=set(EVERYDAY), until=end)
    _rings_at(run, _utc(2026, 3, 7, 8, 30), _utc(2026, 3, 8, 8, 30))
    assert run.rings_by(_utc(2026, 3, 9, 8, 30)) == 2


def test_an_alarm_of_another_zone_moves_to_a_skipped_time(start):
    """A daily alarm of Tokyo. 02:30 in Chicago is 16:30 there on each later day."""
    run = start(*MARCH_7)
    run.add(dt.datetime(2026, 3, 7, 23, 30, tzinfo=CHICAGO).astimezone(gettz("Asia/Tokyo")),
            repeat_days=set(EVERYDAY))
    alarm, = run.manager.pending_alerts.values()
    run.manager.reschedule_alert(alarm, dt.datetime(2026, 3, 8, 2, 30, tzinfo=CHICAGO))
    run.schedules(1)
    _rings_at(run, _utc(2026, 3, 8, 8, 30), _utc(2026, 3, 9, 7, 30))


@pytest.mark.parametrize("due, instant", [
    ("DUE;TZID=America/Chicago:20260308T023000", (2026, 3, 8, 8, 30)),
    ("DUE:20260308T073000Z", (2026, 3, 8, 7, 30)),
    ("DUE;TZID=America/Phoenix:20260308T023000", (2026, 3, 8, 9, 30)),
])
def test_a_reminder_of_a_calendar(start, due, instant):
    start(*MARCH_7)
    todo = icalendar.Todo.from_ical("\r\n".join([
        "BEGIN:VTODO", "UID:gym", "SUMMARY:gym", "DTSTAMP:20260307T000000Z", due,
        "END:VTODO", ""]))
    assert Alert.from_ical(todo.property_items()).expiration == _utc(*instant)


def test_a_time_with_its_own_offset_stays(start):
    start(*MARCH_7)
    own = dt.datetime.fromisoformat("2026-03-08T02:30:00-05:00")
    assert Alert.create(expiration=own).expiration == _utc(2026, 3, 8, 7, 30)


#: ten minutes after the hour starts again, and 20 minutes before the ring
SECOND_HOUR = [
    (CHICAGO, (2026, 11, 1, 7, 10), (2026, 11, 1, 1, 30)),
    (LISBON, (2026, 10, 25, 1, 10), (2026, 10, 25, 1, 30)),
    (SANTIAGO, (2026, 4, 5, 3, 10), (2026, 4, 4, 23, 30)),
    (PHOENIX, (2026, 11, 1, 8, 10), (2026, 11, 1, 1, 30)),
]


@pytest.mark.parametrize("kind", [AlertType.ALARM, AlertType.REMINDER, AlertType.EVENT])
@pytest.mark.parametrize("zone, now, alarm", SECOND_HOUR)
def test_a_time_in_the_second_hour_rings_in_that_hour(start, zone, now, alarm, kind):
    run, ring = start(*now), _utc(*now) + dt.timedelta(minutes=20)
    run.add(dt.datetime(*alarm, tzinfo=zone), kind=kind)
    _rings_at(run, ring)
    assert run.rings_by(ring + dt.timedelta(days=1)) == 1


@pytest.mark.parametrize("zone, now, alarm", SECOND_HOUR)
def test_a_daily_alarm_in_the_second_hour(start, zone, now, alarm):
    """The next day has no change, so the next ring is 24 hours later."""
    run, ring = start(*now), _utc(*now) + dt.timedelta(minutes=20)
    run.add(dt.datetime(*alarm, tzinfo=zone), repeat_days=set(EVERYDAY))
    _rings_at(run, ring, ring + dt.timedelta(days=1))


@pytest.mark.parametrize("zone, now, alarm", SECOND_HOUR)
def test_a_move_to_a_time_in_the_second_hour(start, zone, now, alarm):
    run, ring = start(*now), _utc(*now) + dt.timedelta(minutes=20)
    ident = run.add(ring.astimezone(zone) + dt.timedelta(days=3))
    run.manager.reschedule_alert(run.manager.pending_alerts[ident],
                                 dt.datetime(*alarm, tzinfo=zone))
    run.schedules(1)
    _rings_at(run, ring)


@pytest.mark.parametrize("handler, utterance", [
    ("handle_create_alarm", "set an alarm for 1:30 am"),
    ("handle_create_reminder", "remind me to call mum at 1:30 am")])
def test_an_alert_said_in_the_second_hour(start, handler, utterance):
    run, speak = start(2026, 11, 1, 7, 10), Mock()
    with patch.multiple(run.skill, speak_dialog=speak, _display_alert=Mock(),
                        _update_homescreen=Mock(), ask_for_prenotification=Mock()), \
            patch("ovos_skill_alerts.util.parse_utils.get_session_tz", return_value=CHICAGO):
        getattr(run.skill, handler)(Message(
            "", {"utterance": utterance, "lang": "en-US"}, {"lang": "en-US"}))
    run.schedules(1)
    assert "half past one" in speak.call_args[0][1]["begin"]
    _rings_at(run, _utc(2026, 11, 1, 7, 30))


def test_a_bus_alarm_in_the_second_hour(start):
    run = start(2026, 11, 1, 7, 10)
    assert _create(run, CHICAGO, alert_type="alarm", expiration="2026-11-01T01:30:00")["ok"]
    run.schedules(1)
    _rings_at(run, _utc(2026, 11, 1, 7, 30))


@pytest.fixture
def chicago_system():
    """Sets the zone of the system, to which the calendar code converts each time.
    A test calls it after each move of the clock, because a move sets UTC."""
    with pytest.MonkeyPatch.context() as system:
        def _set():
            system.setenv("TZ", "America/Chicago")
            time.tzset()
        yield _set
    time.tzset()


def _calendar_item(kind, *times):
    """The properties of a calendar item, as the CalDAV client gives them."""
    return kind.from_ical("\r\n".join([
        f"BEGIN:{kind.name}", "UID:gym", "SUMMARY:gym", "DTSTAMP:20261001T000000Z", *times,
        f"END:{kind.name}", ""])).property_items()


def test_a_reminder_of_a_calendar_rings_once(start, chicago_system):
    """The calendar still holds it in the second hour. Its time is the first 01:30."""
    run, calendar = start(2026, 11, 1, 6, 0), Mock()
    todo = _calendar_item(icalendar.Todo, "DUE:20261101T063000Z")

    def sync():
        chicago_system()
        with patch.object(type(run.manager), "dav_active", True), \
                patch.object(run.manager, "get_dav_calendars", return_value=[calendar]), \
                patch("ovos_skill_alerts.util.dav_utils.get_default_tz", return_value=CHICAGO), \
                patch("ovos_skill_alerts.util.alert_manager.get_dav_items",
                      side_effect=lambda _: [Alert.from_ical(todo)]):
            run.manager.sync_dav()

    sync()
    run.schedules(1)
    _rings_at(run, _utc(2026, 11, 1, 6, 30))
    run.manager.rm_alert("gym")
    assert run.rings_by(_utc(2026, 11, 1, 7, 10)) == 1
    sync()
    for when in ((7, 29), (7, 30), (9, 0)):
        assert run.rings_by(_utc(2026, 11, 1, *when)) == 1


def test_an_event_of_a_calendar_keeps_its_times(start, chicago_system):
    """From the first 01:20 to the first 01:40, read at the second 01:10."""
    start(2026, 11, 1, 7, 10)
    chicago_system()
    event = Alert.from_ical(_calendar_item(
        icalendar.Event, "DTSTART:20261101T062000Z", "DTEND:20261101T064000Z"))
    assert (_in_utc(event.awaited_expiration), _in_utc(event.until)) == \
        (_utc(2026, 11, 1, 6, 20), _utc(2026, 11, 1, 6, 40))


def test_a_missed_ring_keeps_its_time(start):
    """A daily alarm for the first 01:30 is delivered at the second 01:10."""
    run = start(2026, 11, 1, 6, 0)
    ident = run.add(dt.datetime(2026, 11, 1, 1, 30, tzinfo=CHICAGO), repeat_days=set(EVERYDAY))
    run.schedules(1)
    run.clock.move_to(_utc(2026, 11, 1, 7, 10))
    # a read moves the alarm on to the next day
    assert run.manager.get_alert(ident).expiration == _utc(2026, 11, 2, 7, 30)
    assert run.rings_by(_utc(2026, 11, 1, 7, 10)) == 0
    assert _in_utc(run.manager.missed_alerts[ident].awaited_expiration) == \
        _utc(2026, 11, 1, 6, 30)


@pytest.mark.parametrize("seconds", [0, -1800, -3000])
def test_a_duration_that_is_not_positive_is_refused(start, seconds):
    """1800 and 3000 seconds before the second 01:10 is in the first hour."""
    run = start(2026, 11, 1, 7, 10)
    assert _create(run, CHICAGO, alert_type="timer", duration=seconds) == {
        "ok": False, "error": "expiration is in the past"}


def test_an_event_ends_in_the_second_hour_too(start):
    run = start(2026, 11, 1, 7, 10)
    assert _create(run, CHICAGO, alert_type="event", expiration="2026-11-01T01:20:00",
                   until="2026-11-01T01:40:00")["ok"]
    event, = run.manager.pending_alerts.values()
    assert (_in_utc(event.expiration), _in_utc(event.until)) == \
        (_utc(2026, 11, 1, 7, 20), _utc(2026, 11, 1, 7, 40))
    event.until = dt.datetime(2026, 11, 1, 1, 50, tzinfo=CHICAGO)
    assert _in_utc(event.until) == _utc(2026, 11, 1, 7, 50)


@pytest.mark.parametrize("now, alarm, stored", [
    # a stopwatch starts in the first hour, and is over at once
    ((2026, 11, 1, 6, 50, 1), (2026, 11, 1, 1, 50), (2026, 11, 1, 6, 50)),
    # both are over
    ((2026, 11, 1, 7, 40), (2026, 11, 1, 1, 30), (2026, 11, 1, 7, 30)),
    # the change of the next year
    ((2026, 11, 1, 7, 10), (2027, 11, 7, 1, 30), (2027, 11, 7, 6, 30)),
])
def test_which_of_the_two_hours_is_stored(start, now, alarm, stored):
    start(*now)
    alert = Alert.create(expiration=dt.datetime(*alarm, tzinfo=CHICAGO))
    assert alert.awaited_expiration == _utc(*stored)
