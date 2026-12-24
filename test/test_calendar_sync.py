"""What the CalDAV sync does with alerts that it does not find in the calendar.

The calendar holds real iCalendar entries and is read by the code that reads
a real one; only the network is replaced.
"""
import datetime as dt
from unittest.mock import patch

import pytest
from caldav import Event
from caldav.lib.error import DAVError, NotFoundError

from ovos_skill_alerts.util import AlertType
from ovos_skill_alerts.util.alert import Alert
from test_scheduler_adoption import DAY, SEVEN, every_repeat, ringing  # noqa: F401

SERVICE = "nextcloud"
UID = "5f1c3e0a-7d43-4c55-9a0e-2f6f0b7c1d2e"


class Calendar:
    """A calendar on a server: its entries by their UID."""

    id, name = SERVICE, "personal"

    def __init__(self):
        self.entries = {}
        self.error = None

    def put(self, *lines, uid=UID):
        self.entries[uid] = "\r\n".join((
            "BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//test", "BEGIN:VEVENT", f"UID:{uid}",
            "SUMMARY:dentist", "DTSTAMP:20261101T200000Z", *lines, "END:VEVENT", "END:VCALENDAR", ""))

    def date_search(self, start, end):
        if self.error:
            raise self.error
        events = [Event(data=entry) for entry in self.entries.values()]
        for event in events:
            event.expand_rrule(start, end)
        return [event for event in events if event.icalendar_instance.subcomponents]

    def todos(self, sort_keys):
        return []

    def event_by_uid(self, uid):
        if self.error:
            raise self.error
        if uid not in self.entries:
            raise NotFoundError(uid)
        return Event(data=self.entries[uid])


@pytest.fixture
def calendar():
    return Calendar()


@pytest.fixture
def run(ringing, calendar):  # noqa: F811
    run = ringing().start()
    run.manager._dav_clients = {SERVICE: "connected"}
    with patch.object(run.manager, "get_dav_calendars", return_value=[calendar]), \
            patch.object(run.manager, "get_dav_calendar", return_value=calendar):
        yield run


def _add_synced(run, calendar, service=SERVICE, **repeat):
    """An alert that the user made by voice and that is in the calendar."""
    calendar.put("DTSTART:20261102T070000Z")
    run.manager.add_alert(Alert.create(
        expiration=SEVEN, alert_name="dentist", alert_type=AlertType.REMINDER,
        dav_service=service, dav_calendar=calendar.name, context={"ident": UID}, **repeat))
    run.await_requests_sent(UID)
    run.manager.mark_alert_synchron(run.manager._pending_alerts[UID])


@every_repeat
@pytest.mark.parametrize("while_it_rings", [False, True], ids=["missed", "ringing"])
def test_a_deleted_series_rings_no_more(run, calendar, repeat, while_it_rings):
    _add_synced(run, calendar, **repeat)

    def delete():
        calendar.entries.clear()
        run.manager.sync_dav()

    if while_it_rings:
        run.on_sound = delete
    assert run.rings_at(SEVEN)
    if not while_it_rings:
        delete()
    run.await_schedules()
    assert list(run.manager.missed_alerts) == [UID], "the user still hears what was missed"
    assert run.manager.pending_alerts == {}
    assert not run.rings_at(SEVEN + DAY)


@every_repeat
@pytest.mark.parametrize("dismissed", [False, True], ids=["missed", "dismissed"])
def test_a_series_whose_entry_is_in_the_past_rings_on(run, calendar, repeat, dismissed):
    """The calendar entry of an alert has no repeat, only the first date."""
    _add_synced(run, calendar, **repeat)
    if dismissed:
        run.on_sound = lambda: run.skill._dismiss_alert(UID)
    assert run.rings_at(SEVEN)
    run.manager.sync_dav()
    assert run.rings_at(SEVEN + DAY)


def test_a_deleted_event_does_not_ring(run, calendar):
    _add_synced(run, calendar)
    calendar.entries.clear()
    run.manager.sync_dav()
    run.await_schedules()
    assert run.manager.pending_alerts == run.manager.missed_alerts == {}
    assert not run.rings_at(SEVEN)


def test_an_event_that_was_moved_out_of_the_next_year_does_not_ring(run, calendar):
    _add_synced(run, calendar)
    calendar.put("DTSTART:20281102T070000Z")
    run.manager.sync_dav()
    run.await_schedules()
    assert not run.rings_at(SEVEN)


def test_a_deleted_date_of_a_calendar_series_is_silent(run, calendar):
    calendar.put("DTSTART:20261102T070000Z", "RRULE:FREQ=DAILY")
    run.manager.sync_dav()
    assert run.manager.pending_alerts[UID].expiration == SEVEN
    calendar.put("DTSTART:20261102T070000Z", "RRULE:FREQ=DAILY", "EXDATE:20261102T070000Z")
    run.manager.sync_dav()
    run.run_until(SEVEN - dt.timedelta(minutes=5))
    assert not run.rings_at(SEVEN)
    assert run.rings_at(SEVEN + DAY)


@pytest.mark.parametrize("repeat", [{}, {"repeat_frequency": DAY}], ids=["event", "series"])
def test_a_calendar_that_cannot_be_read_deletes_nothing(run, calendar, repeat):
    _add_synced(run, calendar, **repeat)
    calendar.error = DAVError("no answer")
    with pytest.raises(DAVError):
        run.manager.sync_dav()
    assert list(run.manager.pending_alerts) == [UID]
    assert run.rings_at(SEVEN)


@pytest.mark.parametrize("repeat", [{}, {"repeat_frequency": DAY}], ids=["event", "series"])
def test_a_service_that_is_not_connected_deletes_nothing(run, calendar, repeat):
    """The skill connects to each service at its start; the sync reads the others."""
    _add_synced(run, calendar, service="offline", **repeat)
    calendar.entries.clear()
    run.manager.sync_dav()
    assert list(run.manager.pending_alerts) == [UID]
    assert run.rings_at(SEVEN)
