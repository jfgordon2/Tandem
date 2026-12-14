"""Tuner Mode › Bundle Overrides (settings/bundle_overrides.py): each bundle item on its own over StarPilot 7's Appearance
settings, OVERRIDE where it differs from its bundle, and Developer View's bar metrics."""
from __future__ import annotations

from openpilot.selfdrive.ui.tandem.onroad.developer import STRIP_DEFAULT, STRIP_MAX
from openpilot.selfdrive.ui.tandem.prefs import DEVELOPER_STRIP
from openpilot.selfdrive.ui.tandem.settings.bundle_overrides import Overrides
from openpilot.selfdrive.ui.tandem.settings.bundles import DEVELOPER_VIEW, LEAD_INSIGHTS
from openpilot.selfdrive.ui.tandem.tests.test_speed_steering_port import Owner, page

APPEARANCE = {"DeveloperSidebar": "Off", "HideLeadMarker": "Off", "LeadInfo": "Off", "ShowBrakeStatus": "Off"}


def overrides(**values: str) -> tuple[Owner, Overrides]:
  owner = Owner({"appearance": {**APPEARANCE, **values}})
  return owner, Overrides(owner.rows)


def test_an_item_differs_from_whatever_its_bundle_sets() -> None:
  owner, model = overrides()
  assert model.changes() == 0                      # both bundles off, every item at its off value
  LEAD_INSIGHTS.set(owner.rows, True)
  assert model.bundle_on(LEAD_INSIGHTS) and model.changes() == 0
  distance = LEAD_INSIGHTS.items[1]
  model.set_item(distance, False)                  # Lead distance off while Lead Insights is on
  assert page(owner, "appearance")["LeadInfo"] == "Off"
  assert model.differs(LEAD_INSIGHTS, distance) and model.bundle_changes(LEAD_INSIGHTS) == 1 and model.changes() == 1
  LEAD_INSIGHTS.set(owner.rows, False)
  LEAD_INSIGHTS.set(owner.rows, True)              # turning the bundle off and on sets every item back
  assert model.changes() == 0 and model.item_on(distance)


def test_developer_view_is_its_sidebar() -> None:
  owner, model = overrides()
  sidebar = DEVELOPER_VIEW.items[0]
  model.set_item(sidebar, True)
  assert model.bundle_on(DEVELOPER_VIEW) and page(owner, "appearance")["DeveloperSidebar"] == "On" and model.changes() == 0


def test_bar_metrics_pick_up_to_five_in_order() -> None:
  _, model = overrides()
  assert model.strip() == list(STRIP_DEFAULT) and model.strip_summary() == "accel · want · lat · delay · steer"
  model.toggle_strip("ratio")                       # already five: nothing changes
  assert model.strip() == list(STRIP_DEFAULT)
  model.toggle_strip("lat")
  model.toggle_strip("ratio")
  assert model.strip() == ["accel", "want", "delay", "steer", "ratio"] and len(model.strip()) == STRIP_MAX
  for key in list(model.strip()):
    model.toggle_strip(key)
  assert model.strip() == [] and DEVELOPER_STRIP.get() == "none" and model.strip_summary() == "None"   # hides the strip
