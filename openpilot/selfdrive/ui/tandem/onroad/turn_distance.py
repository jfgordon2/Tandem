"""The turn card's distance, counted down between StarPilot's navigation updates.

StarPilot publishes the distance about once a second, measured at a GPS fix that is already up to a second old, so the card
read long and moved in steps. The car's speed since that fix fills in the rest.
"""
from __future__ import annotations

from dataclasses import replace
import math
from typing import TYPE_CHECKING

if TYPE_CHECKING:
  from openpilot.starpilot.ui.navigation_state import NavigationDisplay

MAX_AGE_S = 2.5    # StarPilot stops using a fix older than this
SETTLE_M = 15.0    # a new fix a little behind the count holds it, so the number doesn't go back up


class TurnDistance:
  """Counts one turn down; a new turn starts over."""

  def __init__(self) -> None:
    self._key: tuple | None = None
    self._shown = 0.0

  def update(self, navigation: NavigationDisplay | None, fix_ns: int, speed: float | None, now_ns: int) -> NavigationDisplay | None:
    """StarPilot's guidance with its distance brought up to now.

    Args:
      navigation: What StarPilot's own card would show, or None without a route.
      fix_ns: When the fix the distance was measured at arrived, or 0 when it isn't StarPilot's navigation.
      speed: The car's speed (m/s), or None.
      now_ns: Now, on the same clock as fix_ns.
    """
    if navigation is None or navigation.arrived or fix_ns <= 0 or speed is None or not math.isfinite(speed):
      self._key = None
      return navigation
    since = min(MAX_AGE_S, max(0.0, (now_ns - fix_ns) / 1e9))
    meters = max(0.0, navigation.distance_m - max(0.0, speed) * since)
    key = (navigation.key, navigation.text, navigation.maneuver_type, navigation.modifier)
    if key == self._key and 0 < meters - self._shown < SETTLE_M:
      meters = self._shown
    self._key, self._shown = key, meters
    return replace(navigation, distance_m=meters)
