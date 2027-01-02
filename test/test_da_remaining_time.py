"""Danish says "om tre dage" for "in three days".

"i tre dage" means "for three days", so the confirmation of an alarm said that
it would ring for three days.
"""
import os

import pytest
from ovos_workshop.resource_files import SkillResources

SKILL_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@pytest.mark.parametrize("dialog", [
    "confirm_alert_playback",
    "confirm_alert_script",
    "confirm_alert_set",
    "in_time",
    "next_alert_timer",
])
def test_the_time_left_is_om_and_not_i(dialog):
    text = SkillResources(SKILL_ROOT, "da-dk").render_dialog(
        dialog, {"kind": "alarm", "name": "pasta",
                 "begin": "tirsdag klokken to", "remaining": "tre dage"})
    assert text.rstrip(".").endswith("om tre dage")
