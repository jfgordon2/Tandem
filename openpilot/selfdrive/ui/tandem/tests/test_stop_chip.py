"""The Stopping ahead chip with cruise off: StarPilot 6 showed it from the model's stop prediction whoever controlled the
speed, and Tandem does the same from StarPilot 7's stop perception."""
from __future__ import annotations

from pathlib import Path

from openpilot.selfdrive.ui.tandem.onroad.binding import stop_ahead, stop_chips

ROOT = Path(__file__).resolve().parents[5]


def test_stopping_ahead_shows_the_models_stop_with_cruise_off() -> None:
  assert stop_ahead(True, False, True)            # conditional mode is stopping the car
  assert stop_ahead(False, True, False)           # cruise off: the model sees a stop
  assert not stop_ahead(False, True, True)        # openpilot drives the speed and didn't accept a stop: no chip
  assert not stop_ahead(False, False, False)
  red_light, sign, _ = stop_chips(stop_ahead(False, True, False), True, None, False)
  assert red_light and sign                       # and a stop sign in view names it


def test_starpilots_stop_perception_still_exists() -> None:
  """view.py reads it on the device, where an off-device test can't notice a rename."""
  conditional = (ROOT / "openpilot/starpilot/ui/onroad_conditional.py").read_text()
  assert "def stop_observed(state" in conditional
