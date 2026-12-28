"""Alerts from a calendar: the ident is the UID of the calendar entry.

A UID holds characters, above all "@", that a bus message type does not allow
(OVOS-MSG-1 §2.1).
"""
import datetime as dt
import re
from unittest.mock import patch

import pytest

from ovos_skill_alerts.util import AlertState, AlertType
from ovos_skill_alerts.util.alert import Alert
from ovos_skill_alerts.util.alert_manager import AlertManager
from test_scheduler_adoption import SEVEN, SKILL_ID, assistant, clock, ringing  # noqa: F401

# the forms in which calendars write a UID (RFC 5545 §3.8.4.7)
UIDS = {
    "google": "7kukuqrfedlm2f9t0gu2c3s4rk@google.com",
    "google series": "7kukuqrfedlm2f9t0gu2c3s4rk_R20261102T070000@google.com",
    "nextcloud": "5f1c3e0a-7d43-4c55-9a0e-2f6f0b7c1d2e",
    "apple": "8A2B6E0F-3C1D-4E5F-9A7B-0C1D2E3F4A5B",
    "outlook": "040000008200E00074C5B7101A82E00800000000B0C1D2E3F4A5DA01"
               "000000000000000010000000A1B2C3D4E5F60718293A4B5C6D7E8F90",
    "rfc 5545": "19960401T080045Z-4000F192713-0052@example.com",
    "other": "{Birthday of Zoë} 1/2..pre",
    "colon": "urn:uuid:5f1c3e0a-7d43-4c55-9a0e-2f6f0b7c1d2e",
}
every_uid = pytest.mark.parametrize("uid", UIDS.values(), ids=UIDS)
NAME = re.compile(r"[A-Za-z0-9_-]+(\.[A-Za-z0-9_-]+)*")


def _event(clock, uid, **kwargs):  # noqa: F811
    return Alert.create(expiration=clock.now + dt.timedelta(minutes=10), alert_name="dentist",
                        alert_type=AlertType.EVENT, context={"ident": uid}, **kwargs)


def _names(uid):
    return [AlertManager._schedule_name(uid, reason) for reason in ("expiration", "prenotification")]


@every_uid
def test_a_calendar_event_is_announced(assistant, clock, uid):  # noqa: F811
    run = assistant().start()
    run.manager.add_alert(_event(clock, uid, prenotification=-300))
    run.await_requests_sent(*_names(uid))
    start = clock.now
    run.run_until(start + dt.timedelta(minutes=5, seconds=1))
    assert [alert.ident for alert in run.prenotified] == [uid]
    assert run.expired == []
    run.run_until(start + dt.timedelta(minutes=10, seconds=1))
    assert [alert.ident for alert in run.expired] == [uid]


@every_uid
def test_a_removed_calendar_event_leaves_no_schedule(assistant, clock, uid):  # noqa: F811
    run = assistant().start()
    run.manager.add_alert(_event(clock, uid, prenotification=-300))
    run.await_requests_sent(*_names(uid))
    run.manager.rm_alert(uid, AlertState.PENDING)
    run.await_schedules()


# the scheduler refuses a name with ":", so no version saved one
@pytest.mark.parametrize("uid", [uid for uid in UIDS.values() if ":" not in uid])
def test_a_calendar_event_that_an_older_version_saved(assistant, clock, uid):  # noqa: F811
    """Its schedules have the UID itself as their name."""
    first = assistant().start()
    first.manager.add_alert(_event(clock, uid, prenotification=-300))
    first.await_requests_sent(*_names(uid))
    for name in _names(uid):
        first.skill.cancel_scheduled_event(name)
    first.await_schedules()
    start = clock.now
    for name, minutes in ((uid, 10), (f"{uid}.pre", 5)):
        first.skill.schedule_event(lambda message: None, start + dt.timedelta(minutes=minutes),
                                   {}, name=name)
    first.await_schedules(uid, f"{uid}.pre")
    first.stop()

    second = assistant()
    second.await_requests_sent(*_names(uid))
    second.start()
    second.await_schedules(*_names(uid))
    second.run_until(start + dt.timedelta(minutes=5, seconds=1))
    second.run_until(start + dt.timedelta(minutes=10, seconds=1))
    assert [alert.ident for alert in second.prenotified] == [uid]
    assert [alert.ident for alert in second.expired] == [uid]


@every_uid
def test_a_calendar_event_during_a_time_off_is_missed(assistant, clock, uid):  # noqa: F811
    first = assistant().start()
    first.manager.add_alert(_event(clock, uid))
    first.await_requests_sent(_names(uid)[0])
    first.stop()
    clock.advance(minutes=40)
    second = assistant()
    second.await_requests_sent(_names(uid)[0])
    second.start()
    second.service.tick()
    assert second.expired == []
    assert list(second.manager.missed_alerts) == [uid]
    assert second.manager.pending_alerts == {}


@pytest.mark.parametrize("cleared", [False, True])
@pytest.mark.parametrize("uid", [UIDS["google"], UIDS["other"]], ids=["google", "other"])
def test_a_missed_event_that_an_older_version_saved(ringing, uid, cleared):  # noqa: F811
    """No alert is pending, and the old schedule would be due at each start.
    The user can have cleared the missed alert before the update."""
    first = ringing().start()
    first.manager.add_alert(Alert.create(expiration=SEVEN, alert_name="dentist",
                                         alert_type=AlertType.EVENT, context={"ident": uid}))
    first.await_requests_sent(_names(uid)[0])
    first.skill.cancel_scheduled_event(_names(uid)[0])
    first.await_schedules()
    first.skill.schedule_event(lambda message: None, SEVEN, {}, name=uid)
    first.await_schedules(uid)
    if cleared:
        with patch.object(first.manager, "_cancel_scheduled_event"):
            first.manager.rm_alert(uid, AlertState.PENDING)
    first.stop()

    first.traveller.move_to(SEVEN + dt.timedelta(hours=1))
    second = ringing()
    second.clock.now = SEVEN + dt.timedelta(hours=1)
    second.await_schedules()
    second.start()
    assert list(second.manager.missed_alerts) == ([] if cleared else [uid])
    assert second.manager.pending_alerts == {}


def test_each_uid_has_names_of_its_own():
    idents = [*UIDS.values(), "a@b", "a@b.pre", "a b", "a.b", "a..b", "a_b", "a-b", "ä", "Ä", ".pre"]
    idents += [name for ident in idents for name in _names(ident)]
    idents = set(idents)
    names = [name for ident in idents for name in _names(ident)]
    assert len(set(names)) == len(names)
    assert not [name for name in names if not NAME.fullmatch(f"{SKILL_ID}.{name}")]


@pytest.mark.parametrize("ident", [UIDS["nextcloud"], UIDS["apple"], UIDS["outlook"],
                                   "snoozed_5f1c3e0a-7d43-4c55-9a0e-2f6f0b7c1d2e"])
def test_the_name_of_a_saved_alert_stays(ident):
    assert _names(ident) == [ident, f"{ident}.pre"]
