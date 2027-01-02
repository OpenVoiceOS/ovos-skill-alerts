# NEON AI (TM) SOFTWARE, Software Development Kit & Application Framework
# All trademark and other rights reserved by their respective owners
# Copyright 2008-2022 Neongecko.com Inc.
# Contributors: Daniel McKnight, Guy Daniels, Elon Gasper, Richard Leeds,
# Regina Bloomstine, Casimiro Ferreira, Andrii Pernatii, Kirill Hrymailo
# BSD-3 License
# Redistribution and use in source and binary forms, with or without
# modification, are permitted provided that the following conditions are met:
# 1. Redistributions of source code must retain the above copyright notice,
#    this list of conditions and the following disclaimer.
# 2. Redistributions in binary form must reproduce the above copyright notice,
#    this list of conditions and the following disclaimer in the documentation
#    and/or other materials provided with the distribution.
# 3. Neither the name of the copyright holder nor the names of its
#    contributors may be used to endorse or promote products derived from this
#    software without specific prior written permission.
# THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS"
# AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO,
# THE IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR
# PURPOSE ARE DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT HOLDER OR
# CONTRIBUTORS  BE LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL,
# EXEMPLARY, OR CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT LIMITED TO,
# PROCUREMENT OF SUBSTITUTE GOODS OR SERVICES; LOSS OF USE, DATA,
# OR PROFITS;  OR BUSINESS INTERRUPTION) HOWEVER CAUSED AND ON ANY THEORY OF
# LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY, OR TORT (INCLUDING
# NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE OF THIS
# SOFTWARE,  EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.

import os
import re
import time
from contextvars import ContextVar
from copy import deepcopy
from datetime import datetime, timedelta
from functools import partial
from threading import RLock
from typing import List, Optional

from chronologia import spoken
from dateutil.relativedelta import relativedelta
from ovos_bus_client.message import Message
from ovos_bus_client.session import SessionManager
from ovos_skill_alerts.util import AlertState, MatchLevel, AlertPriority, WEEKDAYS
from ovos_skill_alerts.util.alert import Alert, AlertType, DAVType, LOCAL_USER
from ovos_skill_alerts.util.alert_manager import AlertManager, SYNC_LOCK
from ovos_skill_alerts.util.config import use_24h_format, get_session_tz, DEFAULT_SETTINGS
from ovos_skill_alerts.util.locale import (
    translate,
    voc_match,
    spoken_duration,
    spoken_alert_type,
    spoken_clock,
    spoken_day,
    spoken_day_and_clock,
    spoken_weekday,
    spoken_number,
    get_alert_dialog_data,
    get_alert_type_from_intent,
    datetime_display
)
from ovos_skill_alerts.util.parse_utils import parse_media_time_from_message
from ovos_skill_alerts.util.media import (
    ocp_query,
    ocp_request,
    get_media_source_from_intent
)
from ovos_skill_alerts.util.parse_utils import (
    add_elapsed,
    tokenize_utterance,
    build_alert_from_intent,
    first_repeat,
    parse_alert_name_from_message,
    parse_timedelta_from_message,
    parse_relative_time_from_message,
    split_move_request,
    parse_timeframe_from_message,
    alerts_at_requested_clock,
    has_exception,
    means_no_alert_at_clock,
    alerts_in_answer,
    has_chosen_name,
    parse_alert_name_and_time_from_message,
    parse_end_condition_from_message,
    parse_alert_priority_from_message,
    parse_audio_file_from_message,
    parse_repeat_from_message,
    get_week_range,
    validate_dt_or_delta,
    validate_number,
    fuzzy_match,
    fuzzy_match_alerts
)
from ovos_skill_alerts.util.ui_models import build_gui_data
from ovos_utils import create_daemon, classproperty
from ovos_utils.log import LOG
from ovos_utils.process_utils import RuntimeRequirements
from ovos_utils.sound import play_audio
from ovos_utterance_normalizer import UtteranceNormalizerPlugin
from ovos_workshop.decorators import intent_handler
from ovos_workshop.skills.converse import ConversationalSkill
from ovos_workshop.skills.ovos import join_word_list

_CANCEL_IS_AN_ANSWER: ContextVar[bool] = ContextVar("_CANCEL_IS_AN_ANSWER", default=False)


class AlertSkill(ConversationalSkill):
    def __init__(self, *args, **kwargs):
        # kwarg only used for unittests
        if "alerts_path" in kwargs:
            self.alerts_path = kwargs.pop("alerts_path")
        else:
            self.alerts_path = None

        self._alert_manager = None
        self._gui_timer_lock = RLock()

        super().__init__(*args, **kwargs)

    @classproperty
    def runtime_requirements(self):
        return RuntimeRequirements(internet_before_load=False,
                                   network_before_load=False,
                                   gui_before_load=False,
                                   requires_internet=False,
                                   requires_network=False,
                                   requires_gui=False,
                                   no_internet_fallback=True,
                                   no_network_fallback=True,
                                   no_gui_fallback=True)

    @property
    def alert_manager(self) -> AlertManager:
        """
        Get the AlertManager that tracks all Alert objects and their statuses.
        """
        if not self._alert_manager:
            raise RuntimeError("Requested AlertManager before initialize")
        return self._alert_manager

    @property
    def speak_alarm(self) -> bool:
        """
        If true, speak dialog for expired alarms instead of playing audio files.
        """
        return self.settings.get('speak_alarm', False)

    @property
    def speak_timer(self) -> bool:
        """
        If true, speak dialog for expired alarms instead of playing audio files.
        """
        return self.settings.get('speak_timer', True)

    def _find_sound(self, name) -> Optional[str]:
        """
        The path of a sound file, or None after an error in the log
        :param name: a full path, or the name of a resource of the skill
        """
        if isinstance(name, str):
            if os.path.isfile(name):
                return name
            # find_resource raises for a full path, and it logs a missing name
            if not os.path.isabs(name):
                try:
                    found = self.find_resource(name, "snd")
                    # it takes the name as a pattern: "*" finds any file
                    if not found or os.path.basename(found) == os.path.basename(name):
                        return found
                except ValueError:  # "**beep" is no valid pattern
                    pass
        LOG.error(f"This is no sound file: {name!r}")
        return None

    @property
    def alarm_sound_file(self) -> str:
        """
        Return the path of the alarm sound in the settings, else of the default
        """
        filename = self.settings.get('sound_alarm')
        return (filename and self._find_sound(filename)) or \
            os.path.join(os.path.dirname(__file__), 'res', 'snd', 'default-alarm.wav')

    @property
    def timer_sound_file(self) -> str:
        """
        Return the path of the timer sound in the settings, else of the default
        """
        filename = self.settings.get('sound_timer')
        return (filename and self._find_sound(filename)) or \
            os.path.join(os.path.dirname(__file__), 'res', 'snd', 'default-timer.wav')

    @property
    def play_volume(self) -> float:
        """
        Return the volume to play audio files at, 1 for 100 percent
        """
        try:
            percent = int(self.settings.get("play_volume"))
        except (TypeError, ValueError):
            percent = -1
        if percent < 0:
            LOG.error("Invalid `play_volume` in settings, the default is used")
            percent = DEFAULT_SETTINGS["play_volume"]
        return percent / 100

    @property
    def snooze_duration(self) -> timedelta:
        """
        Get default snooze duration
        """
        snooze_minutes = self.settings.get('snooze_mins') or 15
        if not isinstance(snooze_minutes, int):
            LOG.error(f'Invalid `snooze_minutes` in settings. '
                      f'Expected int but got: {snooze_minutes}')
            snooze_minutes = 15
        return timedelta(minutes=snooze_minutes)

    @property
    def alert_timeout_seconds(self) -> int:
        """
        Return the number of seconds to repeat an alert before marking it missed
        """
        timeout_minutes = self.settings.get('timeout_min') or 1
        if not isinstance(timeout_minutes, (int, float,)) or timeout_minutes < 0:
            LOG.error(f'Invalid `timeout_min` in settings. '
                      f'Expected a positive number but got: {timeout_minutes!r}')
            timeout_minutes = 1
        return 60 * timeout_minutes

    @property
    def use_24hour(self) -> bool:
        return use_24h_format()

    def initialize(self):
        # merge default settings
        for k, v in DEFAULT_SETTINGS.items():
            if k not in self.settings:
                self.settings[k] = v

        # Initialize manager with any cached alerts
        self._alert_manager = AlertManager(
            self.alerts_path or self.file_system.path,
            self,
            (
                self._alert_prenotification,
                self._alert_expired,
            ),
        )

        self.dav_services = list()
        self.sync_frequency: int = 0

        # settings callback
        self.settings_change_callback = self._init_dav_clients

        # Update Homescreen UI models
        # this is (falsely) assuming gui connected == skill homescreen
        if self.gui.connected:
            self.add_event("ovos.homescreen.displayed", self.on_ready, once=True)  # homescreen >0.0.3a6
        else:
            self.add_event("mycroft.ready", self.on_ready, once=True)

        self.add_event("ovos.alerts.get_alerts", self._event_get_alerts)
        # what other skills may ask of alerts, quietly: the asker speaks
        self.add_event("ovos.alerts.create", self._event_create_alert)
        self.add_event("ovos.alerts.cancel", self._event_cancel_alert)
        self.add_event("ovos.alerts.dismiss_notification",
                       self._gui_dismiss_notification)
        self.add_event("ovos.gui.show.active.timers", self._on_display_gui)
        self.add_event("ovos.gui.show.active.alarms", self._on_display_gui)

        self.gui.register_handler("ovos.alerts.cancel_timer",
                                  self._gui_cancel_timer)
        self.gui.register_handler("ovos.alerts.cancel_alarm",
                                  self._event_cancel_alarm)
        self.add_event("ovos.alerts.cancel_alarm",
                       self._event_cancel_alarm)
        self.gui.register_handler("ovos.alerts.snooze_alarm",
                                  self._event_snooze_alarm)
        self.add_event("ovos.alerts.snooze_alarm",
                       self._event_snooze_alarm)

    def on_ready(self, _: Message):
        """
        On ready, update the Home screen elements
        """
        # wait until gui is ready to receive update_homescreen messages
        time.sleep(2)
        self._update_homescreen()
        self._init_dav_clients()

    def _init_dav_clients(self):
        # Initialize DAV clients and voice errors regarding DAV
        with SYNC_LOCK:
            dav_services = self.settings.get("services", "").split(",")
            sync_frequency = int(self.settings.get("frequency", 15))
            if dav_services != self.dav_services or \
                    sync_frequency != self.sync_frequency:
                if dav_services[0]:
                    LOG.debug(f"Init DAV Client for {','.join(dav_services)}")
                errors = self._alert_manager.init_dav_clients(dav_services,
                                                              sync_frequency)
                for dialog, services in errors.items():
                    if services:
                        self.speak_dialog(dialog,
                                          {"services": join_word_list(services,
                                                                      connector="and",
                                                                      sep=",",
                                                                      lang=self.lang)})
                self.dav_services = dav_services
                self.sync_frequency = sync_frequency

    # Intent Handlers
    #@killable_intent()
    @intent_handler("create_alarm.intent")
    def handle_create_alarm(self, message: Message):
        """
        Intent handler for creating an alarm. The dedicated media-alarm
        template's phrasings ("set an alarm with music at 7 am", "wake me
        up with music") were folded into this template, as were the wake
        forms that create_alarm_alt.intent used to carry, so a matched
        {mediakind} slot means this is a request
        for a media alarm -- branch to the OCP path instead of building a
        plain alarm.
        :param message: Message associated with request
        """
        alarm = build_alert_from_intent(message)
        if alarm.expiration is None:
            time_ = self.get_response(
                "alarm_ask_time", num_retries=0,
                validator=partial(validate_dt_or_delta, alert=alarm,
                                  request=message.data["utterance"])
            )
            if isinstance(time_, datetime):
                alarm.move(time_)
            elif isinstance(time_, timedelta):
                alarm.move(add_elapsed(alarm.created, time_))
            else:
                self.speak_dialog("error_no_time", {"kind": "alarm"}, wait=True)
                return

        if message.data.get("mediakind"):
            return self.handle_ocp_alarm(message, alarm)

        self.confirm_alert(alarm, message)

    def handle_ocp_alarm(self, message: Message, alarm: Alert):
        """
        Handler for creating an alarm that plays media via OCP. Reached via
        handle_create_alarm's {mediakind} branch (create_alarm.intent) --
        this used to be its own dedicated intent file/decorator, now folded
        in.
        :param message: Message associated with request
        :param alarm: The new alarm, with its expiration already resolved
        """
        if not self.bus.wait_for_response(Message("ovos.common_play.ping"),
                                          "ovos.common_play.pong"):
            return self.speak_dialog("ocp_missing")

        ocp_result = self._ocp_query(message)
        if ocp_result is None:
            return self.speak_dialog("ocp_breaking_up")

        alarm.ocp_request = ocp_result
        assert alarm.media_type == "ocp"
        self.confirm_alert(alarm, message)

    #@killable_intent()
    @intent_handler("create_timer.intent")
    def handle_create_timer(self, message: Message):
        """
        Intent handler for creating a timer
        :param message: Message associated with request
        """
        alert = build_alert_from_intent(message)
        # stopwatch mode (without time specified - counts from now)
        # gets no expiration notification treatment
        if alert.stopwatch_mode:
            self.alert_manager._active_alerts[alert.ident] = alert
            self.speak_dialog('confirm_timer_started', {"remaining": ""})
            self._display_alert(alert)
            self._activate()
            return

        self.confirm_alert(alert, message)

    #@killable_intent()
    @intent_handler("create_reminder.intent")
    def handle_create_reminder(self, message: Message):
        """
        Intent handler for creating a reminder
        :param message: Message associated with request
        """
        alert = build_alert_from_intent(message)
        alert_type, spoken_type = get_alert_type_from_intent(message)

        # if alert.alert_name is None:
        #     return

        if alert.expiration is None:
            time_ = self.get_response(
                "reminder_ask_time", num_retries=0,
                validator=partial(validate_dt_or_delta, alert=alert,
                                  request=message.data["utterance"])
            )
            #if response and response != "no":
            if isinstance(time_, datetime):
                alert.move(time_)
            elif isinstance(time_, timedelta):
                alert.move(add_elapsed(alert.created, time_))
            # will be handled as todo entry
            else:
                alert.alert_type = AlertType.TODO
                alert.dav_type = DAVType.VTODO
                return self.handle_create_todo(message, alert)

        # check for overlapping reminder
        overlapping = \
            self.alert_manager.get_alerts_in_timeframe(alert.expiration,
                                                       alert.until,
                                                       alert_type)

        if overlapping:
            dialog_data = {"event": join_word_list([r.alert_name for r in overlapping],
                                                   connector="and", sep=",", lang=self.lang)}
            end = [a.until for a in overlapping if a.until]
            if end:
                dialog_data["begin"] = spoken_clock(min([a.expiration for a in overlapping]), self.lang)
                dialog_data["end"] = spoken_clock(max(end), self.lang)
                dialog = "alert_overlapping_duration_ask"
            else:
                dialog_data["begin"] = join_word_list([spoken_clock(a.expiration, self.lang) for a in overlapping],
                                                      connector="and", sep=",", lang=self.lang)
                dialog = "alert_overlapping_ask"

            if self.ask_yesno(dialog, dialog_data) in ("no", None):
                return

        if alert.alert_type == AlertType.EVENT:
            self.ask_for_prenotification(alert)
        if self.alert_manager.dav_active:
            self.specify_dav_attributes(alert, spoken_type)
        self.confirm_alert(alert, message)

    #@killable_intent()
    @intent_handler("create_event.intent")
    def handle_create_event(self, message: Message):
        """
        Intent handler for creating an event. Wraps handle_create_reminder
        :param message: Message associated with request
        """
        LOG.debug("Create Event calling Reminder")
        self.handle_create_reminder(message)

    @intent_handler("reschedule_alert.intent")
    def handle_reschedule_alert(self, message: Message):
        """
        Intent to reschedule an alarm, reminder, event or timer
        :param message: Message associated with request
        """
        alert_type, spoken_type = get_alert_type_from_intent(message)
        named, new_time, in_doubt = split_move_request(message, self._get_alerts_list(alert_type))
        if named is None:
            alert = self._resolve_requested_alert(message, alert_type)
        else:
            if len(named) > 1:
                named = self._ask_which_by_time(named)
            elif named and in_doubt and named[0].alert_type != AlertType.ALARM \
                    and self.ask_yesno(f"{self._spoken_option(named[0], named)}?") != "yes":
                return
            alert = named[0] if named else None
        message.data["utterance"] = new_time

        if alert is None:
            return self.speak_dialog("error_no_scheduled_kind",
                                     {"kind": spoken_type}, wait=True)

        all_day = bool(message.data.get("all_day"))
        if all_day:
            # the appropriate time is set by the object
            rescheduled_time = alert.expiration.date()
            dialog = "alert_rescheduled_all_day"
        else:
            rescheduled_time = parse_relative_time_from_message(
                message, anchor_time=alert.expiration)
            dialog = "alert_rescheduled"

        # pt "das 15 horas para as 16 horas" is no move by 16 hours, and the skill does not say
        # the new time
        if rescheduled_time is None or named and isinstance(
                rescheduled_time, (timedelta, relativedelta)):
            return self.speak_dialog("error_no_time", {"kind": spoken_type}, wait=True)

        once = True
        if alert.has_repeat and \
                self.ask_yesno("reschedule_recurring_ask",
                               {"type": spoken_type}) == "yes":
            once = False

        next_ring = None
        if not all_day:
            if isinstance(rescheduled_time, (timedelta, relativedelta)):
                rescheduled_time = alert.expiration + rescheduled_time
            elif not once:
                rescheduled_time = first_repeat(rescheduled_time, alert.repeat_days,
                                                message.data["utterance"], self.lang)
            # a copy tells when the moved alert rings, before the stored one changes
            moved = deepcopy(alert)
            if once:
                moved.remove_repeat()
            moved.is_all_day = False
            moved.move(rescheduled_time)
            next_ring = moved.expiration
            if next_ring is None:
                return self.speak_dialog("alert_expiration_past", wait=True)

        alert.is_all_day = all_day
        rescheduled = self.alert_manager.reschedule_alert(alert, rescheduled_time, once)
        self._display_alert(rescheduled)
        dialog_data = get_alert_dialog_data(rescheduled, self.lang)
        if rescheduled.has_repeat and next_ring and next_ring != rescheduled_time:
            # a repeating alert whose time is over waits for its next day, and a
            # time that a clock change skips is one hour later
            dialog = "confirm_alert_recurring"
            dialog_data["begin"] = spoken_day_and_clock(
                next_ring, self.lang, datetime.now(next_ring.tzinfo).date())
        elif dialog == "alert_rescheduled" and not dialog_data["name"]:
            # a default-named alert has its name blanked; say the kind alone
            dialog = "alert_rescheduled_unnamed"
        self.speak_dialog(dialog, dialog_data, wait=True)
        # ask if prenotification should be adjusted
        if rescheduled.prenotification:
            self.ask_for_prenotification(rescheduled,
                                         "alert_rescheduled_prenotification",
                                         dialog_data)

    @intent_handler("change_priority.intent")
    def handle_change_priority(self, message: Message):
        """
        padacioso/padatious entry point for the priority branch of
        `handle_change_properties`. change_priority.intent
        carries no "priority" Adapt flag, so it is forced here before
        delegating -- the voc_match fallback inside handle_change_properties
        would also catch it, but doing it explicitly keeps the split
        unambiguous regardless of phrasing.
        """
        message.data["priority"] = True
        return self.handle_change_properties(message)

    @intent_handler("change_repeat.intent")
    def handle_change_repeat(self, message: Message):
        """padacioso/padatious entry point for the repeat branch."""
        message.data["repeat"] = True
        return self.handle_change_properties(message)

    @intent_handler("change_until.intent")
    def handle_change_until(self, message: Message):
        """padacioso/padatious entry point for the until/duration branch."""
        message.data["until"] = True
        return self.handle_change_properties(message)

    def handle_change_properties(self, message: Message):
        """
        Reschedule an alarm, reminder, event or timer.

        Reached only via handle_change_priority/handle_change_repeat/
        handle_change_until (the padacioso/padatious file-intent entry
        points, split by branch since a single .intent template can't
        express a `one_of("until", "repeat", "priority")` constraint).
        :param message: Message associated with request
        """
        alert_type, spoken_type = get_alert_type_from_intent(message)
        alert: Alert = self._resolve_requested_alert(message, alert_type)

        if alert is None:
            return self.speak_dialog("error_no_scheduled_kind",
                                     {"kind": spoken_type}, wait=True)

        utterance = message.data.get("utterance", "")
        is_priority = message.data.get("priority") or \
            voc_match(utterance, "priority", lang=self.lang)
        is_until = message.data.get("until") or \
            voc_match(utterance, "until", lang=self.lang)
        is_repeat = message.data.get("repeat") or \
            voc_match(utterance, "repeat", lang=self.lang)

        if is_priority:
            old_priority = alert.priority
            priority = parse_alert_priority_from_message(message)
            if old_priority != priority:
                alert.priority = priority
                self.speak_dialog("property_changed_priority",
                                  {"num": priority})
            else:
                return self.speak_dialog("error_same_priority")
        elif is_until:
            end = parse_end_condition_from_message(message)
            if end:
                alert.until = end
                dialog_data = get_alert_dialog_data(alert, self.lang)
                self.speak_dialog("alert_rescheduled_end", dialog_data)
            else:
                return self.speak_dialog("error_no_time", {"kind": spoken_type})
        elif is_repeat:
            repeat = parse_repeat_from_message(message)
            if repeat:
                if self.alert_manager.reschedule_repeat(alert, repeat) is None:
                    return self.speak_dialog("alert_repeat_after_end")
                dialog_data = get_alert_dialog_data(alert, self.lang)
                self.speak_dialog("alert_rescheduled_repeat", dialog_data)
            else:
                self.speak_dialog("error_no_repeat", {"kind": spoken_type})
        else:
            return

        self._display_alert(alert)
        self.alert_manager.sync_dav_item(alert)

    def _alarms_ringing_at(self, when: datetime) -> List[Alert]:
        """
        Pending alarms that ring at ``when``, to the minute, at their next
        expiration or at a repeat of it
        :param when: timezone-aware datetime to look for
        """
        return [alarm for alarm in self._get_alerts_list(AlertType.ALARM)
                if alarm.rings_at(when)]

    @intent_handler("change_media_properties.intent")
    def handle_change_media_properties(self, message: Message):
        """
        Intent handler for changing the media/sound played by an alert
        :param message: Message associated with request
        """
        alert_type, spoken_type = get_alert_type_from_intent(message)
        ringing = None
        if alert_type == AlertType.ALARM:
            # a time in the media part ("make my alarm play jazz at 6") asks for
            # a new alarm, unless an existing alarm already rings at that time
            requested = parse_media_time_from_message(message)
            if requested:
                ringing = self._alarms_ringing_at(requested)
                if not ringing:
                    return self.handle_create_alarm(message)
        alert: Alert = self._resolve_requested_alert(
            message, alert_type, alerts=ringing, ask_if_unmatched=bool(ringing))

        if alert is None:
            return self.speak_dialog("error_no_scheduled_kind",
                                     {"kind": spoken_type}, wait=True)

        old_source = alert.media_source
        if isinstance(old_source, dict):
            old_source = old_source.get("title") or message.data.get("media")
        source = get_media_source_from_intent(message)
        if source == "file":
            audio = parse_audio_file_from_message(message)
            if not audio:
                return self.speak_dialog("error_no_script", {"kind": spoken_type})
            alert.audio_file = f"file:/{audio}"
            new_source = audio
        elif source is None:
            return self.speak_dialog("error_no_script", {"kind": spoken_type})
        else:
            if not self.bus.wait_for_response(Message("ovos.common_play.ping"),
                                              "ovos.common_play.pong"):
                return self.speak_dialog("ocp_missing")
            ocp_result = self._ocp_query(message)
            if ocp_result is None:
                return self.speak_dialog("ocp_breaking_up")
            alert.ocp_request = ocp_result
            new_source = message.data.get("mediakind") or ocp_result.get("title", "")
        self.alert_manager.write_cache_now()
        self.alert_manager.sync_dav_item(alert)

        if old_source:
            self.speak_dialog("media_type_changed",
                              {"old": old_source, "new": new_source})
        else:
            self.speak_dialog("media_type_set", {"new": new_source})

    # Query Alerts
    @intent_handler("list_alerts.intent")
    def handle_event_timeframe_check(self, message: Message):
        """
        Intent to check if there are events stored at a given datetime /
        within a given timeframe. If no datetime is passed list all of given type
        Examples:
            Are there any events pending between monday 10:00 am and 12:00 am
            Are there any events stored on tuesday
            Are there any events at 8 pm

        Two sibling intent files used to carry their own copies of these
        timeframe/plain-list phrasings and route here alongside this one --
        all three names already resolved to this one handler, so folding
        their template lines into this file changes only which file the
        phrasings live in, not any dispatch or dialog behaviour.
        :param message: Message associated with request
        """
        normalizer = UtteranceNormalizerPlugin.get_normalizer(lang=self.lang)
        utterance = normalizer.normalize(message.data.get("utterance", "")).lower()
        alert_type, spoken_type = get_alert_type_from_intent(message)
        begin, end = parse_timeframe_from_message(message)

        # week range
        if self.voc_match(utterance, "week", lang=self.lang):
            now = datetime.now(get_session_tz(message))
            # hack bc LF return None on "this week"
            begin, end = get_week_range(begin or now)
        elif not begin and not end:
            if self.voc_match(utterance, "next", lang=self.lang):
                return self.handle_next_alert(message)
            return self.handle_list_all_alerts(message)

        overlapping = self.alert_manager.get_alerts_in_timeframe(begin,
                                                                 end,
                                                                 alert_type)
        if overlapping:
            self._display_alerts(alert_type, overlapping)
            self.speak_dialog("list_alert_timeframe_intro",
                              {"num": len(overlapping),
                               "type": spoken_type})
            for alert in overlapping:
                data = get_alert_dialog_data(alert, self.lang, begin)
                if "end" in data and not alert.is_all_day:
                    self.speak_dialog("list_alert_w_duration", data)
                else:
                    self.speak_dialog("list_alert_wo_duration", data)
        else:
            self.speak_dialog("list_alert_timeframe_none")

    def handle_list_all_alerts(self, message: Message):
        """
        Handler to handle request for all alerts (kind optional)
        :param message: Message associated with request
        """
        alert_type, spoken_type = get_alert_type_from_intent(message)
        alerts_list = self._get_alerts_list(alert_type,
                                            disposition=AlertState.PENDING)
        if not alerts_list:
            self.speak_dialog("list_alert_none_upcoming",
                              {"kind": spoken_type}, wait=True)
            return

        self._display_alerts(alert_type, alerts_list)

        if alert_type == AlertType.ALL:
            kinds = {(a.alert_type.value, spoken_alert_type(a.alert_type))
                     for a in alerts_list if a.expiration is not None}
        else:
            kinds = {(alert_type.value, spoken_type)}

        # Restrict to max 10(?) alerts
        if len(alerts_list) > 10:
            alerts_list = alerts_list[:10]

        for id, kind in kinds:
            self.speak_dialog("list_alert_intro", {"kind": kind},
                              wait=True)
            for alert in alerts_list:
                if alert.alert_type.value != id:
                    continue

                data = get_alert_dialog_data(alert, self.lang)
                dialog = ""
                if data["name"]:
                    dialog = f"{data['name']} -"
                if "repeat" in data:
                    dialog = f"{dialog} {self.resources.render_dialog('repeating_every', data)}"
                if alert_type == AlertType.TIMER:
                    dialog = f"{dialog} {self.resources.render_dialog('in_time', data)}\n"
                else:
                    dialog = f"{dialog} {self.resources.render_dialog('at_time', data)}\n"

                self.speak(dialog, wait=True)
            # short break in between different alert types
            time.sleep(1)

    def handle_next_alert(self, message: Message):
        """
        Intent handler to handle request for the next alert (kind optional)
        :param message: Message associated with request
        """
        alert_type, spoken_type = get_alert_type_from_intent(message)
        alerts_list = self._get_alerts_list(alert_type,
                                            disposition=AlertState.PENDING)
        if not alerts_list:
            return self.speak_dialog("list_alert_none_upcoming",
                                     {"kind": spoken_type},
                                     wait=True)

        alert = alerts_list[0]  # sorted time ascending
        data = get_alert_dialog_data(alert, self.lang)

        self._display_alert(alert)

        if alert.alert_type == AlertType.TIMER:
            dialog = "next_alert_timer"
        else:
            dialog = "next_alert"

        self.speak_dialog(dialog, data, wait=True)

    @intent_handler("timer_status.intent")
    def handle_timer_status(self, message: Message):
        """
        Intent handler to handle request for timer status (name optional)
        :param message: Message associated with request
        """
        name = parse_alert_name_from_message(message)

        user_timers = self._get_alerts_list(AlertType.TIMER, name=name)
        if not user_timers:
            return self.speak_dialog("timer_status_none_active", wait=True)

        # show timers if not already up
        self._display_alerts(AlertType.TIMER, user_timers)

        for i, timer in enumerate(user_timers):
            dialog_data = get_alert_dialog_data(timer, self.lang)
            if not dialog_data["name"] and len(user_timers) > 1:
                dialog_data["name"] = spoken_number(i + 1, self.lang, "timer_status", ordinal=True)
            self.speak_dialog("timer_status", dialog_data, wait=True)

    # TODO - connect this to naptime skill - mycroft.awoken bus message
    @intent_handler("missed_alerts.intent")
    def handle_missed_alerts(self, _: Message):
        """
        Intent to handle any alerts that have been missed.
        :param message: Message associated with request
        """
        missed_alerts = self._get_alerts_list(AlertType.ALL,
                                              disposition=AlertState.MISSED)
        if missed_alerts:  # TODO: Unit test this DM
            self.speak_dialog("list_alert_missed_intro", wait=True)
            for alert in missed_alerts:
                data = get_alert_dialog_data(alert, self.lang, at=True)
                self.speak_dialog("list_alert_missed", data, wait=True)
                if alert.ident in self.alert_manager.active_alerts:
                    # its next occurrence rings now, and goes on
                    self.alert_manager.rm_alert(alert.ident, AlertState.MISSED)
                else:
                    self._dismiss_alert(alert.ident, speak=False)
        else:
            self.speak_dialog("list_alert_none_missed", wait=True)

    @intent_handler("cancel_alert.intent")
    def handle_cancel_alert(self, message: Message):
        """
        Intent handler to handle request to cancel alerts
        :param message: Message associated with request
        """
        alert_type, spoken_type = get_alert_type_from_intent(message)
        begin, end = parse_timeframe_from_message(message)
        if begin and end:
            alerts = self.alert_manager.get_alerts_in_timeframe(begin,
                                                                end,
                                                                alert_type)
        else:
            alerts = self._get_alerts_list(alert_type,
                                           disposition=AlertState.PENDING)
        # the time or the name behind "except" is of an alert that stays
        if alerts and has_exception(message, alerts):
            self.speak_dialog("error_nothing_to_cancel", wait=True)
            return
        # an alarm asked for by its clock time is never another alarm. The kind
        # is ALL for a word that alarm.voc does not have: da "alarmen"
        at_clock, half_is_open = alerts_at_requested_clock(message, alerts) \
            if alerts and alert_type in (AlertType.ALARM, AlertType.ALL) and not (begin and end) \
            else (None, False)
        if alerts and at_clock is None and not (begin and end) \
                and means_no_alert_at_clock(message, alerts):
            at_clock = []
        if at_clock is not None:
            alerts = at_clock
            if not alerts:
                self.speak_dialog("error_nothing_to_cancel", wait=True)
                return
        # Notify nothing to cancel
        if not alerts:
            if alert_type in (AlertType.ALL, AlertType.UNKNOWN):
                self.speak_dialog("error_nothing_to_cancel", wait=True)
            else:
                self.speak_dialog("error_no_scheduled_kind",
                                  {"kind": spoken_type}, wait=True)
            return

        # Cancel all alerts of some specified type
        if message.data.get("stored") or (begin and end):
            # TODO add saveguard for DAV conten?
            for alert in alerts:
                self._cancel_alert(alert.ident)
            return self.speak_dialog("confirm_cancel_timeframe" if begin else "confirm_cancel_all",
                                     {"kind": spoken_type, "num": len(alerts)},
                                     wait=True)
        elif half_is_open and not message.data.get("next"):
            if len(alerts) > 1:
                alerts = self._ask_which_by_time(alerts)
            for alert in alerts:
                self._cancel_alert(alert.ident)
                self.speak_dialog("confirm_cancel_alert",
                                  {"kind": spoken_type, "name": self._spoken_option(alert, alerts)},
                                  wait=True)
            if not alerts:
                self.speak_dialog("error_nothing_to_cancel", wait=True)
            return
        # Only one candidate alert
        elif len(alerts) == 1 or message.data.get("next"):
            alert = alerts[0]
        # Resolve the requested alert
        else:
            alert = self._resolve_requested_alert(message, alert_type) if at_clock is None \
                else self._resolve_requested_alert(message, alert_type, alerts=at_clock,
                                                   ask_if_unmatched=True)

            if alert is None:
                self.speak_dialog("error_nothing_to_cancel", wait=True)
                return

        # if default name, replace alert_type substring
        name = alert.alert_name.replace(spoken_type, "").strip()

        self._cancel_alert(alert.ident)
        self.speak_dialog('confirm_cancel_alert',
                          {'kind': spoken_type,
                           'name': name}, wait=True)

    # Todo Lists
    #@killable_intent()
    @intent_handler("create_list.intent")
    def handle_create_todo(self, message: Message, alert: Optional[Alert] = None):
        """
        Intent to create a todo list
        :param message: Message associated with request
        """
        # NOTE: `alert` is only ever passed by the internal redirect from
        # handle_create_reminder (an under-specified reminder that turned
        # out to be a todo). A direct create_list.intent match never passes
        # it. This distinguishes the two cases below; previously this was
        # inferred from `"list" in message.data`, an Adapt-only artifact
        # (the required "list" keyword tag) that padacioso's create_list.intent
        # does not set.
        direct_call = alert is None
        if alert:
            name = alert.alert_name
        else:
            name = parse_alert_name_from_message(message)

        todo_lists = self._get_alerts_list(AlertType.TODO, name=name)
        if todo_lists:
            self.speak_dialog(
                "list_todo_already_exist", {"name": name}, wait=True
            )
            return
        if not alert:
            alert = Alert.create(
                alert_name=name, alert_type=AlertType.TODO, dav_type=DAVType.VTODO, lang=self.lang
            )
        if self.alert_manager.dav_active:
            self.specify_dav_attributes(alert,
                                        spoken_alert_type(AlertType.TODO, self.lang))
        self.alert_manager.add_alert(alert)
        # NOTE: the alert might be a redirected reminder
        if direct_call:
            return self.handle_add_subitem_to_todo(message)

        self.speak_dialog("confirm_todo_set", wait=True)

    #@killable_intent()
    @intent_handler("add_list_subitems.intent")
    def handle_add_subitem_to_todo(self, message: Message):
        """
        Intent to add a/multiple subitems to an existing todo list (eg shopping)
        :param message: Message associated with request
        """
        name = parse_alert_name_from_message(message)

        todo = self._resolve_requested_alert(message, AlertType.TODO)
        if todo is None:
            return self.speak_dialog("list_todo_dont_exist", {"name": name})

        # I guess the best bet is to voice out/show the existing entries to avoid duplicates
        if len(todo.children) > 0:
            self.handle_todo_list_entries(alert=todo)

        # get_response in rapid sucession
        items = self._get_response_cascade(
            "list_todo_add_ask",
            data={"name": todo.alert_name, "lang": self.lang},
            message=message
        )
        for item in items:
            alert = Alert.create(
                alert_name=item,
                alert_type=AlertType.TODO,
                dav_calendar=todo.calendar,
                dav_service=todo.service,
                context=dict(related_to=todo.ident),
                lang=self.lang
            )
            self.alert_manager.add_alert(alert)
        self.speak_dialog(
            "list_todo_subitems_added",
            {"num": spoken_number(len(items), self.lang, "list_todo_subitems_added")},
        )

    @intent_handler("query_list_names.intent")
    def handle_query_todo_list_names(self, message: Message):
        """
        Intent to get a list of todos (todos WITH subitems)
        :param message: Message associated with request
        """
        # only lists
        todos = self.alert_manager.get_connected_alerts(type=AlertType.TODO)
        names = [todo.alert_name for todo in todos]
        LOG.debug(names)
        if todos:
            if self.gui.connected:
                self._display_list(todos)
            self.speak_dialog(
                "list_todo_lists",
                {"num": spoken_number(len(names), self.lang, "list_todo_lists"),
                 "lists": join_word_list(names, connector="and", sep=",", lang=self.lang)},
            )
        else:
            self.speak_dialog("list_todo_no_lists")

    def _is_todo_kind(self, message: Message) -> bool:
        """
        Tell the todo kind of a list intent from the list kind.

        The list intents fill `{list_name}` with the list the user named, and
        the todo list is one of those names. A `list_name` that todo.voc does
        not hold asks for a named list. A `list_name` that todo.voc holds asks
        for the todo list, unless a stored list has that name: a list the user
        called "notes" stays reachable. With no `list_name`, the todo
        vocabulary in the utterance decides.
        :param message: Message associated with request
        :returns: True if the request is about the todo list as a whole
        """
        list_name = message.data.get("list_name")
        if list_name:
            if not voc_match(list_name, "todo", lang=self.lang):
                return False
            return not any(alert.children for alert in
                           self._get_alerts_list(AlertType.TODO, name=list_name))
        return bool(voc_match(message.data.get("utterance", ""), "todo",
                              lang=self.lang))

    @intent_handler("query_list_entries.intent")
    def handle_query_list_entries(self, message: Message):
        """
        Intent to read out list contents, dispatching on the kind of list asked
        for: the todo list as a whole, or the entries of one named list
        :param message: Message associated with request
        """
        if self._is_todo_kind(message):
            return self._speak_todo_reminder_names()
        return self.handle_todo_list_entries(message)

    def _speak_todo_reminder_names(self):
        """
        Speak the list of todos (todos WITHOUT subitems)
        """
        # only todos without children (and parents)
        todos = self.alert_manager.get_unconnected_alerts(type=AlertType.TODO)
        if todos:
            if self.gui.connected:
                self._display_list(todos)
            self.speak_dialog(
                "list_todo_reminder",
                {"reminders": join_word_list([todo.alert_name for todo in todos],
                                             connector="and", sep=",", lang=self.lang)},
            )
        else:
            self.speak_dialog("list_todo_no_reminder")

    def handle_todo_list_entries(self, message: Optional[Message] = None, alert: Optional[Alert] = None):
        """
        Intent to get the items from a specific todo list
        :param message: Message associated with request
        """
        if message:
            name = parse_alert_name_from_message(message)
            alert = self._resolve_requested_alert(message, AlertType.TODO)
        if alert is None:
            return self.speak_dialog("list_todo_dont_exist", {"name": name})

        list_entries = self.alert_manager.get_children(alert.ident)
        if list_entries:
            self.speak_dialog(
                "list_todo_subitems",
                {"name": alert.alert_name,
                 "items": join_word_list([alert.alert_name for alert in list_entries],
                                         connector="and", sep=",", lang=self.lang)},
                wait=True,
            )
        else:
            self.speak_dialog("list_todo_no_subitems")

        if list_entries and self.gui.connected:
            self._display_list(list_entries, alert.alert_name)
            # delay if this handler is used in context
            time.sleep(2)

    #@killable_intent()
    @intent_handler("delete_list_entries.intent")
    def handle_delete_list_entries(self, message: Message):
        """
        Intent to delete list items, dispatching on the kind of list asked for:
        the todo list as a whole, or the entries of one named list
        :param message: Message associated with request
        """
        if self._is_todo_kind(message):
            return self._delete_todo_entries(message)
        return self._delete_list_entries(message)

    def _delete_list_entries(self, message: Message):
        """
        Delete one or more items from a named list
        :param message: Message associated with request
        """
        todo = self._resolve_requested_alert(message,
                                             AlertType.TODO,
                                             dialog="list_item_delete_selection_intro")

        if todo is None:
            # A matched intent must answer. This returned silently, so
            # "delete everything from my shopping list" matched and said
            # nothing at all when no list was stored. The sibling handler
            # `handle_add_list_subitems` already speaks this dialog on the
            # same condition.
            name = parse_alert_name_from_message(message)
            return self.speak_dialog("list_todo_dont_exist", {"name": name})

        if message.data.get("stored") or voc_match(message.data.get("utterance", ""),
                                                    "stored", lang=self.lang):
            to_delete = [todo.alert_name for todo in
                         self.alert_manager.get_children(todo.ident)]
        else:
            # show/voice entries     
            self.handle_todo_list_entries(alert=todo)

            to_delete = self._get_response_cascade("remove_list_items_ask",
                                                   {"lang": self.lang},
                                                   message=message)
        deleted = to_delete[:]
        for item in to_delete:
            entries = self._get_alerts_list(AlertType.TODO, name=item)
            # ensure no entries from another list
            entries = list(
                filter(lambda alert: alert.related_to == todo.ident, entries)
            )
            entry = self._pick_one_by_name(entries, "pick_multiple_entries")
            if entry:
                self.alert_manager.mark_todo_complete(entry)
            else:
                self.speak_dialog("list_todo_dont_exist", {"name": item})
                deleted.remove(item)
        self.speak_dialog("list_todo_num_deleted",
                          {"num": spoken_number(len(deleted), self.lang, "list_todo_num_deleted")})

    #@killable_intent()
    @intent_handler("delete_list.intent")
    def handle_delete_todo_list(self, message: Message):
        """
        Intent handler for deleting a named todo list and its entries
        :param message: Message associated with request
        """
        if self._is_todo_kind(message):
            return self._delete_todo_entries(message)
        name = parse_alert_name_from_message(message)
        todo = self._resolve_requested_alert(message,
                                             AlertType.TODO)

        if todo is None:
            return self.speak_dialog("list_todo_dont_exist", {"name": name})

        children = self.alert_manager.get_children(todo.ident)
        for child in children:
            self.alert_manager.mark_todo_complete(child)
        self.alert_manager.mark_todo_complete(todo)
        self.speak_dialog("list_deleted", {"name": todo.alert_name})

    def _delete_todo_entries(self, message: Message):
        """
        Delete one or more entries from the todo list
        :param message: Message associated with request
        """
        name = parse_alert_name_from_message(message)
        todos = self.alert_manager.get_unconnected_alerts(type=AlertType.TODO)

        if not todos:
            return self.speak_dialog("list_todo_no_reminder")

        if message.data.get("stored") or voc_match(message.data.get("utterance", ""),
                                                    "stored", lang=self.lang):
            to_delete = [todo.alert_name for todo in todos]
        elif name:
            to_delete = [name]
        else:
            self._display_alerts(AlertType.TODO, todos)
            self.speak_dialog(
                "list_todo_subitems",
                {"items": join_word_list([todo.alert_name for todo in todos],
                                         connector="and", sep=",", lang=self.lang)},
                wait=True,
            )
            time.sleep(2)
            to_delete = self._get_response_cascade("remove_list_items_ask",
                                                   {"lang": self.lang},
                                                   message=message)

        deleted = to_delete[:]
        for item in to_delete:
            todo = fuzzy_match_alerts(todos, item, 90)
            if todo:
                self.alert_manager.mark_todo_complete(todo)
            else:
                self.speak_dialog("list_todo_dont_exist", {"name": item})
                deleted.remove(item)
        self.speak_dialog("list_todo_num_deleted",
                          {"num": spoken_number(len(deleted), self.lang, "list_todo_num_deleted")})

    # Query DAV
    @intent_handler("calendar_list.intent")
    def handle_speak_calendar_list(self, message: Message):
        """
        Intent to get a list of DAV calendars accessable
        :param message: Message associated with request
        """
        if not self.alert_manager.dav_active:
            self.speak_dialog("dav_inactive")
            return

        calendars = self.alert_manager.get_calendar_names()
        for service, calendars in calendars.items():
            self.speak_dialog(
                "dav_calendar_list",
                data={"service": service, "calendars": join_word_list(calendars,
                                                                      connector="and", sep=",", lang=self.lang)},
            )

    @intent_handler("dav_sync.intent")
    def handle_dav_sync(self, message: Message):
        """
        Handler to synchronize with DAV services on demand
        """
        if not self.alert_manager.dav_active:
            self.speak_dialog("dav_inactive")
            return

        self.alert_manager.sync_dav()

    def confirm_alert(self, alert: Alert, message: Message,
                      anchor_time: Optional[datetime] = None):
        """
        Confirm alert details; get time and name for alerts if not
        specified and schedule.
        :param alert: Alert object built from user request
        :param message: Message associated with request
        :param anchor_time:
        """
        # NOTE: untimed reminder (todo) are added directly without this confirmation
        if alert.expiration is None:
            return self.speak_dialog("alert_expiration_past")

        # Get spoken time parameters
        duration = spoken_duration(alert.expiration,
                                   anchor_time or alert.created,
                                   self.lang)
        spoken_alert_time = spoken_clock(alert.expiration, self.lang)

        # Schedule alert expirations
        self.alert_manager.add_alert(alert)

        # update widget and display alert
        self._update_homescreen(alert)
        self._display_alert(alert)

        if alert.alert_type == AlertType.TIMER:
            self.speak_dialog('confirm_timer_started',
                              {'remaining': duration}, wait=True)
            return

        # Notify one-time Alert
        if not alert.repeat_days and not alert.repeat_frequency:
            if alert.audio_file:
                self.speak_dialog("confirm_alert_playback",
                                  {'name': alert.alert_name,
                                   'begin': spoken_alert_time,
                                   'remaining': duration},
                                  wait=True)
            else:
                spoken_kind = spoken_alert_type(alert.alert_type, self.lang)
                self.speak_dialog('confirm_alert_set',
                                  {'kind': spoken_kind,
                                   'begin': spoken_alert_time,
                                   'remaining': duration}, wait=True)
            return

        # Get spoken repeat interval
        if alert.repeat_frequency:
            repeat_interval = spoken_duration(alert.repeat_frequency, lang=self.lang)
        elif len(alert.repeat_days) == 7:
            repeat_interval = translate("day", lang=self.lang)
        elif alert.repeat_days == WEEKDAYS:
            repeat_interval = translate("weekday", lang=self.lang)
        else:
            repeat_interval = join_word_list([spoken_weekday(day, self.lang)
                                              for day in alert.repeat_days],
                                             connector="and", sep=",", lang=self.lang)

        # Notify repeating alert
        if alert.audio_file:
            self.speak_dialog('confirm_alert_recurring_playback',
                              {'name': alert.alert_name,
                               'begin': spoken_alert_time,
                               'repeat': repeat_interval},
                              wait=True)
        else:
            spoken_kind = spoken_alert_type(alert.alert_type, self.lang)
            self.speak_dialog('confirm_alert_recurring',
                              {'kind': spoken_kind,
                               'begin': spoken_alert_time,
                               'repeat': repeat_interval},
                              wait=True)

    def ask_for_prenotification(self, alert: Alert,
                                dialog: str = "alert_prenotification_ask",
                                data: Optional[dict] = None) -> None:
        """
        Asks if a prenotification (short pre notice) should be added
        :param alert: Alert object built from user request
        """
        data = data or dict()
        response = self.get_response(
            dialog,
            data,
            validator=validate_dt_or_delta,
            on_fail="error_no_duration",
            num_retries=1,
        )
        if isinstance(response, (timedelta, datetime, relativedelta)):
            # assumption: The notification will be setup no more than 24 hours before the expiration
            _ref_time = response
            if isinstance(response, datetime):
                _ref_time = datetime.combine(alert.expiration.date(),
                                             response.time())
                if _ref_time > alert.expiration:
                    _ref_time -= timedelta(days=1)
            alert.prenotification = _ref_time

    def specify_dav_attributes(self, alert: Alert, spoken_type: str) -> None:
        """
        Asks whether or not and (if necessary) to which of the available DAV
        services and calendars the alert should be synced to
        :param alert: Alert object built from user request
        """
        if self.settings.get("sync_ask") and \
                self.ask_yesno("dav_sync_ask", {"type": spoken_type}) == "no":
            alert.skip_sync = True
            return

        services = self.alert_manager.dav_services
        if len(services) == 1:
            alert.service = services[0]
            followup_dialog = "selection_dav_calendar"
        else:
            alert.service = self.ask_selection(services, "selection_dav_service")
            followup_dialog = ""

        calendar_dict = self.alert_manager.get_calendar_names()
        calendars = calendar_dict[alert.service]
        alert.calendar = (
            calendars[0]
            if len(calendars) == 1
            else self.ask_selection(calendars, followup_dialog)
        )

    def can_converse(self, message: Message) -> bool:
        """
        Determines if the skill can handle the given utterances in the specified language in the converse method.

        Override this method to implement custom logic for assessing whether the skill is capable of answering a query.

        Returns:
            True if the skill can handle the query during converse; otherwise, False.
        """
        if self.can_stop(message):  # same logic
            sess = SessionManager.get(message)
            for utterance in message.data.get("utterances", []):
                if (voc_match(utterance, "dismiss", lang=sess.lang, exact=True) or
                        voc_match(utterance, "snooze", lang=sess.lang)):
                    return True
        return False

    def converse(self, message: Message):
        """
        If there is an active alert, see if the user is trying to dismiss it
        """
        user_alerts = self.alert_manager.get_alerts()
        active: List[Alert] = user_alerts["active"]
        if active:
            LOG.debug(f"User has active alerts: {[a.alert_name for a in active]}")
            for utterance in message.data.get("utterances"):
                # dismiss
                if voc_match(utterance, "dismiss", self.lang, exact=True):
                    for alert in active:
                        self._dismiss_alert(alert.ident, speak=True)
                    break
                # snooze
                else:
                    message.data["utterance"] = utterance
                    token = tokenize_utterance(message)
                    snooze_duration = \
                        parse_timedelta_from_message(message, token,
                                                     timezone=active[0].timezone)
                    duration = snooze_duration or self.snooze_duration
                    _utterance = " ".join(token)
                    LOG.debug(f"cleared utterance: ({_utterance})")
                    if voc_match(_utterance, "snooze", self.lang, exact=True):
                        for alert in active:
                            self._snooze_alert(alert, snooze_duration)
                        self.speak_dialog("confirm_snooze_alert",
                                          {"duration": spoken.spoken_duration(self.lang, round(duration.total_seconds()))})
                        break
            else:
                # failed to understand what alert we should snooze/dismiss, prompt user to ask again
                self.speak_dialog("please_repeat", expect_response=True)

    def _get_response_cascade(self, dialog: str = "",
                              data: Optional[dict] = None,
                              message: Optional[Message] = None):

        data = data or dict()
        response = False
        items = []
        self.speak_dialog(dialog, data, wait=True)
        while response is not None:
            response = self.get_response(num_retries=0, message=message)
            if response:
                items.append(response)

        return items

    # Search methods
    def _resolve_requested_alert(
            self, message: Message,
            alert_type: AlertType,
            tokens=None,
            disposition: AlertState = AlertState.PENDING,
            dialog: str = "pick_multiple_entries",
            alerts: Optional[List[Alert]] = None,
            ask_if_unmatched: bool = False
    ) -> Optional[Alert]:
        """
        Resolve a valid requested alert from a user intent
        :param message: Message associated with the request
        :param alert_type: AlertType to consider
        :param alerts: List of Alert objects to resolve from, default all pending
        :param ask_if_unmatched: ask the user to pick from ``alerts`` when none matches
        :returns: best matched Alert from alerts or None
        """
        tokens = tokens or tokenize_utterance(message)
        requested_time, requested_name = parse_alert_name_and_time_from_message(message, tokens)

        if alerts is None:
            alerts = self._get_alerts_list(alert_type,
                                           disposition=disposition)
        if not alerts:
            return None

        # List handling (except lists in the process of creation)
        utterance = message.data.get("utterance", "")
        has_list = message.data.get("list") or voc_match(utterance, "list", lang=self.lang)
        has_create = message.data.get("create") or voc_match(utterance, "create", lang=self.lang)
        if alert_type == AlertType.TODO and has_list and not has_create:
            alerts = list(filter(lambda alert: alert.children, alerts))

        # A padacioso match carries no ``next`` flag, so read "next" from
        # the words left once the time is parsed out: "the next event two
        # hours earlier" keeps it, "the baseball event to next monday" does
        # not, as "next monday" is the time.
        # An alert whose own name holds the word, such as "next steps", is
        # named by the request rather than asked for as the next one.
        if not message.data.get("next") and requested_name:
            spoken = requested_name.lower()
            named = [alert for alert in alerts
                     if alert.alert_name and voc_match(alert.alert_name, "next",
                                                       lang=self.lang)
                     and re.search(r"(?<!\w)" + re.escape(
                         alert.alert_name.lower()) + r"(?!\w)", spoken)]
            if named:
                return self._pick_one_by_name(named, dialog)
        asks_next = message.data.get("next") or (
            requested_name and voc_match(requested_name, "next", lang=self.lang))
        if asks_next or len(alerts) == 1:
            return alerts[0]
        elif not any((requested_name, requested_time)):
            return self._pick_one_by_name(alerts, dialog)

        # Iterate over all alerts to find a matching alert
        candidates = list()
        for alert in alerts:
            match_acc = None
            expiration = alert.expiration
            if requested_time and expiration == requested_time:
                match_acc = MatchLevel.DT_EXACT
            elif requested_time and expiration \
                    and expiration.time() == requested_time.time():
                match_acc = MatchLevel.TIME_EXACT
            if requested_name and alert.alert_name == requested_name:
                match_acc = (
                    MatchLevel.NAME_EXACT if match_acc is None else MatchLevel.ALL_EXACT
                )
            if match_acc is not None:
                candidates.append((match_acc, alert))
                continue
            # fuzzy_match aggregates ratio, partial_ratio and token_sort_ratio
            match_acc = fuzzy_match(alert.alert_name, requested_name)
            if match_acc >= 90:
                candidates.append((match_acc, alert,))
        if not candidates:
            return self._pick_one_by_name(alerts, dialog) \
                if ask_if_unmatched else None

        candidates.sort(key=lambda match: match[0], reverse=True)
        return self._pick_one_by_name([alert for _, alert in candidates],
                                      dialog)

    def _pick_one_by_name(self, alerts: List[Alert], dialog: str = ""):
        """
        Narrow down a search list by asking the user which alert to pick (by alert_name)
        :param alerts: List of alerts to choose from
        :param dialog: which dialog to speak
        """
        if not alerts:
            return None
        elif len(alerts) > 1:
            spoken_list = [alert.alert_name for alert in alerts]
            self.speak_dialog(dialog, wait=True)
            choice = self.ask_selection(spoken_list, numeric=True)
            # retry with numbers
            if choice not in spoken_list:
                num = self.get_response(
                    "selection_not_understood",
                    validator=validate_number,
                    data={"max": len(spoken_list)}
                )
                if num:
                    choice = spoken_list[num - 1]
                else:
                    return None
            return alerts[spoken_list.index(choice)]
        return alerts[0]

    def voc_match(self, utt: str, voc_filename: str, *args, **kwargs) -> bool:
        """get_response drops each answer with a word of cancel.voc, but "cancel
        the evening one" names an alert."""
        if voc_filename == "cancel" and _CANCEL_IS_AN_ANSWER.get():
            return False
        return super().voc_match(utt, voc_filename, *args, **kwargs)

    def _ask_which_by_time(self, alerts: List[Alert]) -> List[Alert]:
        """
        Ask the user which alerts to pick, by the time of each
        :param alerts: List of alerts to choose from
        :returns: the alerts that the answer names, none when it is not clear
        """
        alerts = sorted(alerts, key=lambda alert: alert.expiration.timestamp())
        for number, alert in enumerate(alerts, 1):
            self.speak(f"{spoken_number(number, self.lang)}, {self._spoken_option(alert, alerts)}",
                       wait=True)
        token = _CANCEL_IS_AN_ANSWER.set(True)
        try:
            answer = self.get_response("alert_list_choose_between", {"length": len(alerts)})
        finally:
            _CANCEL_IS_AN_ANSWER.reset(token)
        return alerts_in_answer(answer, alerts, self.lang) if answer else []

    def _spoken_option(self, alert: Alert, alerts: List[Alert]) -> str:
        """The name that the user chose for an alert, its clock time with the
        half of the day, and its day when another alert has the same clock time"""
        clocks = [other.expiration.time() for other in alerts]
        parts = [alert.alert_name] if has_chosen_name(alert, self.lang) else []
        if clocks.count(alert.expiration.time()) > 1:
            parts.append(spoken_day(alert.expiration, self.lang))
        parts.append(spoken_clock(alert.expiration, self.lang, part_of_day=True))
        return ", ".join(parts)

    # Static parser methods
    def _event_get_alerts(self, message):
        """
        Handles a request to get scheduled events for a specified
        user and disposition.
        :param message: Message specifying 'user' (optional)
         and 'disposition' (pending/missed)
        """
        user = message.data.get("user")
        alert_type = message.data.get("alert_type", "all").upper()
        if alert_type not in AlertType.__members__:
            LOG.error(f"Invalid alert type requested: {alert_type}")
            self.bus.emit(message.response({"error": "Invalid alert type"}))
            return
        else:
            alert_type = AlertType[alert_type]
        disposition = message.data.get("disposition", "pending").upper()
        if disposition not in AlertState.__members__:
            LOG.error(f"Invalid disposition requested: {disposition}")
            self.bus.emit(message.response({"error": "Invalid disposition"}))
            return
        else:
            disposition = AlertState[disposition]

        matched = self._get_alerts_list(alert_type,
                                        user,
                                        disposition)

        data = {alert.ident: alert.serialize for alert in matched}
        self.bus.emit(message.response(data))

    def _event_create_alert(self, message):
        """
        Create an alert for another skill: ``ovos.alerts.create``, answered on
        ``ovos.alerts.create.response`` with ``{ok, ident, alert}`` or
        ``{ok: false, error}``. Nothing is spoken - the asking skill speaks.

        Data: ``alert_type`` (alarm, timer, reminder, event, todo), ``name``,
        ``expiration`` (ISO 8601; without an offset, the session's time zone),
        ``duration`` (seconds, for a timer instead of ``expiration``),
        ``until`` (ISO: an event's end, or the last repeat), ``repeat_days``
        (weekdays, 0 = Monday), ``repeat_frequency`` (seconds),
        ``prenotification`` (seconds before), ``lang``. A todo without a time
        is a list; with ``list`` (the list's ident or name) it is an item on
        that list.
        """
        data = message.data or {}
        try:
            alert = self._alert_from_data(data, message)
        except (KeyError, ValueError, TypeError) as e:
            self.bus.emit(message.response({"ok": False, "error": str(e)}))
            return
        ident = self.alert_manager.add_alert(alert)
        if alert.expiration:
            self._update_homescreen(alert)
        self.bus.emit(message.response({"ok": True, "ident": ident,
                                        "alert": alert.serialize}))

    def _alert_from_data(self, data: dict, message) -> Alert:
        from ovos_skill_alerts.util import Weekdays
        from ovos_skill_alerts.util.parse_utils import get_default_alert_name
        kind = str(data.get("alert_type", "")).upper()
        if kind not in ("ALARM", "TIMER", "REMINDER", "EVENT", "TODO"):
            raise ValueError("alert_type: alarm, timer, reminder, event or todo")
        alert_type = AlertType[kind]
        lang = data.get("lang") or self.lang
        tz = get_session_tz(message)
        name = str(data.get("name") or "").strip()

        def when(key):
            if not data.get(key):
                return None
            t = datetime.fromisoformat(str(data[key]))
            return t if t.tzinfo else t.replace(tzinfo=tz)

        if alert_type == AlertType.TODO:
            if not name:
                raise ValueError("a todo needs a name")
            listed = data.get("list")
            if not listed:
                if any(not a.related_to and a.alert_name.lower() == name.lower()
                       for a in self._get_alerts_list(AlertType.TODO)):
                    raise ValueError(f"a list called {name!r} exists")
                return Alert.create(alert_name=name, alert_type=AlertType.TODO,
                                    dav_type=DAVType.VTODO, lang=lang)
            # a list is a todo that is no list's item (an empty one has no children yet)
            lists = [a for a in self._get_alerts_list(AlertType.TODO)
                     if not a.related_to
                     and (a.ident == listed or a.alert_name.lower() == str(listed).lower())]
            if not lists:
                raise ValueError(f"no list {listed!r}")
            parent = lists[0]
            return Alert.create(alert_name=name, alert_type=AlertType.TODO,
                                dav_calendar=parent.calendar, dav_service=parent.service,
                                context=dict(related_to=parent.ident), lang=lang)

        expiration = when("expiration")
        # the name of a timer is its length from "created", and an expiration has whole seconds
        now = datetime.now(tz).replace(microsecond=0)
        if alert_type == AlertType.TIMER and data.get("duration") is not None:
            duration = timedelta(seconds=float(data["duration"]))
            if duration <= timedelta(0):
                raise ValueError("expiration is in the past")
            expiration = add_elapsed(now, duration)
        if expiration is None:
            raise ValueError("expiration (or duration, for a timer) is needed")
        repeat_days = {Weekdays(int(d)) for d in data.get("repeat_days") or []} or None
        pre = data.get("prenotification")
        alert = Alert.create(
            expiration=expiration,
            alert_name=name or get_default_alert_name(expiration, alert_type, tz, now, lang),
            alert_type=alert_type,
            dav_type=DAVType.VTODO if alert_type == AlertType.REMINDER else DAVType.VEVENT,
            repeat_days=repeat_days,
            repeat_frequency=int(data["repeat_frequency"]) if data.get("repeat_frequency") else None,
            until=when("until"),
            prenotification=-abs(int(pre)) if pre else None,
            context={"created": now.timestamp()},
            message_context=message.context, lang=lang, timezone=tz)
        if alert.expiration is None:
            raise ValueError("expiration is in the past")
        return alert

    def _event_cancel_alert(self, message):
        """
        Cancel an alert for another skill: ``ovos.alerts.cancel`` with
        ``{ident}``, answered on ``ovos.alerts.cancel.response`` ``{ok}``. An
        item on a list is marked done (on a CalDAV server too); anything else
        is removed, as when cancelled by voice. Nothing is spoken.
        """
        ident = (message.data or {}).get("ident")
        if not isinstance(ident, str):
            self.bus.emit(message.response({"ok": False, "error": "ident must be a string"}))
            return
        if self.alert_manager.get_alert_status(ident) == AlertState.REMOVED:
            self.bus.emit(message.response({"ok": False, "error": "not found"}))
            return
        alert = self.alert_manager.get_alert(ident)
        if alert.alert_type == AlertType.TODO and alert.related_to:
            self.alert_manager.mark_todo_complete(alert)
        else:
            for child in self.alert_manager.get_children(ident):
                self.alert_manager.mark_todo_complete(child)
            self._cancel_alert(ident)
        self.bus.emit(message.response({"ok": True, "ident": ident}))

    def _get_alerts_list(self,
                         alert_type: AlertType,
                         user: str = None,
                         disposition: AlertState = AlertState.PENDING,
                         name: str = "") -> List[Alert]:
        """
        Get all alerts matching the requested criteria and a spoken type
        :param user: user requesting alerts or None to get all alerts
        :param alert_type: AlertType to return (AlertType.ALL for all)
        :param disposition: AlertState to filter by
        :returns: list of matched alerts, str speakable alert type
        """
        user = user or LOCAL_USER
        alerts_list = self.alert_manager.get_alerts(user, alert_type)

        # Determine alerts list based on disposition
        if disposition == AlertState.PENDING:
            matched_alerts = alerts_list["pending"]
        elif disposition == AlertState.ACTIVE:
            matched_alerts = alerts_list["active"]
        elif disposition == AlertState.MISSED:
            matched_alerts = alerts_list["missed"]
        else:
            LOG.error(f"Invalid alert disposition requested: {disposition}")
            matched_alerts = alerts_list["pending"]

        # Optionally filter by name
        if name:
            matched_alerts = list(
                filter(
                    lambda alert: fuzzy_match(alert.alert_name, name, 90),
                    matched_alerts
                )
            )
        return matched_alerts

    # GUI methods
    def _display_alert(self, alert: Alert):
        return self._display_alerts(alert.alert_type, [alert])

    def _display_alerts(self, alert_type: AlertType, alerts: Optional[List[Alert]] = None):
        if alerts is None:
            alerts = self.alert_manager.get_pending_alerts(alert_type=alert_type)

        if alert_type == AlertType.ALARM:
            self._display_alarms(alerts)
        elif alert_type == AlertType.TIMER:
            self._display_timers(alerts)
        elif alert_type != AlertType.ALL:
            self._display_list(alerts, header=spoken_alert_type(alert_type))

    def _display_alarms(self, alarms: List[Alert]):
        """
        Create a GUI view with the passed list of alarms shown immediately
        :param alarms: List of alarm type Alerts to display
        """
        alarms_view = list()
        for alarm in alarms:
            alarms_view.append(build_gui_data(alarm))

        self.gui['activeAlarmCount'] = len(alarms_view)
        self.gui['activeAlarms'] = alarms_view

        if any([alarm.is_expired for alarm in alarms]):
            override = True
        else:
            # Show created alarm UI for some set duration
            override = 30
        self.gui.show_page("AlarmsOverviewCard", override_idle=override)

    def _display_timers(self, timers: List[Alert]):
        """
        Create a GUI view with the passed list of timers shown immediately
        :param timers: List of timer type Alerts to display
        """
        for timer in timers:
            if not any((timer.ident == active.ident for active in
                        self.alert_manager.active_gui_timers)):
                self.alert_manager.add_timer_to_gui(timer)

        # already an active gui page
        if self.gui.page == "Timer":
            return

        self.gui.show_page("Timer", override_idle=True)
        create_daemon(self._start_timer_gui_thread)

    def _display_list(self, alerts: List[Alert], header: str = "Todo"):
        """
        Create a GUI view with the passed list of alerts shown immediately

        :param timers: List of todo type Alerts to display
        :param header: Header to display above the list
        """
        # Based on type main and secondary are populated as see fit
        # The list entry view is split into two sections if `secondary` is not ""
        # otherwise only main is shown as list entry
        # -----------------------------------------------
        # |             Main (focussed)                 |
        # -----------------------------------------------
        # |                Secondary                    |
        # -----------------------------------------------
        # 
        # -----------------------------------------------
        # |                                             |
        # |                 Main                        |
        # |                                             |
        # -----------------------------------------------

        self.gui["items"] = [
            {
                "main": alert.alert_name,
                "secondary": ""
                if alert.expiration is None
                else datetime_display(alert.expiration, alert.until, alert.lang),
            }
            for alert in alerts
        ]
        self.gui["header"] = header
        self.gui.show_page("ListView")

    def _update_homescreen(self, alert: Alert = None, dismiss_notification=False):
        """
        Update homescreen widgets with the current alarms and timers counts.

        :param alert: the alert to update the homescreen widgets for (default: only refresh widgets)
        :param dismiss_notification: whether or not to dismiss the notification
                                     of the passed alert (default: add notification)
        """
        self._update_homescreen_widgets(alert)
        if dismiss_notification:
            self._delete_homescreen_notification(alert)

    def _update_homescreen_widgets(self, alert: Alert = None):
        # timer widget
        if alert is None or alert.alert_type == AlertType.TIMER:
            widget_data = {"count": len(self.alert_manager.active_gui_timers),
                           "action": "ovos.gui.show.pending.timers"}
            self.bus.emit(Message("ovos.widgets.update",
                                  {"type": "timer", "data": widget_data}))
        # alarm widget
        if alert is None or alert.alert_type == AlertType.ALARM:
            alarms = \
                self.alert_manager.get_alerts(alert_type=AlertType.ALARM)
            pending = alarms['pending']
            widget_data = {"count": len(pending),
                           "action": "ovos.gui.show.pending.alarms"}
            self.bus.emit(Message("ovos.widgets.update",
                                  {"type": "alarm", "data": widget_data}))
        # missed alert widget
        if alert is None:
            missed = self.alert_manager.get_alerts()['missed']
            for alert in missed:
                self._create_homescreen_notification(alert)

    def _create_homescreen_notification(self, alert: Alert, duration: int = 0):
        spoken_type = spoken_alert_type(alert.alert_type).title()
        noticetype = 'transient'
        if duration and alert.priority > AlertPriority.AVERAGE:
            noticetype = 'sticky'
        LOG.debug(f'add notification: {spoken_type}: {alert.alert_name}')
        self.gui.show_notification(content=f'{spoken_type}: {alert.alert_name}',
                                   duration=duration,
                                   action='ovos.alerts.dismiss_notification',
                                   noticetype=noticetype,
                                   callback_data={'alert': alert.data})

    def _delete_homescreen_notification(self, alert: Alert):
        if alert is None:
            return LOG.error("tried to delete alert notification of 'None' alert")
        spoken_type = spoken_alert_type(alert.alert_type).title()
        # sender/text are minimum requirements to be deleteable
        notification_data = {
            "sender": self.skill_id,
            "text": f"{spoken_type}: {alert.alert_name}"
        }
        LOG.debug(f'delete notification: {notification_data}')
        self.bus.emit(Message("ovos.notification.api.storage.clear.item",
                              {"notification": notification_data}))

    def _on_display_gui(self, message: Message):
        """
        Handle Messages requesting display of GUI
        :param message: Message associated with GUI display request
        """
        if message.msg_type == "ovos.gui.show.active.timers":
            self._display_alerts(AlertType.TIMER)
        elif message.msg_type == "ovos.gui.show.active.alarms":
            self._display_alerts(AlertType.ALARM)
        else:
            raise ValueError(f"Invalid GUI display request: {message.msg_type}")

    def _start_timer_gui_thread(self):
        """
        Start updating the Timer UI while there are still active timers and
        refresh them every second.
        """
        if not self._gui_timer_lock.acquire(True, 1):
            return
        while self.alert_manager.active_gui_timers:
            timers_to_display = self.alert_manager.active_gui_timers[:10]
            if timers_to_display:
                display_data = [build_gui_data(timer)
                                for timer in timers_to_display]
                self.gui['activeTimers'] = {'timers': display_data}
            time.sleep(1)
        self._gui_timer_lock.release()
        self.gui.release()

    def _gui_cancel_timer(self, message: Message):
        """
        Handle a GUI timer dismissal
        """
        alert_id = message.data['timer']['alertId']
        self._dismiss_alert(alert_id, speak=True)
        LOG.debug(f"Timers still active on GUI: {self.alert_manager.active_gui_timers}")

    def _event_cancel_alarm(self, message: Message):
        """
        Handle a alarm dismissal per event
        """
        alert_ids = message.data.get('alarmIndex')
        if alert_ids is None:
            self.alert_manager.get_active_alerts(alert_type=AlertType.ALARM)
        elif isinstance(alert_ids, str):
            alert_ids = [alert_ids]
        for alert_id in alert_ids:
            self._dismiss_alert(alert_id, speak=True)

    def _release_gui_alarm(self, alert_id: str):
        alarm = self.alert_manager.get_alert(alert_id)
        if self.gui.get('activeAlarms'):
            # Multi Alarm view
            for active in self.gui.get('activeAlarms'):
                if active.get('alarmIndex') == alert_id:
                    self.gui['activeAlarms'].remove(active)
                    break
            self.gui['activeAlarmCount'] = len(self.gui['activeAlarms'])
            # dont release gui on multi alert or timers up
            if self.gui['activeAlarmCount'] != 0 or \
                    self.alert_manager.active_gui_timers:
                return

        if len(self.gui._pages) > 1:
            self.gui.remove_page("AlarmsOverviewCard")
        else:
            self.gui.release()
            # minimize OCP
            if alarm.ocp_request:
                self.bus.emit(Message("system.display.homescreen", {}))

    def _event_snooze_alarm(self, message):
        """
        Handle a alarm snooze per event
        """
        alert_ids = message.data.get('alarmIndex')
        if alert_ids is None:
            self.alert_manager.get_active_alerts(alert_type=AlertType.ALARM)
        elif isinstance(alert_ids, str):
            alert_ids = [alert_ids]
        for alert_id in alert_ids:
            alert = self.alert_manager.get_alert(alert_id)
            LOG.info(f"GUI Snooze alert: {alert_id}")
            self._snooze_alert(alert)
            self.speak_dialog("confirm_snooze_alert",
                              {"name": alert.alert_name,
                               "duration": spoken.spoken_duration(
                                   self.lang, round(self.snooze_duration.total_seconds()))},
                              wait=True)

    def _gui_dismiss_notification(self, message):
        """
        Handles GUI notification dismissal for an alert.
        
        If the alert is active, removes it and confirms dismissal via dialog. If the alert is missed, removes it without confirmation. Always deletes the corresponding homescreen notification.
        """
        if not message.data.get('alert'):
            LOG.error("Outdated Notification, unable to dismiss")
            return
        alert = Alert.from_dict(message.data['alert'])
        alert_id = alert.ident
        if alert_id in self.alert_manager.active_alerts:
            self.alert_manager.rm_alert(alert_id, AlertState.ACTIVE)
            self.speak_dialog("confirm_dismiss_alert",
                              {"kind": spoken_alert_type(alert.alert_type)})
        elif alert_id in self.alert_manager.missed_alerts:
            #self.alert_manager.dismiss_missed_alert(alert_id)
            self.alert_manager.rm_alert(alert_id, AlertState.MISSED)
        # the notification has to be explicitly removed to not force the user to
        # additionally push the trashbin button
        # TODO: remove with https://github.com/OpenVoiceOS/ovos-skill-homescreen/pull/92
        self._delete_homescreen_notification(alert)

    def _display_expiration(self, alert: Alert):
        """
        Displays the expiration notification for a given alert in the GUI.
        
        If the alert is a reminder or event, creates a homescreen notification with a timeout; otherwise, displays the alert without a notification timeout.
        """
        should_display = alert.alert_type in (AlertType.REMINDER, AlertType.EVENT)
        # This is solely due to reminder/event not having a proper ui element
        # changes in the future 
        notify_duration = self.alert_timeout_seconds if should_display else 0
        self._create_homescreen_notification(alert, notify_duration)
        self._display_alert(alert)

    # Handlers for expiring alerts
    def _alert_prenotification(self, alert: Alert):
        """
        Callback for AlertManager on Alert prenotification
        :param alert: expired Alert object
        """
        # As with alert expiration, loop the text and send notification
        # to homescreen if not conversed

        timeout = time.time() + self.alert_timeout_seconds
        alert_id = alert.ident
        while self.alert_manager.get_alert_status(alert_id) == \
                AlertState.ACTIVE and time.time() < timeout:
            self.speak_dialog(
                "alert_prenotification",
                {
                    "reminder": alert.alert_name,
                    "time_until": spoken.spoken_duration(
                        self.lang, int(alert.time_to_expiration.total_seconds())),
                },
            )
            time.sleep(min(20, self.alert_timeout_seconds))
        if self.alert_manager.get_alert_status(alert_id) == AlertState.ACTIVE:
            self.alert_manager.mark_alert_missed(alert_id)
            self._create_homescreen_notification(alert)

    def _alert_expired(self, alert: Alert):
        """
        Callback for AlertManager on Alert expiration
        :param alert: expired Alert object
        """
        self._activate()

        if alert.ocp_request or alert.audio_file:
            self._play_notify_expired(alert)
        elif alert.alert_type == AlertType.ALARM and not self.speak_alarm:
            self._play_notify_expired(alert)
        elif alert.alert_type == AlertType.TIMER and not self.speak_timer:
            self._play_notify_expired(alert)
        else:
            self._speak_notify_expired(alert)

        # ocp alerts/timer kept active until conversed (snooze/dismiss)
        # (or handled per GUI)
        if alert.ocp_request or alert.alert_type == AlertType.TIMER:
            return

        if self.alert_manager.get_alert_status(alert.ident) == AlertState.ACTIVE:
            self.alert_manager.mark_alert_missed(alert.ident)

    def _play_notify_expired(self, alert: Alert):
        """
        Handle audio playback on alert expiration
        :param alert: Alert that has expired
        """
        # volume handling
        self.original_volume = self.bus.wait_for_response(
            Message("mycroft.volume.get")
        ) or 100
        secs_played = 0
        timeout = self.alert_timeout_seconds
        max_volume = self.play_volume
        escalate = self.settings.get("escalate_volume")
        if alert.alert_type == AlertType.TIMER:
            escalate = False

        # seconds between two increments of 10% vol, 0 without escalation
        steps = 0
        if escalate:
            max_volume = max(max_volume, 0.1)
            if max_volume > 0.1:
                # half of the time play on full loudness
                steps = int(timeout / 2 / ((max_volume - 0.1) / 0.1))
        volume = 0.1 if steps else max_volume
        self.bus.emit(Message("mycroft.volume.set", {"percent": volume}))

        alert_id = alert.ident

        # check if a ocp request is successful
        # if request can't be served, fallback to default behaviour
        if alert.media_type in ("ocp", "file"):
            to_play = "ocp"
            # send ocp request
            if ocp_request(alert, self.bus) is None:
                alert.ocp_request = None

        if not alert.ocp_request:
            to_play = alert.audio_file and self._find_sound(alert.audio_file)
            if to_play:
                self.speak_dialog("expired_audio_alert_intro", wait=True)
            elif alert.alert_type == AlertType.ALARM:
                to_play = self.alarm_sound_file
            elif alert.alert_type == AlertType.TIMER:
                to_play = self.timer_sound_file
            else:  # a reminder or an event has no default sound
                self._speak_notify_expired(alert)
                return

        # display card and register with notification system
        self._display_expiration(alert)

        while self.alert_manager.get_alert_status(alert_id) == \
                AlertState.ACTIVE and secs_played < timeout:
            secs_played += 1
            if steps and secs_played % steps == 0 \
                    and volume < max_volume:
                volume_step = min(0.1, max_volume - volume)
                volume = round(volume + volume_step, 2)
                _data = {'play_sound': False}
                if volume_step != 0.1:
                    _data["percent"] = volume_step
                self.bus.emit(Message("mycroft.volume.increase", _data))
            if not to_play == "ocp":
                play_audio(to_play).wait(60)
            # TODO this depends on the length of the audio file
            time.sleep(1)

        # reset volume
        if not to_play == "ocp":
            self.bus.emit(Message("mycroft.volume.set", {"percent": self.original_volume}))

    def _speak_notify_expired(self, alert: Alert):

        LOG.debug(f"notify alert expired: {alert.ident}")

        self._display_expiration(alert)

        # Notify user until they dismiss the alert
        timeout = time.time() + self.alert_timeout_seconds
        alert_id = alert.ident

        # if default name, replace alert_type substring
        alert_type = spoken_alert_type(alert.alert_type)
        name = alert.alert_name.replace(alert_type, "")
        LOG.debug(f"State: {self.alert_manager.get_alert_status(alert_id)}")
        while self.alert_manager.get_alert_status(alert_id) == \
                AlertState.ACTIVE and time.time() < timeout:
            LOG.debug("Triggered speech")
            if alert.alert_type in (AlertType.REMINDER, AlertType.EVENT,):
                self.speak_dialog('expired_reminder',
                                  {'name': name},
                                  wait=True)
            elif alert.alert_type == AlertType.TIMER:
                self.speak_dialog('expired_timer',
                                  {'name': name},
                                  wait=True)
            else:
                self.speak_dialog('expired_alert', {'name': name},
                                  wait=True)
            time.sleep(20)

    def _ocp_query(self, message: Message):
        kind = message.data.get("media", "media")
        result = None
        dialog = "alarm_ocp_request"

        while result is None:
            query = self.get_response(dialog, {"kind": kind})
            if query is None or voc_match(query, "cancel", self.lang):
                break

            if dialog == "alarm_ocp_request":
                self.speak_dialog("ocp_searching")

            normalizer = UtteranceNormalizerPlugin.get_normalizer(lang=self.lang)
            query = normalizer.normalize(query)
            result = ocp_query(query, message, self.bus)
            if result is None:
                dialog = "ocp_request_retry"
        return result

    def _snooze_alert(self, alert: Alert, duration: Optional[timedelta] = None):
        """
        Helper to snooze an alert for the specified duration calling the
        alert manager, update widgets and handle media state
        :param alert: Alert to snooze
        :param snooze_duration (optional): Duration in seconds to snooze alert for
        """
        duration = duration or self.snooze_duration
        self._delete_homescreen_notification(alert)
        if alert.alert_type == AlertType.ALARM:
            if not self.speak_alarm:
                self.bus.emit(Message("mycroft.volume.set",
                                      {"percent": self.original_volume}))
            if alert.ocp_request:
                self.bus.emit(Message("ovos.common_play.stop", {}))
            self._release_gui_alarm(alert.ident)
        elif alert.alert_type == AlertType.TIMER:
            if not self.speak_timer:
                self.bus.emit(Message("mycroft.volume.set",
                                      {"percent": self.original_volume}))

        snoozed_alert = self.alert_manager.snooze_alert(alert.ident,
                                                        duration)
        self._update_homescreen(snoozed_alert)
        # deativate skill if no more active alerts
        if not self.alert_manager.get_active_alerts():
            self.deactivate()

    def _cancel_alert(self, alert_id: str):
        """Remove every copy of an alert, on the DAV server too: the one that
        rings, the one that was missed and the next occurrence."""
        dropped = False
        for _ in range(3):
            if self.alert_manager.get_alert_status(alert_id) == AlertState.REMOVED:
                return
            synchronized = self.alert_manager.get_alert(alert_id).synchronized
            self._dismiss_alert(alert_id, drop_dav=not dropped)
            dropped = dropped or synchronized

    def _dismiss_alert(self, alert_id: str, drop_dav: bool = False, speak: bool = False):
        """
        Handle a request to dismiss an alert. Removes the first valid entry in
        active, missed, or pending lists.
        Also handles GUI pages and homescreen widgets

        :param alert_id: ID of alert to dismiss
        :param drop_dav: if True, remove from DAV service
        :param speak: if True, speak confirmation of alert dismissal
        """
        alert = self.alert_manager.get_alert(alert_id)
        disposition = self.alert_manager.get_alert_status(alert_id)
        if disposition == AlertState.REMOVED:
            LOG.debug(f"{alert_id} already removed")
            return

        # release from gui
        if alert.alert_type == AlertType.TIMER:
            self.alert_manager.dismiss_alert_from_gui(alert_id)
            if disposition == AlertState.ACTIVE and not self.speak_timer:
                self.bus.emit(Message("mycroft.volume.set",
                                      {"percent": self.original_volume}))
        elif alert.alert_type == AlertType.ALARM:
            if disposition == AlertState.ACTIVE and not self.speak_alarm:
                self.bus.emit(Message("mycroft.volume.set",
                                      {"percent": self.original_volume}))
            # stop ocp alarm
            if alert.ocp_request and alert.is_expired:
                self.bus.emit(Message("ovos.common_play.stop", {}))
            self._release_gui_alarm(alert_id)

        self.alert_manager.rm_alert(alert_id, disposition, drop_dav)
        self._update_homescreen(alert, dismiss_notification=True)

        if speak:
            self.speak_dialog("confirm_dismiss_alert",
                              {"kind": spoken_alert_type(alert.alert_type)},
                              wait=True)
            if alert.stopwatch_mode:
                self.speak_dialog("stopwatch_delta",
                                  {"delta": spoken_duration(alert.stopwatch)})

        # deativate skill if no more active alerts
        if not self.alert_manager.get_active_alerts():
            self.deactivate()

    def _activate(self):
        """
        Activate the skill
        """
        timeout = self.config_core["skills"].get("converse", {}).get("timeout", 300) - 2
        # repeating event to check if a reactivation is needed
        self.schedule_repeating_event(self.handle_active_state,
                                      when=None,
                                      frequency=timeout,
                                      name="check_active_state")
        self.activate()

    def handle_active_state(self, message: Message):
        """
        Check if there are active alerts and reactivate the skill
        :param message: Message associated with the request
        """
        # If there are active alerts, reactivate
        if self.alert_manager.get_active_alerts():
            LOG.debug("Reactivating skill due to active alerts")
            self.activate()
        else:
            self.cancel_scheduled_event("check_active_state")

    def handle_deactivate(self, message: Message):
        """
        Handle deactivation messages from the intent service
        :param message: Message associated with the request
        """
        # to make sure the intent handler not accidentally triggers deactivate
        self.handle_active_state(message)

    def shutdown(self):
        """
        Shuts down the skill, marking all active alerts as missed and clearing the GUI.
        """
        LOG.debug(f"Shutdown, all active alerts are now missed")
        self.alert_manager.shutdown()
        self.gui.clear()

    def can_stop(self, message: Message) -> bool:
        user_alerts = self.alert_manager.get_alerts()
        active: List[Alert] = user_alerts["active"]
        return bool(active)

    def stop(self):
        """
        Stops all active alerts and returns whether any were stopped.
        
        Returns:
            bool: True if any active alerts were dismissed, False otherwise.
        """
        # TODO - session support, timer per user
        LOG.debug(f"skill-stop called, all active alerts will be removed")
        stopped = False
        for alert in self.alert_manager.get_active_alerts():
            self._dismiss_alert(alert.ident, speak=True)
            stopped = True
        return stopped
